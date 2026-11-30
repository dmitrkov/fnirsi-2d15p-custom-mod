#!/usr/bin/env python3
"""Find new references to the config-flash writer in a patched image.

Compares a patched image with stock and checks only the bytes that changed
(plus a few bytes around them): disassembled code and 4-byte words. Reports
references to the settings save routine 0x31DF0, the ROM flash API
(0x110004xx) and the config block itself (flash 0x11000..0x11FFF).

Limit: it sees direct references only. A changed branch into existing code
that later saves settings is not detected; review such hooks by hand.

  flash_guard.py <stock.bin> <patched.bin>     exit 1 if anything is found
"""
import struct
import sys

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from capstone.arm import ARM_OP_IMM

APP_OFF, APP_SIZE, DELTA = 0x1000, 0x6A9C0, 0x11000
CONTEXT = 4


def _forbidden(value):
    v = value & ~1
    if v == 0x31DF0:
        return 'settings save 0x31DF0'
    if 0x11000400 <= v < 0x11000500:
        return f'ROM flash API 0x{v:08X}'
    if 0x11000 <= v < 0x12000:
        return f'config block 0x{v:05X}'
    return None


def _changed_runs(stock, patched):
    runs, i, end = [], APP_OFF, APP_OFF + APP_SIZE
    while i < end:
        if stock[i] != patched[i]:
            j = i
            while j < end and stock[j] != patched[j]:
                j += 1
            runs.append((max(APP_OFF, i - CONTEXT) & ~1, min(end, j + CONTEXT)))
            i = j
        else:
            i += 1
    return runs


def _code_refs(blob, addr, md):
    movw = {}
    for ins in md.disasm(blob, addr):
        if ins.id == 0:          # bytes that are not an instruction (skipdata)
            continue
        imms =[op.imm for op in ins.operands if op.type == ARM_OP_IMM]
        if ins.mnemonic == 'movw' and imms:
            movw[ins.operands[0].reg] = imms[0]
            continue
        if ins.mnemonic == 'movt' and imms and ins.operands[0].reg in movw:
            imms = [(imms[0] << 16) | movw.pop(ins.operands[0].reg)]
        for imm in imms:
            what = _forbidden(imm)
            if what:
                yield ins.address, f'0x{ins.address:06X} {ins.mnemonic} {ins.op_str}: {what}'


def flash_write_refs(stock: bytes, patched: bytes, config_read_ok=()) -> list[str]:
    """config_read_ok: MCU address ranges of reviewed code that only READS the
    config block; references to the block itself are allowed there (never the
    save routine or the ROM flash API)."""
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    md.detail = True
    md.skipdata = True
    found = []
    for lo, hi in _changed_runs(stock, patched):
        found += _code_refs(patched[lo:hi], lo + DELTA, md)
        for off in range(lo & ~3, hi - 3, 4):
            what = _forbidden(struct.unpack_from('<I', patched, off)[0])
            if what:
                found.append((off + DELTA, f'0x{off + DELTA:06X} word: {what}'))
    allowed = [(a, t) for a, t in found if 'config block' in t and any(a in r for r in config_read_ok)]
    return sorted({t for a, t in found if (a, t) not in allowed})


if __name__ == '__main__':
    refs = flash_write_refs(open(sys.argv[1], 'rb').read(), open(sys.argv[2], 'rb').read())
    print('\n'.join(refs) or 'OK: no new references to the config flash writer')
    sys.exit(1 if refs else 0)
