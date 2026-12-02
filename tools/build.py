#!/usr/bin/env python3
"""Build a mod image from stock V2.7.0.7 and a list of module files.

A module is JSON: {"name", "description", "patches": [...]}. Each patch has an
MCU address `addr` and one of:
  {"find": "hex", "replace": "hex"}       same-length bytes, `find` must match stock
  {"find": "hex", "asm": "thumb asm"}     code assembled at addr, same length as find
  {"find_crc32": "hex", "replace": "hex"} overwrite vendor data checked by CRC32 (not copied here)
  {"cave": true, "asm": "thumb asm"}      new code in the reserved cave (dead CJK glyphs)
  {"cave": true, "text": "ascii"}         NUL-terminated ASCII string in the cave
  "reads_config": true                    reviewed code that only READS the config block 0x11000
                                          (the save routine and the ROM flash API stay forbidden)
Thumb is assembled with keystone and every instruction is round-tripped
through capstone (keystone mis-encodes conditional wide branches).

The build refuses: a non-stock input, a `find` mismatch, overlapping patches,
a cave outside CAVE, and any new reference to the config flash writer
(tools/flash_guard.py).

  build.py <stock.bin> <out.bin> <module.json>...
"""
import json
import re
import sys
import zlib
from dataclasses import dataclass

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from capstone.arm import ARM_OP_IMM
from keystone import KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_V8, Ks   # V8: Thumb with udiv/sdiv (Cortex-M33 has them)

from flash_guard import flash_write_refs

STOCK_CRC32 = 0xB43E8C2D
DELTA = 0x11000                      # MCU address = file offset + DELTA
CAVE = range(0x66600, 0x6C249)       # our code: rest of the CJK code area; 0x66000..0x664F0 is giray's (stream, REL)


class BuildError(Exception):
    pass


@dataclass
class Patch:
    module: str
    note: str
    offset: int
    new: bytes
    find: bytes | None
    cave: bool
    find_crc32: int | None = None
    reads_config: bool = False


def _hex(s):
    return bytes.fromhex(s.replace(' ', ''))


def _statements(asm):
    """Split asm into (labels, instruction) pairs, one per instruction."""
    out, pending = [], []
    for stmt in (s.strip() for s in asm.split(';')):
        while (m := re.match(r'^(\w+):\s*(.*)$', stmt)):
            pending.append(m.group(1))
            stmt = m.group(2)
        if stmt:
            out.append((pending, stmt))
            pending = []
    if pending:
        raise BuildError(f'label {pending} has no instruction')
    return out


def assemble(asm, addr):
    code = bytes(Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_V8).asm(asm, addr)[0])
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    md.detail = True
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_V8)
    insns = list(md.disasm(code, addr))
    for ins in insns:
        again = bytes(ks.asm(f'{ins.mnemonic} {ins.op_str}', ins.address)[0])
        if again != bytes(ins.bytes):
            raise BuildError(f'0x{ins.address:X} {ins.mnemonic} {ins.op_str}: keystone/capstone disagree')
    # keystone silently wraps out-of-range label branches (e.g. cbz/cbnz > 126 B): check every label target
    stmts = _statements(asm)
    if len(stmts) != len(insns):
        raise BuildError(f'0x{addr:X}: {len(insns)} instructions for {len(stmts)} statements, cannot check labels')
    labels = {name: ins.address for (names, _), ins in zip(stmts, insns) for name in names}
    for (_, text), ins in zip(stmts, insns):
        for name in set(re.findall(r'\b([A-Za-z_]\w*)\b', text.split(None, 1)[-1])) & labels.keys():
            targets = [op.imm for op in ins.operands if op.type == ARM_OP_IMM]
            if targets != [labels[name]]:
                raise BuildError(f'0x{ins.address:X} {ins.mnemonic} {ins.op_str}: label {name} is at '
                                 f'0x{labels[name]:X} (branch out of range?)')
    return code


def resolve(module):
    name = module.get('name', '?')
    out = []
    for p in module['patches']:
        addr = int(p['addr'], 0)
        if 'asm' in p:
            new = assemble(p['asm'], addr)
        elif 'text' in p:
            new = p['text'].encode('ascii') + bytes(1)
        else:
            new = _hex(p['replace'])
        find = _hex(p['find']) if 'find' in p else None
        if find is not None and len(find) != len(new):
            raise BuildError(f'{name} 0x{addr:X}: find/replace length differ ({len(find)} vs {len(new)})')
        crc = int(p['find_crc32'], 16) if 'find_crc32' in p else None
        out.append(Patch(name, p.get('note', ''), addr - DELTA, new, find, bool(p.get('cave')), crc,
                         bool(p.get('reads_config'))))
    return out


def build(stock: bytes, modules) -> bytes:
    if zlib.crc32(stock) != STOCK_CRC32:
        raise BuildError('input is not stock V2.7.0.7 (crc32 B43E8C2D)')
    patches = sorted((p for m in modules for p in resolve(m)), key=lambda p: p.offset)
    for a, b in zip(patches, patches[1:]):
        if a.offset + len(a.new) > b.offset:
            raise BuildError(f'overlap: {a.module} 0x{a.offset + DELTA:X} and {b.module} 0x{b.offset + DELTA:X}')
    image = bytearray(stock)
    for p in patches:
        addr = p.offset + DELTA
        if p.cave:
            if addr not in CAVE or addr + len(p.new) - 1 not in CAVE:
                raise BuildError(f'{p.module} 0x{addr:X}: cave outside 0x{CAVE.start:X}..0x{CAVE.stop:X}')
        elif p.find_crc32 is not None:
            got = zlib.crc32(stock[p.offset:p.offset + len(p.new)])
            if got != p.find_crc32:
                raise BuildError(f'{p.module} 0x{addr:X}: find_crc32 mismatch (stock {got:08X})')
        elif p.find is None:
            raise BuildError(f'{p.module} 0x{addr:X}: patch outside the cave needs `find` or `find_crc32`')
        elif stock[p.offset:p.offset + len(p.find)] != p.find:
            raise BuildError(f'{p.module} 0x{addr:X}: find mismatch '
                             f'(stock {stock[p.offset:p.offset + len(p.find)].hex()})')
        image[p.offset:p.offset + len(p.new)] = p.new
    read_ok = [range(p.offset + DELTA, p.offset + DELTA + len(p.new)) for p in patches if p.reads_config]
    refs = flash_write_refs(stock, bytes(image), config_read_ok=read_ok)
    if refs:
        raise BuildError('new references to the config flash writer:\n' + '\n'.join(refs))
    return bytes(image)


def main():
    stock_path, out_path, *module_paths = sys.argv[1:]
    modules = [json.load(open(m, encoding='utf-8')) for m in module_paths]
    image = build(open(stock_path, 'rb').read(), modules)
    open(out_path, 'wb').write(image)
    print(f'{out_path}: crc32 {zlib.crc32(image):08X}, modules: {", ".join(m["name"] for m in modules)}')


if __name__ == '__main__':
    try:
        main()
    except BuildError as e:
        sys.exit(f'BUILD FAILED: {e}')
