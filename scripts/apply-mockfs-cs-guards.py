#!/usr/bin/env python3
"""Mockfs-only source-level NULL guards for the AMFI interface pointer.

Without prelinked AMFI kext (`--no-prelink` source kernel), libkern's global
`amfi` (`const amfi_t *amfi`) stays NULL. XNU's accelerate_entitlement_queries()
and several IOKit entitlement helpers dereference `amfi` without a NULL check,
causing a kernel data abort at [NULL + 0x1a0] during root/vnode code-sign blob
registration.

Only applied to XNU's working tree (.cache/xnu-work) when the selected polaris
defconfig enables CONFIG_XNU_SOURCE_MOCKFS=y (called from build-platform-kernel.py
after build-xnu-4k-baseline.sh's bootstrap git-apply pass and before the final
pass). Baseline polaris_defconfig builds never invoke this script.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
tree = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'out/native/polaris/tree'
xnu = tree / '.cache/xnu-work'
if not xnu.is_dir():
    raise SystemExit(f'XNU working tree not found: {xnu}')

def patch_file(rel, replacements):
    p = xnu / rel
    s = p.read_text()
    changed = False
    for old, new in replacements:
        if new in s:
            continue
        count = s.count(old)
        if count != 1:
            raise SystemExit(f'{rel}: expected 1 match for anchor ({count} found):\n{old}')
        s = s.replace(old, new, 1)
        changed = True
    if changed:
        p.write_text(s)
    print(f'{"patched" if changed else "already patched"}: {rel}')

# 1. ubc_subr.c: accelerate_entitlement_queries NULL-amfi early return success
#    (leaves csb_entitlements NULL, which all cleanup/dict-copy paths already handle),
#    and belt-and-suspenders NULL check in cs_blob_cleanup before invalidate/release.
patch_file('bsd/kern/ubc_subr.c', [
    (
        'accelerate_entitlement_queries(\n\tstruct cs_blob *cs_blob)\n{\n\tkern_return_t ret = KERN_NOT_SUPPORTED;\n',
        'accelerate_entitlement_queries(\n\tstruct cs_blob *cs_blob)\n{\n\tkern_return_t ret = KERN_NOT_SUPPORTED;\n\n'
        '\t/* MOCKFS_AMFI_NULL_GUARD: no AMFI kext bridge in source-only mockfs kernel */\n'
        '\tif (amfi == NULL) {\n\t\treturn 0;\n\t}\n'
    ),
])

# 2. IOKit entitlement helpers that call amfi->OSEntitlements without checking amfi.
patch_file('iokit/bsddev/IOKitBSDInit.cpp', [
    (
        'if (task == kernel_task || entitlement == NULL || value == NULL) {\n\t\treturn false;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);',
        'if (task == kernel_task || entitlement == NULL || value == NULL || amfi == NULL) {\n\t\treturn false;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);'
    ),
    (
        'if (task == kernel_task || entitlement == NULL) {\n\t\treturn false;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);',
        'if (task == kernel_task || entitlement == NULL || amfi == NULL) {\n\t\treturn false;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);'
    ),
    (
        'if (task == kernel_task || entitlement == NULL) {\n\t\treturn NULL;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);',
        'if (task == kernel_task || entitlement == NULL || amfi == NULL) {\n\t\treturn NULL;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);'
    ),
])
patch_file('iokit/Kernel/IOUserClient.cpp', [
    (
        'if (task == kernel_task || entitlement == NULL) {\n\t\treturn NULL;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);',
        'if (task == kernel_task || entitlement == NULL || amfi == NULL) {\n\t\treturn NULL;\n\t}\n\tproc_t proc = (proc_t)get_bsdtask_info(task);'
    ),
])
