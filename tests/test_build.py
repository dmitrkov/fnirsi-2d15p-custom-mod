"""tools/build.py: modules (MCU addresses, hex or Thumb asm) -> one image."""
import zlib

import pytest
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs

from build import BuildError, build, resolve

CAVE = 0x66600


def disasm(data, addr):
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    return [(i.mnemonic, i.op_str) for i in md.disasm(data, addr)]


def test_hex_patch_uses_mcu_address(stock):
    find = stock[0x2568E:0x25690].hex()          # MCU 0x3668E: movs r3,#2
    [p] = resolve({'patches': [{'addr': '0x3668E', 'find': find, 'replace': '01 23'}]})
    assert p.offset == 0x2568E and p.new == bytes.fromhex('0123')


def test_asm_patch_is_assembled_at_its_address(stock):
    [p] = resolve({'patches': [{'addr': hex(CAVE), 'cave': True, 'asm': 'bl #0x472d0; bx lr'}]})
    assert disasm(p.new, CAVE) == [('bl', '#0x472d0'), ('bx', 'lr')]


def test_build_applies_patches_and_keeps_size(stock):
    image = build(stock, [{'patches': [{'addr': '0x3668E', 'find': '02 23', 'replace': '01 23'}]}])
    assert len(image) == len(stock)
    assert image[0x2568E:0x25690] == b'\x01\x23'
    assert zlib.crc32(image) != zlib.crc32(stock)


def test_build_rejects_wrong_find_bytes(stock):
    with pytest.raises(BuildError, match='find'):
        build(stock, [{'patches': [{'addr': '0x3668E', 'find': '05 23', 'replace': '01 23'}]}])


def test_build_rejects_overlapping_modules(stock):
    a = {'name': 'a', 'patches': [{'addr': hex(CAVE), 'cave': True, 'asm': 'bx lr'}]}
    b = {'name': 'b', 'patches': [{'addr': hex(CAVE), 'cave': True, 'asm': 'nop'}]}
    with pytest.raises(BuildError, match='overlap'):
        build(stock, [a, b])


def test_cave_must_be_inside_the_reserved_area(stock):
    with pytest.raises(BuildError, match='cave'):
        build(stock, [{'patches': [{'addr': '0x3668E', 'cave': True, 'asm': 'bx lr'}]}])


def test_config_block_read_needs_an_explicit_flag(stock):
    read = {'addr': hex(CAVE), 'cave': True, 'asm': 'movw r0, #0x1000; movt r0, #0x1; ldr r0, [r0]; bx lr'}
    with pytest.raises(BuildError, match='config block'):
        build(stock, [{'patches': [read]}])
    assert build(stock, [{'patches': [dict(read, reads_config=True)]}])


def test_read_flag_does_not_cover_other_patches(stock):
    read = {'addr': hex(CAVE), 'cave': True, 'reads_config': True, 'asm': 'bx lr'}
    other = {'addr': hex(CAVE + 0x40), 'cave': True, 'asm': 'movw r0, #0x1000; movt r0, #0x1; bx lr'}
    with pytest.raises(BuildError, match='config block'):
        build(stock, [{'patches': [read, other]}])


def test_vendor_data_is_checked_by_crc32(stock):
    old = stock[0x55400:0x55404]               # MCU 0x66400, dead CJK glyphs
    ok = {'addr': '0x66400', 'find_crc32': f'{zlib.crc32(old):08X}', 'replace': '52 45 4c 00'}
    assert build(stock, [{'patches': [ok]}])[0x55400:0x55404] == b'REL\x00'
    with pytest.raises(BuildError, match='crc32'):
        build(stock, [{'patches': [dict(ok, find_crc32='00000000')]}])


def test_label_out_of_branch_range_is_rejected(stock):
    # keystone silently wraps cbz/cbnz beyond 126 bytes to a wrong target
    asm = 'cbnz r0, done; ' + 'nop; ' * 70 + 'done: bx lr'
    with pytest.raises(BuildError, match='label'):
        resolve({'patches': [{'addr': hex(CAVE), 'cave': True, 'asm': asm}]})


def test_labels_within_range_are_accepted(stock):
    [p] = resolve({'patches': [{'addr': hex(CAVE), 'cave': True, 'asm': 'cbnz r0, done; nop; done: bx lr'}]})
    assert disasm(p.new, CAVE)[0] == ('cbnz', f'r0, #{CAVE + 4:#x}')


def test_cave_text_is_ascii_with_terminator(stock):
    image = build(stock, [{'patches': [{'addr': hex(CAVE), 'cave': True, 'text': 'Step: 1 kHz'}]}])
    off = CAVE - 0x11000
    assert image[off:off + 12] == b'Step: 1 kHz\x00'


def test_build_rejects_new_flash_write_references(stock):
    with pytest.raises(BuildError, match='0x31DF0'):
        build(stock, [{'patches': [{'addr': hex(CAVE), 'cave': True, 'asm': 'bl #0x31df0'}]}])


def test_cave_spans_cjk_code_area():
    import build as b
    assert b.CAVE.start == 0x66600 and b.CAVE.stop == 0x6C249


def test_assembles_hardware_divide():
    # Cortex-M33 has udiv/sdiv; keystone needs its ARMv8 Thumb mode for them
    [p] = resolve({'patches': [{'addr': hex(CAVE), 'cave': True, 'asm': 'udiv r0, r0, r1; bx lr'}]})
    assert disasm(p.new, CAVE) == [('udiv', 'r0, r0, r1'), ('bx', 'lr')]
