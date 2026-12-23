#!/usr/bin/env python3
import os
import struct
import tempfile
import unittest

from build_custom_pkg import select_groups
from gate_sim import validate_pre_gate
from validate_pkg import (EXPECTED_HEADER_SIZE, EXPECTED_OFFSETS, EXPECTED_SIZE,
                          parse_header, validate_hvos_identity, validate_structure)

HVOS_ENTRIES = (
    ['bzImage', 'bzImage.sign']
    + [name for index in range(1, 7) for name in (f'linux.config_{index}', f'linux.config_{index}.sign')]
    + ['hmvup.sh', 'HASHLISTEX.DAT', 'hvImage_abl_emmc.img', 'hvImage_abl_emmc.img.sign', 'boot.conf']
)
LRFS_ENTRIES = ['Linux_rfs.img', 'HASHLISTEX.DAT']


def put_counted(buf, offset, value, capacity):
    encoded = value.encode('latin-1')
    if len(encoded) > capacity:
        raise ValueError(value)
    struct.pack_into('>I', buf, offset, len(encoded))
    buf[offset + 4:offset + 4 + capacity] = encoded.ljust(capacity, b'\0')


def make_header(group_names=('NAVIHVOS', 'NAVILRFS'), version='TG1CMM160-980'):
    entries_by_group = {'NAVIHVOS': HVOS_ENTRIES, 'NAVILRFS': LRFS_ENTRIES}
    descriptor_sizes = [0x4c + 0x98 * len(entries_by_group[name]) for name in group_names]
    offsets = []
    position = 0x5c + 4 * len(group_names)
    for size in descriptor_sizes:
        offsets.append(position)
        position += size
    header = bytearray(position)
    struct.pack_into('>I', header, 0, len(header))
    header[0x54:0x58] = b'TIFF'
    struct.pack_into('>I', header, 0x58, len(group_names))
    for index, offset in enumerate(offsets):
        struct.pack_into('>I', header, 0x5c + 4 * index, offset)

    entry_offset = len(header)
    flat_entries = [(group, name) for group in group_names for name in entries_by_group[group]]
    remaining = EXPECTED_SIZE - len(header)
    entry_sizes = [1] * (len(flat_entries) - 1) + [remaining - len(flat_entries) + 1]
    size_index = 0
    for group_name, descriptor_offset in zip(group_names, offsets):
        put_counted(header, descriptor_offset, group_name, 32)
        put_counted(header, descriptor_offset + 0x24, version, 32)
        names = entries_by_group[group_name]
        struct.pack_into('>I', header, descriptor_offset + 0x48, len(names))
        for index, name in enumerate(names):
            record = descriptor_offset + 0x4c + index * 0x98
            put_counted(header, record, name, 128)
            struct.pack_into('>I', header, record + 0x84, 1)
            size = entry_sizes[size_index]
            size_index += 1
            struct.pack_into('>Q', header, record + 0x88, size)
            struct.pack_into('>Q', header, record + 0x90, entry_offset)
            entry_offset += size
    return header


def with_stale_third_offset(header):
    stale = bytearray(header[:0x64] + struct.pack('>I', 0x360) + header[0x64:])
    struct.pack_into('>I', stale, 0, len(stale))
    struct.pack_into('>I', stale, 0x5c, 0x68)
    struct.pack_into('>I', stale, 0x60, 0xbfc)
    parsed = parse_header(stale, EXPECTED_SIZE + 4)
    for group in parsed['groups']:
        for index, entry in enumerate(group['entries']):
            record = group['offset'] + 0x4c + index * 0x98
            struct.pack_into('>Q', stale, record + 0x90, entry['offset'] + 4)
    return stale


class ValidatorRegressionTests(unittest.TestCase):
    def assert_rejected_by_both(self, header, file_size, phrase):
        parsed = parse_header(header, file_size)
        validator_errors = validate_structure(parsed)
        gate_errors = validate_pre_gate(parsed)
        self.assertTrue(any(phrase in error for error in validator_errors), validator_errors)
        self.assertTrue(any(phrase in error for error in gate_errors), gate_errors)

    def test_canonical_fixture_passes_both(self):
        header = make_header()
        self.assertEqual(len(header), EXPECTED_HEADER_SIZE)
        parsed = parse_header(header, EXPECTED_SIZE)
        self.assertEqual(parsed['offsets'], EXPECTED_OFFSETS)
        self.assertEqual(validate_structure(parsed), [])
        self.assertEqual(validate_pre_gate(parsed), [])

    def test_reversed_groups_rejected(self):
        header = make_header()
        put_counted(header, 0x64, 'NAVILRFS', 32)
        put_counted(header, 0xbf8, 'NAVIHVOS', 32)
        self.assert_rejected_by_both(header, EXPECTED_SIZE, 'group order')

    def test_stale_third_offset_and_gap_rejected(self):
        header = with_stale_third_offset(make_header())
        self.assertEqual(struct.unpack_from('>I', header, 0x64)[0], 0x360)
        self.assert_rejected_by_both(header, EXPECTED_SIZE + 4, 'descriptor offsets')
        self.assert_rejected_by_both(header, EXPECTED_SIZE + 4, 'immediately follow')

    def test_lrfs_only_rejected(self):
        self.assert_rejected_by_both(make_header(('NAVILRFS',)), EXPECTED_SIZE, 'group_count')

    def test_hvos_only_rejected(self):
        self.assert_rejected_by_both(make_header(('NAVIHVOS',)), EXPECTED_SIZE, 'group_count')

    def test_synthetic_version_rejected(self):
        header = make_header(version='TG1CMM161-980')
        self.assert_rejected_by_both(header, EXPECTED_SIZE, 'group versions')

    def test_tampered_signed_entry_rejected(self):
        header = make_header()
        parsed = parse_header(header, EXPECTED_SIZE)
        payload_size = len(HVOS_ENTRIES)
        official_bytes = bytes(header) + bytes(range(payload_size))
        tampered_bytes = bytearray(official_bytes)
        tampered_bytes[EXPECTED_HEADER_SIZE] ^= 0xff
        with tempfile.TemporaryDirectory() as directory:
            official = os.path.join(directory, 'official.pkg')
            tampered = os.path.join(directory, 'tampered.pkg')
            with open(official, 'wb') as output:
                output.write(official_bytes)
            with open(tampered, 'wb') as output:
                output.write(tampered_bytes)
            errors = validate_hvos_identity(tampered, parsed, official, parsed)
        self.assertTrue(any('NAVIHVOS/bzImage differs' in error for error in errors), errors)

    def test_builder_selects_canonical_order(self):
        sections = [{'name': name} for name in ('NAVIQRFS', 'NAVILRFS', 'NAVIHVOS')]
        self.assertEqual([section['name'] for section in select_groups(sections)],
                         ['NAVIHVOS', 'NAVILRFS'])


if __name__ == '__main__':
    unittest.main()
