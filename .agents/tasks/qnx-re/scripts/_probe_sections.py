import sys
from elftools.elf.elffile import ELFFile
p = sys.argv[1]
with open(p, 'rb') as fh:
    f = ELFFile(fh)
    print("machine", f.header.e_machine, "type", f.header.e_type)
    for s in f.iter_sections():
        if s['sh_size']:
            print(f"{s.name:18} addr={s['sh_addr']:#x} size={s['sh_size']:#x} off={s['sh_offset']:#x}")
    # check if 0x327760 falls in a section
    tgt = 0x327760
    for s in f.iter_sections():
        a = s['sh_addr']
        if a <= tgt < a + s['sh_size']:
            print(f"0x327760 -> section {s.name} fileoff={s['sh_offset'] + (tgt - a):#x}")
