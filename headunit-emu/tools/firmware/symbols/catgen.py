#!/usr/bin/env python3
"""Generate the per-component function catalog from symbols_map.json:
- separates C++ boilerplate (std/boost/typeinfo/vtable) from functional functions
- extracts service components (nativesc::X::YService::Z) and properties (XProperty)
Output: research/platform/architecture/hu-functions-map.json (compact) + markdown fragments."""
import argparse, json, re, os, collections
from pathlib import Path


BOILER = re.compile(r'^(std::|boost::|__cxa|__gnu|typeinfo|vtable|VTT |virtual thunk|non-virtual thunk|operator |itin|_init$|_fini$|main$|__deregister|__register|_Unwind|__gxx)')

def is_boiler(name):
    return bool(BOILER.match(name)) or name.startswith('typeinfo') or 'thunk to' in name

def classify(exports):
    """Devuelve (funcionales, boilerplate_count)."""
    fn, nb = [], 0
    for e in exports:
        if is_boiler(e['dem']):
            nb += 1
        else:
            fn.append(e)
    return fn, nb

# pattern nativesc::<Domain>::<Class>Service::<Member> or <Domain>ServiceUser::<Comp>
RE_NS = re.compile(r'nativesc::([A-Za-z0-9_]+)::([A-Za-z0-9_]+?)(?:Service|ServiceUser|ServiceService)?::([A-Za-z0-9_~]+)')
RE_PROP = re.compile(r'^([a-z0-9_]+)_(u|s)::([A-Za-z0-9_]+)Property::')
RE_PLAIN = re.compile(r'^([A-Z][A-Za-z0-9_]{3,})\s*\(')

def catalog_component(path, v):
    exps = v['exports']
    fn, nb = classify(exps)
    comps = collections.defaultdict(set)  # (dominio, clase) -> {componentes}
    props = collections.Counter()   # (dom, lado, prop) -> n
    plain = collections.Counter()   # nombres de funciones C planas
    other = []
    for e in fn:
        dem = e['dem']
        # nativesc::<Dominio>::<ClaseService>::<Componente>::<metodo>
        m = re.match(r'nativesc::([A-Za-z0-9_]+)::([A-Za-z0-9_]+)::([A-Za-z0-9_~]+)::', dem)
        if m:
            comps[(m.group(1), m.group(2))].add(m.group(3).lstrip('_'))
            continue
        # nativesc::<Dominio>::<Clase>::<metodo> (3 niveles)
        m = re.match(r'nativesc::([A-Za-z0-9_]+)::([A-Za-z0-9_]+)::([A-Za-z0-9_~]+)', dem)
        if m:
            comps[(m.group(1), m.group(2))].add('.' + m.group(3))
            continue
        m = RE_PROP.match(dem)
        if m:
            props[(m.group(1), m.group(2), m.group(3))] += 1
            continue
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*\(', dem)
        if m and not dem.startswith(('sc::', 'servicebus::')):
            plain[m.group(1)] += 1
            continue
        other.append(dem[:120])
    imps = v['imports']
    imp_names = collections.Counter()
    notable = []
    for i in imps:
        dem = i['dem']
        if is_boiler(dem):
            continue
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*\(', dem)
        if m:
            imp_names[m.group(1)] += 1
        else:
            notable.append(dem[:100])
    return {
        'path': path, 'fs': v['fs'], 'size': v['size'],
        'n_exports': v['n_exports'], 'n_imports': v['n_imports'],
        'n_boilerplate': nb, 'n_funcionales': len(fn),
        'componentes': {f'{d}::{c}': sorted(m) for (d, c), m in sorted(comps.items())},
        'propiedades': {f'{d}_{l}.{p}': n for (d, l, p), n in sorted(props.items())},
        'funciones_planas': sorted(plain),
        'otros': sorted(set(other))[:80],
        'imports_notables': sorted(imp_names),
        'imports_cpp': sorted(set(notable))[:60],
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path, help="directory containing symbols_map.json")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[3] / "research/platform/architecture/hu-functions-map.json")
    args = parser.parse_args()
    work = args.work
    d = json.loads((work / "symbols_map.json").read_text(encoding="utf8"))
    cat = {}
    for path in sorted(d):
        v = d[path]
        if v.get('kind') != 'elf':
            cat[path] = {'path': path, 'fs': v['fs'], 'size': v['size'], 'kind': ('dynamic-symbol extraction failed' if v.get('kind') == 'not-elf-or-script' else v.get('kind'))}
            continue
        cat[path] = catalog_component(path, v)
    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', encoding='utf8') as output:
        json.dump(cat, output, indent=1, ensure_ascii=False)
    print('JSON:', out, os.path.getsize(out), 'bytes')
    # human-readable digest for writing the architecture map
    with open(f'{work}/cat_digest.txt', 'w') as f:
        for path, c in cat.items():
            if c.get('kind'):
                f.write(f'{path}\t[{c["kind"]}]\n'); continue
            f.write(f'\n== {path} ({c["fs"]}, {c["size"]}B) E={c["n_exports"]} I={c["n_imports"]} fn={c["n_funcionales"]} boiler={c["n_boilerplate"]}\n')
            if c['componentes']:
                for k, comps in list(c['componentes'].items())[:12]:
                    f.write(f'  comp {k}: ' + ', '.join(comps[:50]) + '\n')
            if c['propiedades']:
                f.write('  propiedades: ' + ', '.join(f'{k}({n})' for k, n in list(c['propiedades'].items())[:50]) + '\n')
            if c['funciones_planas']:
                f.write('  planas: ' + ', '.join(c['funciones_planas'][:30]) + '\n')
            if c['imports_notables']:
                f.write('  imports: ' + ', '.join(c['imports_notables'][:25]) + '\n')
    print('digest:', f'{work}/cat_digest.txt')

if __name__ == '__main__':
    main()
