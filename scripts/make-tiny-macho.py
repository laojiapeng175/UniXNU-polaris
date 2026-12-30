#!/usr/bin/env python3
"""Generate a minimal self-contained ARM64 Mach-O MH_EXECUTE file for mockfs root testing."""
import struct, sys

out_path = sys.argv[1]
# Load commands: LC_SEGMENT_64 (__TEXT), LC_MAIN
segname = b"__TEXT" + b"\x00" * 10
# Build at vmaddr 0x100000000
filesize = 0x4000
seg = struct.pack("<II16sQQQQiiII", 0x19, 72, segname, 0x100000000, filesize, 0, filesize, 5, 3, 0, 0)
# LC_MAIN = 0x80000028, size 24, entryoff = 0x1000
main_lc = struct.pack("<IIQQ", 0x80000028, 24, 0x1000, 0)
# place a tiny __TEXT section (flags: instruction | code) after segment header
sectname = b"__text" + b"\x00" * 10
section = struct.pack("<16s16sQQIIIIIIII", sectname, segname, 0x100001000, 4, 0x1000, 2, 0, 0, 0x80000400, 0, 0, 0)
seg_fixed = seg[:56] + struct.pack("<I", 1) + section + seg[60:]
# rebuild properly: segment_command_64 = 72 bytes with nsects at offset 64
seg_fixed = bytearray(struct.pack("<II16sQQQQiiII", 0x19, 152, segname, 0x100000000, filesize, 0, filesize, 7, 5, 1, 0))
seg_fixed = bytes(seg_fixed) + section
ncmds = 2
sizeofcmds = len(seg_fixed) + len(main_lc)
hdr = struct.pack("<8I", 0xfeedfacf, 0x100000c, 0, 2, ncmds, sizeofcmds, 0x200085, 0)
macho = bytearray(hdr + seg_fixed + main_lc)
macho += b"\x00" * (0x1000 - len(macho))
# ARM64 code at entry offset 0x1000: mov x0, #0 ; svc #0x80 (exit) -> loops via b .
macho += struct.pack("<3I", 0xd2800000, 0xd4001001, 0x14000000)
macho += b"\x00" * (filesize - len(macho))
open(out_path, "wb").write(macho)
print("wrote tiny Mach-O", out_path, len(macho), "bytes")
