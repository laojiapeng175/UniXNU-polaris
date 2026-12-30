#!/usr/bin/env python3
"""Add initrd and rd=md0 to the mockfs unixnu.toml entry."""
from pathlib import Path
import sys

p = Path(sys.argv[1])
text = p.read_text()
lines = []
for line in text.splitlines():
    if line.strip().startswith('args = "'):
        lines.append('initrd = "Payloads/launchd.macho"')
        inner = line.split('"', 1)[1].rsplit('"', 1)[0]
        line = 'args = "rd=md0 ' + inner + '"'
    lines.append(line)
p.write_text("\n".join(lines) + "\n")
