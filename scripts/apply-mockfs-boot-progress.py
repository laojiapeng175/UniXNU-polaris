#!/usr/bin/env python3
"""Inject MainAgent's framebuffer boot-progress screen console into XNU after the
git-apply patch loop and installhdrs phase (called from build-xnu-4k-baseline.sh).

- Invokes MainAgent's apply-boot-progress.py on <tree>/.cache/xnu-work.
- Makes boot_progress.h #undef any -DXNU_BOOT_PROGRESS=0 before defining it to 1.
- Syncs boot_progress.h into both EXPORT_HDRS locations and SDKROOT header dir
  because build-xnu-4k-baseline.sh skips `make installhdrs` once its stamp exists.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys

ROOT = Path(sys.argv[1]).resolve()
XNU = ROOT / '.cache/xnu-work'
INJECTOR = Path('/Users/laojiapeng/Doubao/chats/2026-12-29/new-chat/工作区/polaris-移植/L2-mockfs-build/apply-boot-progress.py')

subprocess.run([sys.executable, str(INJECTOR), str(XNU)], check=True)

hdr = XNU / 'osfmk/kern/boot_progress.h'
h = hdr.read_text()
guard = '#define XNU_BOOT_PROGRESS_H\n#define XNU_BOOT_PROGRESS 1'
fixed = ('#define XNU_BOOT_PROGRESS_H\n#ifdef XNU_BOOT_PROGRESS\n'
         '#undef XNU_BOOT_PROGRESS\n#endif\n#define XNU_BOOT_PROGRESS 1')
if guard in h:
    hdr.write_text(h.replace(guard, fixed, 1))
elif fixed not in h:
    raise SystemExit('unexpected boot_progress.h state after injection')

hdr_bytes = hdr.read_bytes()
targets = [
    ROOT / 'build/xnu/obj/EXPORT_HDRS/osfmk/kern/boot_progress.h',
    ROOT / 'build/xnu/ios-obj/EXPORT_HDRS/osfmk/kern/boot_progress.h',
]
sdk_hdr = Path(os.environ.get('KERNEL_SDKROOT', str(ROOT / '.cache/fakeroot'))) / 'usr/local/include/kernel/kern/boot_progress.h'
targets.append(sdk_hdr)
for t in targets:
    if t.parent.is_dir() or t == sdk_hdr:
        t.parent.mkdir(parents=True, exist_ok=True)
        if t.exists():
            t.chmod(0o644)
        t.write_bytes(hdr_bytes)
        print('synced header ->', t)

# Ensure consumers of boot_progress.h are rebuilt even on an incremental run.
obj = ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'
for sub, names in [('osfmk', ['arm_init', 'startup', 'video_console', 'serial_console', 'sleh']),
                   ('bsd', ['bsd_init', 'kern_exec', 'kern_exit']),
                   ('pexpert', ['pe_kprintf'])]:
    for name in names:
        for ext in ('.o', '.cpo'):
            p = obj / sub / 'DEVELOPMENT' / (name + ext)
            p.unlink(missing_ok=True)
(obj / 'mach.development.bcm2837.unstripped.noctf').unlink(missing_ok=True)
print('boot_progress header + bsd_init renderer ready')
