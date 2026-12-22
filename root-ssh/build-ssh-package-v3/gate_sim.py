#!/usr/bin/env python3
"""Offline gate simulation for a custom TG1CMM package.

Replicates the soft_vup v14 (US) acceptance gates evidenced by the US binary RE:
  G1 header_size: != 0, >= 116, < filesize            (rpanz_fileope_read_updatepackage 0x50e7c1/0x50e7dc)
  G2 TOC parse: sections/entries in range             (same function)
  G3 integ check: >= NAVIHVOS+NAVILRFS, consistent    (mvup_data_access_verchk_result_integ_check 0x4d2cb0)
     after_verup_ver across shipped groups
  G4 version gate: 13 chars, charset [-0-9A-Z]\\{I,O,Q},  (rpvcmn_check_verformat 0x527090,
     strncmp(ver+6, 7), after <= current -> NO_UPDATE   Rpvcmn_compare_integrated_version 0x527c80)
  G5 KEY_REVOKE: absence tolerated                    (mvup_fileope_check_key_revocation_file 0x4c6b10)
  G6 HASHLISTEX CRC-32 (BE, zlib) per group           (rpdac_calc_crc32_value; format R2.1)
  G7 signed entries byte-identical to base            (bzImage + linux.config_N + .sign; RSA layer)
  G8 CSV assy match + folder/pkg presence             (rpanz_fileope_read_mnginfo_file logic)

Usage: gate_sim.py <pkg> [--current TG1CMM160-980] [--assy 468700478]
"""
import os, struct, sys, zlib
from validate_pkg import parse_header, validate_structure


def validate_pre_gate(parsed, expected_version):
    return validate_structure(parsed, expected_version)


def u32(b, o): return struct.unpack_from('>I', b, o)[0]
def u64(b, o): return struct.unpack_from('>Q', b, o)[0]
def cstr(b, o, m=0x80):
    end = b.find(b'\x00', o, o + m)
    if end < 0: end = o + m
    return b[o:end]

CHARSET = set('-0123456789ABCDEFGHJKLMNPRSTUVWXYZ')  # no I, O, Q (bitmask 0x3febeff01ff9)
SIGNED = {'bzImage', 'bzImage.sign'} | {f'linux.config_{i}' for i in range(1, 7)} | {f'linux.config_{i}.sign' for i in range(1, 7)}

def crc32_range(f, off, size):
    c = 0
    f.seek(off)
    rem = size
    while rem:
        ch = f.read(min(1 << 20, rem))
        if not ch: break
        c = zlib.crc32(ch, c)
        rem -= len(ch)
    return c & 0xffffffff

def main():
    pkg = sys.argv[1]
    current = 'TG1CMM160-980'
    assy = '468700478'
    fast = '--fast' in sys.argv  # skip streamed G6/G7 (for quick negative controls)
    if '--current' in sys.argv: current = sys.argv[sys.argv.index('--current') + 1]
    if '--assy' in sys.argv: assy = sys.argv[sys.argv.index('--assy') + 1]
    # Official source package (G7 signed-entry identity) and REPRO_MNG.csv (G8).
    # Default to this workspace's firmware store; override with --basepkg / --csv.
    here = os.path.dirname(os.path.abspath(__file__))
    firmware_dir = os.path.normpath(os.path.join(here, '..', '..', 'local-files', 'local-data', 'firmware', 'us', 'a14'))
    basepkg = os.path.join(firmware_dir, 'ALLUPD-NAVI.pkg')
    csvp = os.path.join(firmware_dir, 'REPRO_MNG.csv')
    if '--basepkg' in sys.argv: basepkg = sys.argv[sys.argv.index('--basepkg') + 1]
    if '--csv' in sys.argv: csvp = sys.argv[sys.argv.index('--csv') + 1]
    base = os.path.join(os.path.dirname(os.path.abspath(pkg)), 'ALLUPD-NAVI-base-copy.pkg')
    fails = []
    def check(name, ok, detail=''):
        print(f'  [{"PASS" if ok else "FAIL"}] {name} {detail}')
        if not ok: fails.append(name)

    fsz = os.path.getsize(pkg)
    with open(pkg, 'rb') as f:
        hdr = f.read(0x4000)
        hs = u32(hdr, 0)
        try:
            parsed = parse_header(hdr[:hs], fsz)
            pkg_version = parsed['groups'][0]['version'] if parsed['groups'] else ''
            canonical_errors = validate_pre_gate(parsed, pkg_version)
        except (ValueError, struct.error) as error:
            canonical_errors = [str(error)]
        print('G0 canonical package structure:')
        for error in canonical_errors:
            check(f'canonical: {error}', False)
        if canonical_errors:
            print('\n== FAILURES: canonical package structure ==')
            sys.exit(1)
        check('canonical NAVIHVOS,NAVILRFS layout', True,
              f'offsets=0x64,0xbf8 header_size=0xd74 version={pkg_version}')
        print('G1 header gates:')
        check('header_size != 0', hs != 0, f'=0x{hs:x}')
        check('header_size >= 116', hs >= 116)
        check('header_size < filesize', hs < fsz, f'0x{hs:x} < 0x{fsz:x}')
        check('format tag TIFF', hdr[0x54:0x58] == b'TIFF')

        sec_count = u32(hdr, 0x58)
        sec_offs = [u32(hdr, 0x5C + 4*i) for i in range(sec_count)]
        sections = []
        ok_ranges = True
        for si, so in enumerate(sec_offs):
            sname = cstr(hdr, so + 0x04, 0x24).decode()
            sver = cstr(hdr, so + 0x28, 0x20).decode()
            ecount = u32(hdr, so + 0x48)
            entries = []
            for ei in range(ecount):
                eo = so + 0x4C + ei * 0x98
                ename = cstr(hdr, eo + 0x04, 0x80).decode('latin-1')
                size = u64(hdr, eo + 0x88); off = u64(hdr, eo + 0x90)
                if not (0 <= off < fsz and off + size <= fsz): ok_ranges = False
                entries.append((ename, size, off))
            sections.append((sname, sver, entries))
        print('G2 TOC:')
        check('entry ranges valid', ok_ranges)

        print('G3 integ check (mono-group rejection + version consistency):')
        names = {s[0] for s in sections}
        check('ships NAVIHVOS + NAVILRFS', {'NAVIHVOS', 'NAVILRFS'} <= names, str(sorted(names)))
        vers = {s[1] for s in sections}
        check('after_verup_ver consistent across groups', len(vers) == 1, str(vers))
        after = next(iter(vers))

        print('G4 version gate:')
        check('len == 13', len(after) == 13, after)
        check('charset ok', set(after) <= CHARSET, ''.join(sorted(set(after) - CHARSET)))
        check('after > current (last 7)', after[6:13] > current[6:13], f'{after[6:13]} vs {current[6:13]}')

        print('G5 KEY_REVOKE:')
        kr = [e for _, _, es in sections for e, _, _ in es
              if len(e) == 22 and e[:10] == 'KEY_REVOKE' and e[18:22] == '.DAT' and not e.startswith('.')]
        check('no KEY_REVOKE entry (absence tolerated)', not kr, str(kr))

        print('G6 HASHLISTEX CRC-32 (streamed):')
        if fast: print('  [SKIP] --fast')
        for sname, sver, entries in [] if fast else sections:
            hl = next(((n, s, o) for n, s, o in entries if n == 'HASHLISTEX.DAT'), None)
            if not hl:
                check(f'{sname} HASHLISTEX present', False); continue
            f.seek(hl[2]); d = f.read(hl[1])
            hsize, cnt, esz, flags = struct.unpack_from('>4H', d, 0)
            listed = {}
            for i in range(cnt):
                off = 16 + i * esz
                nm = d[off:off+128].split(b'\x00')[0].decode('latin-1')
                listed[nm] = struct.unpack_from('>I', d, off + 128)[0]
            for ename, esize, eoff in entries:
                if ename == 'HASHLISTEX.DAT': continue
                c = crc32_range(f, eoff, esize)
                want = listed.get(ename)
                check(f'{sname}/{ename} crc', c == want, f'calc=0x{c:08x} listed=0x{want:08x}' if want is not None else 'not listed')
            extra = set(listed) - {e for e, _, _ in entries}
            check(f'{sname} no orphan hashlist records', not extra, str(extra))

        print('G7 signed entries byte-identical to official base:')
        if fast: print('  [SKIP] --fast')
        if not fast and os.path.abspath(pkg) != os.path.abspath(basepkg):
            import hashlib
            bh = open(basepkg, 'rb')
            bhdr = bh.read(0x4000)
            bsec_offs = [u32(bhdr, 0x5C + 4*i) for i in range(u32(bhdr, 0x58))]
            bmap = {}
            for so in bsec_offs:
                for ei in range(u32(bhdr, so + 0x48)):
                    eo = so + 0x4C + ei * 0x98
                    bmap[cstr(bhdr, eo + 0x04, 0x80).decode('latin-1')] = (u64(bhdr, eo + 0x88), u64(bhdr, eo + 0x90))
            for sname, sver, entries in sections:
                for ename, esize, eoff in entries:
                    if ename not in SIGNED: continue
                    bsize, boff = bmap[ename]
                    same = esize == bsize
                    if same:
                        f.seek(eoff); bh.seek(boff)
                        rem = esize
                        while rem and same:
                            a = f.read(min(1 << 20, rem)); b = bh.read(min(1 << 20, rem))
                            same = a == b; rem -= len(a)
                    check(f'{sname}/{ename} identical', same)
            bh.close()
        else:
            print('  [SKIP] pkg is the base itself')

    print('G8 CSV assy match (REPRO_MNG.csv):')
    rows = [l.split(',') for l in open(csvp, encoding='utf-8', errors='replace').read().splitlines()[1:] if l.strip()]
    hit = None
    for r in rows:
        field = r[0]
        if len(field) < len(assy): continue
        ok = all(fc == '*' or fc == ac for fc, ac in zip(field, assy))
        if ok: hit = r; break
    check('assy row matches', hit is not None, f'assy={assy} -> {hit[0] if hit else None} MSOC={hit[1] if hit else None}')
    if hit:
        check('row MSOC folder matches pkg family', hit[1] == 'TG1CMM', hit[1])

    print('\n== ' + ('ALL GATES PASS' if not fails else f'FAILURES: {fails}') + ' ==')
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()
