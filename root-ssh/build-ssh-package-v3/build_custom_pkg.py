#!/usr/bin/env python3
"""Build the canonical two-group TG1CMM package from the official base."""
import argparse
import hashlib
import os
import struct
import zlib

OFFICIAL_SIZE = 4_339_236_930
OFFICIAL_SHA256 = '85d3812dec3813ab5cdeb5e2a8ee76622744992b041c9d88e915f370f29e8775'
OFFICIAL_GROUPS = ['NAVIQRFS', 'NAVILRFS', 'NAVIHVOS']
TARGET_GROUPS = ['NAVIHVOS', 'NAVILRFS']
SOURCE_VERSION = 'TG1CMM160-980'
DEFAULT_TARGET_VERSION = 'TG1CMM161-980'
TARGET_OFFSETS = [0x64, 0xbf8]
TARGET_HEADER_SIZE = 0xd74
TARGET_SIZE = 3_710_090_770
CHUNK_SIZE = 1 << 20


def u32(buf, offset):
    return struct.unpack_from('>I', buf, offset)[0]


def u64(buf, offset):
    return struct.unpack_from('>Q', buf, offset)[0]


def counted_string(buf, offset, capacity):
    length = u32(buf, offset)
    if length > capacity:
        raise ValueError(f'counted string length {length} exceeds {capacity} at 0x{offset:x}')
    return buf[offset + 4:offset + 4 + length].decode('latin-1')


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        while chunk := source.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def crc32_range(source, offset, size):
    crc = 0
    source.seek(offset)
    left = size
    while left:
        chunk = source.read(min(CHUNK_SIZE, left))
        if not chunk:
            raise EOFError(f'source ended with {left} bytes left at 0x{source.tell():x}')
        crc = zlib.crc32(chunk, crc)
        left -= len(chunk)
    return crc & 0xffffffff


def crc32_file(path):
    with open(path, 'rb') as source:
        return crc32_range(source, 0, os.path.getsize(path))


def read_exact(source, offset, size):
    source.seek(offset)
    data = source.read(size)
    if len(data) != size:
        raise EOFError(f'expected {size} bytes at 0x{offset:x}, got {len(data)}')
    return data


def copy_exact(source, output, offset, size):
    source.seek(offset)
    left = size
    while left:
        chunk = source.read(min(CHUNK_SIZE, left))
        if not chunk:
            raise EOFError(f'source copy ended with {left} bytes left at 0x{source.tell():x}')
        written = output.write(chunk)
        if written != len(chunk):
            raise OSError(f'short output write: {written} of {len(chunk)} bytes')
        left -= len(chunk)


def parse_source_header(source, file_size):
    fixed = read_exact(source, 0, 0x5c)
    header_size = u32(fixed, 0)
    if fixed[0x54:0x58] != b'TIFF':
        raise ValueError('official source format tag is not TIFF')
    count = u32(fixed, 0x58)
    header = bytearray(read_exact(source, 0, header_size))
    offsets = [u32(header, 0x5c + 4 * i) for i in range(count)]
    sections = []
    for offset in offsets:
        name = counted_string(header, offset, 32)
        version = counted_string(header, offset + 0x24, 32)
        entry_count = u32(header, offset + 0x48)
        entries = []
        for index in range(entry_count):
            table_offset = offset + 0x4c + index * 0x98
            entries.append({
                'name': counted_string(header, table_offset, 128),
                'type': u32(header, table_offset + 0x84),
                'size': u64(header, table_offset + 0x88),
                'offset': u64(header, table_offset + 0x90),
                'table_offset': table_offset,
            })
        sections.append({'name': name, 'version': version, 'offset': offset, 'entries': entries})

    if count != 3 or [section['name'] for section in sections] != OFFICIAL_GROUPS:
        raise ValueError(f'unexpected official groups: {[section["name"] for section in sections]}')
    if any(section['version'] != SOURCE_VERSION for section in sections):
        raise ValueError('official source group version mismatch')
    expected_descriptor = 0x5c + 4 * count
    for section in sections:
        if section['offset'] != expected_descriptor:
            raise ValueError(f'non-contiguous official descriptor {section["name"]}')
        expected_descriptor += 0x4c + 0x98 * len(section['entries'])
    if expected_descriptor != header_size:
        raise ValueError('official descriptors do not end at header_size')
    expected_data = header_size
    for section in sections:
        for entry in section['entries']:
            if entry['offset'] != expected_data:
                raise ValueError(f'non-contiguous official payload {section["name"]}/{entry["name"]}')
            expected_data += entry['size']
    if expected_data != file_size:
        raise ValueError('official payloads do not end at EOF')
    return header, sections


def select_groups(sections):
    by_name = {}
    for section in sections:
        if section['name'] in by_name:
            raise ValueError(f'duplicate source group {section["name"]}')
        by_name[section['name']] = section
    missing = [name for name in TARGET_GROUPS if name not in by_name]
    if missing:
        raise ValueError(f'missing source groups: {missing}')
    return [by_name[name] for name in TARGET_GROUPS]


def rebuild_hashlistex(blob, section, crc_by_name):
    if len(blob) < 16:
        raise ValueError('NAVILRFS HASHLISTEX is truncated')
    header_size, count, record_size, flags = struct.unpack_from('>4H', blob)
    if (header_size, record_size, flags) != (16, 160, 0x8000) or len(blob) != header_size + count * record_size:
        raise ValueError('NAVILRFS HASHLISTEX layout mismatch')
    expected_names = [entry['name'] for entry in section['entries'] if entry['name'] != 'HASHLISTEX.DAT']
    rebuilt = bytearray(blob)
    names = []
    for index in range(count):
        offset = header_size + index * record_size
        name = blob[offset:offset + 128].split(b'\0', 1)[0].decode('latin-1')
        names.append(name)
        if name not in crc_by_name:
            raise ValueError(f'NAVILRFS HASHLISTEX references unknown entry {name}')
        struct.pack_into('>I', rebuilt, offset + 128, crc_by_name[name])
    if names != expected_names:
        raise ValueError(f'NAVILRFS HASHLISTEX entries differ from descriptor: {names}')
    return bytes(rebuilt)


def build(args):
    if os.path.abspath(args.src) == os.path.abspath(args.out):
        raise ValueError('--out must not overwrite the read-only official source')
    source_size = os.path.getsize(args.src)
    if source_size != OFFICIAL_SIZE:
        raise ValueError(f'official source size is {source_size}, expected {OFFICIAL_SIZE}')
    source_digest = file_sha256(args.src)
    if source_digest != args.official_sha256:
        raise ValueError(f'official source SHA-256 is {source_digest}, expected {args.official_sha256}')
    if len(args.version) != len(SOURCE_VERSION):
        raise ValueError(f'target version length must equal source version length ({len(SOURCE_VERSION)})')

    with open(args.src, 'rb') as source:
        source_header, source_sections = parse_source_header(source, source_size)
        sections = select_groups(source_sections)
        fixed = bytearray(source_header[:0x5c])
        struct.pack_into('>I', fixed, 0x58, len(sections))
        body = bytearray()
        offsets = []
        descriptor_start = 0x5c + 4 * len(sections)
        for section in sections:
            descriptor_size = 0x4c + 0x98 * len(section['entries'])
            offsets.append(descriptor_start + len(body))
            group_start = len(body)
            body += source_header[section['offset']:section['offset'] + descriptor_size]
            if args.version != SOURCE_VERSION:
                version_at = group_start + 0x24
                if counted_string(body, version_at, 32) != SOURCE_VERSION:
                    raise ValueError(f'{section["name"]} descriptor version not {SOURCE_VERSION}')
                body[version_at + 4:version_at + 4 + len(args.version)] = args.version.encode('latin-1')
        header_size = descriptor_start + len(body)
        if offsets != TARGET_OFFSETS or header_size != TARGET_HEADER_SIZE:
            raise ValueError(f'canonical layout mismatch: offsets={offsets}, header_size=0x{header_size:x}')
        struct.pack_into('>I', fixed, 0, header_size)
        header = fixed + b''.join(struct.pack('>I', offset) for offset in offsets) + body

        table_offset = descriptor_start
        for section in sections:
            for index, entry in enumerate(section['entries']):
                entry['new_table_offset'] = table_offset + 0x4c + index * 0x98
            table_offset += 0x4c + 0x98 * len(section['entries'])

        rootfs_size = os.path.getsize(args.rfs)
        lrfs = next(section for section in sections if section['name'] == 'NAVILRFS')
        crc_by_name = {}
        for entry in lrfs['entries']:
            if entry['name'] == 'Linux_rfs.img':
                crc_by_name[entry['name']] = crc32_file(args.rfs)
            elif entry['name'] != 'HASHLISTEX.DAT':
                crc_by_name[entry['name']] = crc32_range(source, entry['offset'], entry['size'])
        hash_entry = next(entry for entry in lrfs['entries'] if entry['name'] == 'HASHLISTEX.DAT')
        hash_blob = rebuild_hashlistex(
            read_exact(source, hash_entry['offset'], hash_entry['size']), lrfs, crc_by_name)
        replacements = {
            ('NAVILRFS', 'Linux_rfs.img'): ('file', args.rfs, rootfs_size),
            ('NAVILRFS', 'HASHLISTEX.DAT'): ('bytes', hash_blob, len(hash_blob)),
        }

        plan = []
        output_offset = header_size
        for section in sections:
            for entry in section['entries']:
                replacement = replacements.get((section['name'], entry['name']))
                size = replacement[2] if replacement else entry['size']
                struct.pack_into('>Q', header, entry['new_table_offset'] + 0x88, size)
                struct.pack_into('>Q', header, entry['new_table_offset'] + 0x90, output_offset)
                plan.append((output_offset, section['name'], entry, replacement, size))
                output_offset += size
        if output_offset != TARGET_SIZE:
            raise ValueError(f'output size would be {output_offset}, expected {TARGET_SIZE}')

        with open(args.out, 'wb') as output:
            if output.write(header) != len(header):
                raise OSError('short header write')
            for expected_offset, group_name, entry, replacement, size in plan:
                if output.tell() != expected_offset:
                    raise OSError(f'output position mismatch at {group_name}/{entry["name"]}')
                if not replacement:
                    copy_exact(source, output, entry['offset'], size)
                elif replacement[0] == 'bytes':
                    if output.write(replacement[1]) != size:
                        raise OSError(f'short write for {group_name}/{entry["name"]}')
                else:
                    with open(replacement[1], 'rb') as replacement_file:
                        copy_exact(replacement_file, output, 0, size)
        actual_size = os.path.getsize(args.out)
        if actual_size != TARGET_SIZE:
            raise ValueError(f'wrote {actual_size} bytes, expected {TARGET_SIZE}')
    print(f'wrote {args.out}: {TARGET_SIZE:,} bytes; groups={TARGET_GROUPS}; offsets={[hex(x) for x in TARGET_OFFSETS]}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--src', required=True, help='verified official ALLUPD-NAVI.pkg, opened read-only')
    parser.add_argument('--rfs', required=True)
    parser.add_argument('--version', default=DEFAULT_TARGET_VERSION,
                        help=f'bumped group version written into the package (default {DEFAULT_TARGET_VERSION})')
    parser.add_argument('--official-sha256', default=OFFICIAL_SHA256,
                        help='expected SHA-256 of the official source package')
    parser.add_argument('--out', required=True)
    build(parser.parse_args())


if __name__ == '__main__':
    main()
