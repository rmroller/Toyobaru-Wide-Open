#!/usr/bin/env python3
"""Hex-dump a slice of a file: python hexhead.py <file> <start> <len>"""
import sys
path, start, length = sys.argv[1], int(sys.argv[2], 0), int(sys.argv[3], 0)
with open(path, "rb") as f:
    f.seek(start); data = f.read(length)
for i in range(0, len(data), 16):
    row = data[i:i+16]
    hexs = " ".join(f"{b:02x}" for b in row)
    text = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
    print(f"{start+i:08x}  {hexs:<47}  {text}")
