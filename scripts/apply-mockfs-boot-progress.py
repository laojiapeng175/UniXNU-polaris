#!/usr/bin/env python3
"""Inject MainAgent's framebuffer boot-progress console + exit1/proc_exit caller
traces into XNU after the git-apply patch loop and installhdrs phase.

Idempotent for both boot_progress block and /* BP_TRACE */ ... /* BP_TRACE_END */ blocks.
"""
from pathlib import Path
import os
import re
import subprocess
import sys

ROOT = Path(sys.argv[1]).resolve()
XNU = ROOT / '.cache/xnu-work'
INJECTOR = Path('/Users/laojiapeng/Doubao/chats/2026-12-29/new-chat/工作区/polaris-移植/L2-mockfs-build/apply-boot-progress.py')

subprocess.run([sys.executable, str(INJECTOR), str(XNU)], check=True)

# 1. Ensure boot_progress.h defines XNU_BOOT_PROGRESS 1 without -D redefinition warnings.
hdr = XNU / 'osfmk/kern/boot_progress.h'
h = hdr.read_text()
# Strip any previous plain define or our guard block, normalize cleanly.
h = h.replace('#ifdef XNU_BOOT_PROGRESS\n#undef XNU_BOOT_PROGRESS\n#endif\n#define XNU_BOOT_PROGRESS 1', '')
h = h.replace('#define XNU_BOOT_PROGRESS 1\n', '').replace('#define XNU_BOOT_PROGRESS 1', '')
anchor = '#define XNU_BOOT_PROGRESS_H'
assert anchor in h, 'boot_progress.h include guard missing'
fixed = (anchor + '\n#ifdef XNU_BOOT_PROGRESS\n#undef XNU_BOOT_PROGRESS\n#endif\n'
         '#define XNU_BOOT_PROGRESS 1')
h = h.replace(anchor, fixed, 1)
hdr.write_text(h)

hdr_bytes = hdr.read_bytes()
sdk_root = Path(os.environ.get('KERNEL_SDKROOT', str(ROOT / '.cache/fakeroot')))
targets = [
    ROOT / 'build/xnu/obj/EXPORT_HDRS/osfmk/kern/boot_progress.h',
    ROOT / 'build/xnu/ios-obj/EXPORT_HDRS/osfmk/kern/boot_progress.h',
    sdk_root / 'usr/local/include/kernel/kern/boot_progress.h',
]
for t in targets:
    if t.parent.is_dir() or t.parent.parent.is_dir() or 'usr/local/include/kernel/kern' in str(t):
        t.parent.mkdir(parents=True, exist_ok=True)
        if t.exists():
            t.chmod(0o644)
        t.write_bytes(hdr_bytes)
        print('synced header ->', t)

# 2. kern_exit.c: /* BP_TRACE */ caller trace + hold initproc critical exit (no panic).
kp = XNU / 'bsd/kern/kern_exit.c'
s = kp.read_text()
# Remove previous BP_TRACE blocks (idempotent) and previous extern declaration.
s = re.sub(r'\n?/\* BP_TRACE \*/.*?/\* BP_TRACE_END \*/\n?', '\n', s, flags=re.S)
s = s.replace('extern void boot_progress_hexline(const char *, uint64_t, uint64_t, uint64_t); /* BP_TRACE_DECL */\n', '')

decl_anchor = '#include <kern/boot_progress.h>'
assert decl_anchor in s
s = s.replace(decl_anchor, decl_anchor + '\nextern void boot_progress_hexline(const char *, uint64_t, uint64_t, uint64_t); /* BP_TRACE_DECL */', 1)

def insert_once(text, anchor, insert_before=True):
    assert text.count(anchor) == 1, f'anchor count != 1 ({text.count(anchor)}): {anchor!r}'
    return text.replace(anchor, (insert_before and (anchor is not None) and '') or '', 0) if False else (
        text.replace(anchor, insert + anchor, 1) if insert_before else text.replace(anchor, anchor + insert, 1)
    )

def do_insert(text, anchor, insert, before=True):
    assert text.count(anchor) == 1, f'anchor count != 1 ({text.count(anchor)}): {anchor!r}'
    if before:
        return text.replace(anchor, insert + anchor, 1)
    return text.replace(anchor, anchor + insert, 1)

# a) exit1 start
b_exit1 = (
    '/* BP_TRACE */\n'
    '\tif (proc_getpid(p) == 1) { boot_progress_hexline("EXIT1 rv_lr_ret", (uint64_t)(uint32_t)rv, '
    '(uint64_t)__builtin_return_address(0), (uint64_t)(uintptr_t)retval); }\n'
    '/* BP_TRACE_END */\n'
)
s = do_insert(s, 'exit1(proc_t p, int rv, int *retval)\n{\n', b_exit1, before=False)

# b) exit syscall start
b_sys = (
    '/* BP_TRACE */\n'
    '\tif (proc_getpid(current_proc()) == 1) { boot_progress_hexline("SYS_EXIT uap_rval", '
    '(uint64_t)uap->rval, (uint64_t)__builtin_return_address(0), 0); }\n'
    '/* BP_TRACE_END */\n'
)
s = do_insert(s, 'exit(proc_t p, struct exit_args *uap, int *retval)\n{\n', b_sys, before=False)

# c) proc_exit start before proc_lock(p)
b_proc = (
    '\t/* BP_TRACE */\n'
    '\tif (proc_getpid(p) == 1) {\n'
    '\t\tuintptr_t fp0 = (uintptr_t)__builtin_frame_address(0);\n'
    '\t\tuint64_t lr1 = 0, lr2 = 0;\n'
    '\t\tif ((fp0 >> 32) == 0xfffffff0ULL || (fp0 >> 32) == 0xfffffff7ULL || (fp0 >> 32) == 0xfffffff6ULL) {\n'
    '\t\t\tlr1 = *(volatile uint64_t *)(fp0 + 8);\n'
    '\t\t\tuintptr_t fp_prev = *(volatile uintptr_t *)fp0;\n'
    '\t\t\tif ((fp_prev >> 32) == (fp0 >> 32)) lr2 = *(volatile uint64_t *)(fp_prev + 8);\n'
    '\t\t}\n'
    '\t\tboot_progress_hexline("PROCEXIT lr1_lr2", lr1, lr2, (uint64_t)fp0);\n'
    '\t}\n'
    '\t/* BP_TRACE_END */\n'
)
s = do_insert(s, '\tproc_lock(p);\n\tproc_transstart(p, 1, 0);', b_proc, before=True)

# d) proc_handle_critical_exit start: hold initproc on screen instead of panic.
b_crit = (
    '\t/* BP_TRACE */\n'
    '\tif (p == initproc) {\n'
    '\t\tboot_progress_critical_exit(proc_getpid(p), "initproc critical exit", 22);\n'
    '\t\tboot_progress_hexline("CRITEXIT rv_lr", (uint64_t)(uint32_t)rv, '
    '(uint64_t)__builtin_return_address(0), (uint64_t)p->p_exit_reason);\n'
    '\t\tboot_progress_stage("HOLD initproc critical-exit (no panic)");\n'
    '\t\tfor (;;) { __asm__ volatile("nop"); }\n'
    '\t}\n'
    '\t/* BP_TRACE_END */\n'
)
s = do_insert(s, 'static void\nproc_handle_critical_exit(proc_t p, int rv)\n{\n', b_crit, before=False)

kp.write_text(s)
print('kern_exit.c BP_TRACE patches applied OK')

# 3. Force rebuild of touched/boot_progress consumers + final link.
obj = ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'
for sub, names in [('osfmk', ['arm_init', 'startup', 'video_console', 'serial_console', 'sleh']),
                   ('bsd', ['bsd_init', 'kern_exec', 'kern_exit']),
                   ('pexpert', ['pe_kprintf'])]:
    for name in names:
        for ext in ('.o', '.cpo'):
            (obj / sub / 'DEVELOPMENT' / (name + ext)).unlink(missing_ok=True)
(obj / 'mach.development.bcm2837.unstripped.noctf').unlink(missing_ok=True)
