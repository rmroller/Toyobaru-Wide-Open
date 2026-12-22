import sys
from elftools.elf.elffile import ELFFile
p = sys.argv[1]
with open(p, 'rb') as fh:
    f = ELFFile(fh)
    print("segments:")
    for seg in f.iter_segments():
        if seg['p_type'] == 'PT_LOAD':
            print(f"  LOAD vaddr={seg['p_vaddr']:#x} filesz={seg['p_filesz']:#x} memsz={seg['p_memsz']:#x} off={seg['p_offset']:#x} flags={seg['p_flags']}")
    dyn = f.get_section_by_name('.dynsym')
    try:
        from elftools.elf.dynamic import DynamicSegment
        for seg in f.iter_segments():
            if seg['p_type'] == 'PT_DYNAMIC':
                names = [t.entry.d_tag for t in seg.iter_tags()]
                print("dyn tags:", sorted(set(str(n) for n in names)))
    except Exception as e:
        print("dyn err", e)
    syms = 0
    for name in ('.dynsym',):
        s = f.get_section_by_name(name)
        if s:
            syms = s.num_symbols()
    print("dynsym count via section:", syms)
