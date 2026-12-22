#!/usr/bin/env python3
import argparse
import hashlib
import os
import struct
import sys
import zlib

EXPECTED_GROUPS = ['NAVIHVOS', 'NAVILRFS']
EXPECTED_OFFSETS = [0x64, 0xbf8]
EXPECTED_HEADER_SIZE = 0xd74
DEFAULT_EXPECTED_VERSION = 'TG1CMM161-980'
EXPECTED_SIZE = 3_710_090_770
SIGNED = {'bzImage', 'bzImage.sign'} | {f'linux.config_{i}' for i in range(1, 7)} | {f'linux.config_{i}.sign' for i in range(1, 7)}


def u32(buf, offset):
    return struct.unpack_from('>I', buf, offset)[0]


def u64(buf, offset):
    return struct.unpack_from('>Q', buf, offset)[0]


def counted_string(buf, offset, capacity):
    if offset < 0 or offset + 4 + capacity > len(buf):
        raise ValueError(f'counted string outside header at 0x{offset:x}')
    length = u32(buf, offset)
    if length > capacity:
        raise ValueError(f'counted string length {length} exceeds {capacity} at 0x{offset:x}')
    return buf[offset + 4:offset + 4 + length].decode('latin-1')


def parse_header(header, file_size):
    if len(header) < 0x5c:
        raise ValueError('header is shorter than fixed region')
    header_size = u32(header, 0)
    if header_size != len(header):
        raise ValueError(f'header_size 0x{header_size:x} differs from bytes read 0x{len(header):x}')
    count = u32(header, 0x58)
    table_end = 0x5c + 4 * count
    if table_end > header_size:
        raise ValueError('active offset table exceeds header')
    offsets = [u32(header, 0x5c + 4 * index) for index in range(count)]
    groups = []
    for offset in offsets:
        if offset < table_end or offset + 0x4c > header_size:
            raise ValueError(f'group descriptor outside header at 0x{offset:x}')
        name = counted_string(header, offset, 32)
        version = counted_string(header, offset + 0x24, 32)
        entry_count = u32(header, offset + 0x48)
        descriptor_end = offset + 0x4c + entry_count * 0x98
        if descriptor_end > header_size:
            raise ValueError(f'group descriptor {name} exceeds header')
        entries = []
        for index in range(entry_count):
            position = offset + 0x4c + index * 0x98
            entries.append({
                'name': counted_string(header, position, 128),
                'type': u32(header, position + 0x84),
                'size': u64(header, position + 0x88),
                'offset': u64(header, position + 0x90),
            })
        groups.append({'name': name, 'version': version, 'offset': offset,
                       'descriptor_end': descriptor_end, 'entries': entries})
    return {'size': file_size, 'header_size': header_size, 'header': header, 'count': count,
            'offsets': offsets, 'groups': groups}


def parse(path):
    file_size = os.path.getsize(path)
    with open(path, 'rb') as source:
        first = source.read(4)
        if len(first) != 4:
            raise ValueError('package is shorter than header_size')
        header_size = struct.unpack('>I', first)[0]
        if header_size < 0x5c or header_size > file_size:
            raise ValueError(f'invalid header_size 0x{header_size:x}')
        source.seek(0)
        header = source.read(header_size)
        if len(header) != header_size:
            raise EOFError('truncated package header')
    return parse_header(header, file_size)


def stream_digest(path, offset, size, algorithm='sha256'):
    digest = hashlib.new(algorithm)
    crc = 0
    with open(path, 'rb') as source:
        source.seek(offset)
        left = size
        while left:
            chunk = source.read(min(1 << 20, left))
            if not chunk:
                raise EOFError(f'{path} ended with {left} bytes left')
            digest.update(chunk)
            crc = zlib.crc32(chunk, crc)
            left -= len(chunk)
    return digest.hexdigest(), crc & 0xffffffff


def entry_map(parsed):
    return {(group['name'], entry['name']): entry
            for group in parsed['groups'] for entry in group['entries']}


def validate_structure(parsed, expected_version=DEFAULT_EXPECTED_VERSION):
    errors = []

    def check(condition, message):
        if not condition:
            errors.append(message)

    check(parsed['header'][0x54:0x58] == b'TIFF', 'format tag must be TIFF')
    check(parsed['count'] == 2, 'group_count must be 2')
    check(len(parsed['offsets']) == 2, 'exactly two active offsets required')
    check([group['name'] for group in parsed['groups']] == EXPECTED_GROUPS,
          'group order must be NAVIHVOS,NAVILRFS')
    check(parsed['offsets'] == EXPECTED_OFFSETS, 'descriptor offsets must be 0x64,0xbf8')
    check(bool(parsed['offsets']) and parsed['offsets'][0] == 0x5c + 4 * parsed['count'],
          'first descriptor must immediately follow active offset table')
    check(parsed['header_size'] == EXPECTED_HEADER_SIZE, 'header_size must be 0xd74')
    check(parsed['size'] == EXPECTED_SIZE, 'file size must be 3710090770')
    check(all(group['version'] == expected_version for group in parsed['groups']),
          f'all group versions must be {expected_version}')
    for index, group in enumerate(parsed['groups']):
        expected_end = parsed['offsets'][index + 1] if index + 1 < len(parsed['offsets']) else parsed['header_size']
        check(group['descriptor_end'] == expected_end,
              f'{group["name"]} descriptor must end at 0x{expected_end:x}')
        names = [entry['name'] for entry in group['entries']]
        check(len(names) == len(set(names)), f'{group["name"]} entry names must be unique')
    check(len({group['name'] for group in parsed['groups']}) == len(parsed['groups']),
          'group names must be unique')
    expected = parsed['header_size']
    for group in parsed['groups']:
        for entry in group['entries']:
            check(entry['offset'] == expected, f'non-contiguous {group["name"]}/{entry["name"]}')
            expected += entry['size']
    check(expected == parsed['size'], 'data must end exactly at EOF')
    return errors


def read_entry(path, entry):
    with open(path, 'rb') as source:
        source.seek(entry['offset'])
        data = source.read(entry['size'])
    if len(data) != entry['size']:
        raise EOFError(f'truncated entry at 0x{entry["offset"]:x}')
    return data


def validate_hashlistex(path, group):
    errors = []
    hash_entries = [entry for entry in group['entries'] if entry['name'] == 'HASHLISTEX.DAT']
    if len(hash_entries) != 1:
        return [f'{group["name"]} must contain exactly one HASHLISTEX.DAT']
    blob = read_entry(path, hash_entries[0])
    if len(blob) < 16:
        return [f'{group["name"]} HASHLISTEX is truncated']
    header_size, count, record_size, flags = struct.unpack_from('>4H', blob)
    expected_entries = [entry for entry in group['entries'] if entry['name'] != 'HASHLISTEX.DAT']
    if (header_size, count, record_size, flags) != (16, len(expected_entries), 160, 0x8000):
        errors.append(f'{group["name"]} HASHLISTEX header')
    if blob[8:16] != b'\0' * 8:
        errors.append(f'{group["name"]} HASHLISTEX reserved bytes')
    if len(blob) != header_size + count * record_size:
        errors.append(f'{group["name"]} HASHLISTEX size')
        return errors
    records = []
    for index in range(count):
        offset = header_size + index * record_size
        name_field = blob[offset:offset + 128]
        terminator = name_field.find(b'\0')
        if terminator < 0:
            errors.append(f'{group["name"]} HASHLISTEX record {index} name terminator')
            name = name_field.decode('latin-1')
        else:
            name = name_field[:terminator].decode('latin-1')
            if any(name_field[terminator:]):
                errors.append(f'{group["name"]}/{name} HASHLISTEX name padding')
        if any(blob[offset + 132:offset + 160]):
            errors.append(f'{group["name"]}/{name} HASHLISTEX record padding')
        records.append((name, u32(blob, offset + 128)))
    expected_names = [entry['name'] for entry in expected_entries]
    if [name for name, _ in records] != expected_names:
        errors.append(f'{group["name"]} HASHLISTEX record order')
    by_name = {entry['name']: entry for entry in expected_entries}
    for name, wanted in records:
        entry = by_name.get(name)
        if not entry:
            errors.append(f'{group["name"]}/{name} HASHLISTEX orphan record')
            continue
        actual = stream_digest(path, entry['offset'], entry['size'])[1]
        if actual != wanted and not (name == 'bzImage' and wanted == 0xffffffff):
            errors.append(f'{group["name"]}/{name} CRC')
    return errors


def validate_hvos_identity(path, parsed, base_path, base):
    errors = []
    current = entry_map(parsed)
    original = entry_map(base)
    current_keys = {key for key in current if key[0] == 'NAVIHVOS'}
    original_keys = {key for key in original if key[0] == 'NAVIHVOS'}
    if current_keys != original_keys:
        errors.append('NAVIHVOS entry set differs from official')
    for key in sorted(current_keys & original_keys):
        entry = current[key]
        source = original[key]
        if entry['type'] != source['type'] or entry['size'] != source['size']:
            errors.append(f'{key[0]}/{key[1]} metadata differs from official')
            continue
        if stream_digest(path, entry['offset'], entry['size'])[0] != stream_digest(
                base_path, source['offset'], source['size'])[0]:
            errors.append(f'{key[0]}/{key[1]} differs from official')
    return errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('pkg')
    parser.add_argument('--base', required=True)
    parser.add_argument('--rootfs', required=True)
    parser.add_argument('--version', default=DEFAULT_EXPECTED_VERSION)
    args = parser.parse_args()
    try:
        parsed = parse(args.pkg)
        base = parse(args.base)
        errors = validate_structure(parsed, args.version)
        print(f"groups={[group['name'] for group in parsed['groups']]} "
              f"offsets={[hex(offset) for offset in parsed['offsets']]} "
              f"header_size=0x{parsed['header_size']:x} size={parsed['size']}")
        errors.extend(validate_hvos_identity(args.pkg, parsed, args.base, base))
        current = entry_map(parsed)
        rootfs = current.get(('NAVILRFS', 'Linux_rfs.img'))
        if not rootfs or rootfs['size'] != os.path.getsize(args.rootfs) or stream_digest(
                args.pkg, rootfs['offset'], rootfs['size'])[0] != stream_digest(
                args.rootfs, 0, rootfs['size'])[0]:
            errors.append('packaged Linux_rfs.img differs from corrected rootfs')
        for group in parsed['groups']:
            errors.extend(validate_hashlistex(args.pkg, group))
    except (EOFError, OSError, ValueError, struct.error) as error:
        print(f'FAIL: {error}')
        return 1
    if errors:
        print('FAIL: ' + '; '.join(errors))
        return 1
    print('PASS: canonical structure, contiguous data, CRCs, rootfs, and all NAVIHVOS bytes verified')
    return 0


if __name__ == '__main__':
    sys.exit(main())
