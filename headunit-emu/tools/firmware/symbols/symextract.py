#!/usr/bin/env python3
"""Extract dynamic symbols (exports/imports) from GR86 v11 binaries+libs (basefs+early).
Writes symbols_map.json and symbols_digest.txt under --work."""
import argparse, re, json, subprocess, os


def entries(lsfile):
    out = []
    for line in open(lsfile, encoding='latin1'):
        m = re.match(r'^ *([0-9a-f]{2,}) +([0-9a-f]{2,}) +(\S+)$', line)
        if m and '->' not in line:
            off, size, name = int(m.group(1), 16), int(m.group(2), 16), m.group(3)
            if size:
                out.append((off, size, name))
    return out

def dynsyms(path):
    """Read dynamic symbols that objdump can resolve in this ELF file."""
    with open(path, "rb") as source:
        if source.read(4) != b"\x7fELF":
            return None, None, "non-ELF"
    try:
        r = subprocess.run(['objdump', '-T', path], capture_output=True, text=True, timeout=30)
    except Exception as e:
        return None, None, f'err:{e}'
    if r.returncode != 0:
        return None, None, 'ELF: ' + (r.stderr.strip() or 'dynamic symbols unavailable')
    exports, imports = [], []
    for line in r.stdout.splitlines():
        if '*UND*' in line:
            parts = line.split()
            if len(parts) >= 2 and parts[-1]:
                imports.append({'name': parts[-1], 'size': 0})
            continue
        parts = line.split()
        # export: vaddr(16hex) flags type ndx [size] [version] name
        if len(parts) >= 5 and re.match(r'^[0-9a-f]{16}$', parts[0]):
            if '*ABS*' in line or re.match(r'^[0-9a-f]{16}$', parts[-1]):
                continue  # local line without a name
            name = parts[-1]
            size = 0
            for tok in parts[1:]:
                if re.match(r'^[0-9a-f]{16}$', tok) and tok != parts[0]:
                    size = int(tok, 16)
                    break
            exports.append({'name': name, 'size': size})
    return exports, imports, 'ok'

def demangle(names):
    if not names:
        return []
    try:
        r = subprocess.run(['c++filt'], input='\n'.join(n['name'] for n in names),
                           capture_output=True, text=True, timeout=30)
        dm = r.stdout.splitlines()
        for i, n in enumerate(names):
            n['dem'] = dm[i] if i < len(dm) else n['name']
    except Exception:
        for n in names:
            n.setdefault('dem', n['name'])
    return names

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, help="directory containing the extracted images and listings")
    work = parser.parse_args().work
    tmp = os.path.join(work, "symtmp")
    os.makedirs(tmp, exist_ok=True)
    result = {}
    jobs = [
        ('basefs', f'{work}/basefs_unpacked_g86.img', f'{work}/basefs_ls_g86.txt'),
        ('early', f'{work}/early_unpacked_g86.img', f'{work}/early_ls_g86.txt'),
    ]
    for fsname, img, ls in jobs:
        for off, size, name in entries(ls):
            if not name.startswith(('usr/bin/', 'usr/lib/', 'usr/sbin/')):
                continue
            short = name.replace('/', '_')
            path = f'{tmp}/{short}'
            with open(img, 'rb') as f:
                f.seek(off)
                with open(path, 'wb') as g:
                    g.write(f.read(size))
            exports, imports, kind = dynsyms(path)
            if exports is None:
                result[name] = {'fs': fsname, 'size': size, 'kind': kind}
                continue
            demangle(exports); demangle(imports)
            result[name] = {
                'fs': fsname, 'size': size, 'kind': 'elf',
                'n_exports': len(exports), 'n_imports': len(imports),
                'exports': [{'name': e['name'], 'dem': e.get('dem', e['name']), 'size': e['size']} for e in exports],
                'imports': [{'name': i['name'], 'dem': i.get('dem', i['name'])} for i in imports],
            }
        print(f'{fsname}: {sum(1 for r in result.values() if r["fs"]==fsname)} ficheros', flush=True)
    json.dump(result, open(f'{work}/symbols_map.json', 'w'), indent=1)
    with open(f'{work}/symbols_digest.txt', 'w') as f:
        for name in sorted(result):
            r = result[name]
            if r.get('kind') != 'elf':
                f.write(f'{name}\t[{r.get("kind")}]\t{r["size"]}B\n')
            else:
                f.write(f'{name}\tE={r["n_exports"]} I={r["n_imports"]}\t{r["size"]}B\n')
    print('total:', len(result), '| elf:', sum(1 for r in result.values() if r.get('kind') == 'elf'))

if __name__ == '__main__':
    main()
