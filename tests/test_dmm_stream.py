"""Module dmm-stream: multimeter readings over the USB serial port (giray
mod 1.4.1 firmware/dmm-stream.json, GPL-3.0, bytes unchanged).

The display/USB task calls the 10-tick delay 0x4F9F4 at 0x441CC; the module
points that call at a cave (0x66100) that runs the delay and then, on the
multimeter page with the host port open (DTR, bit 0 of [0x20002D54+0x20C]),
appends one line to the CDC TX ring (0x20002D54: data[0x100], count u16 at
+0x100, head u16 at +0x104) and sets the TX-pending word 0x20002FE8:

    DMM,<fn>,<value|token>,<unit>,<hold>\\r\\n
"""
import json
import struct

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

S = 0x20000198
PAGE, FN, VALUE, DECIMALS, TOKEN, UNIT, HOLD = (S + 0xE33, S + 0x461, S + 0x464, S + 0x468, S + 0x469,
                                               S + 0x46C, S + 0x470)
RING, COUNT, HEAD, DTR, TX_PENDING = 0x20002D54, 0x20002D54 + 0x100, 0x20002D54 + 0x104, 0x20002D54 + 0x20C, 0x20002FE8
HOOK_SITE, CAVE, DELAY = 0x441CC, 0x66100, 0x4F9F4
# Keil C library: [__user_libspace 0x20001200 + 0xC] -> lc_numeric block of the "C" locale (decimal
# point '.'), set by __rt_lib_init at boot, which the emulator does not run
LOCALE_PTR, C_LOCALE_NUMERIC = 0x2000120C, 0x7C5F8


def load(name):
    return json.load(open(ROOT / 'firmware' / 'modules' / f'{name}.json', encoding='utf-8'))


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [load('dmm-stream')])


def f32(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def run(img, page=1, dtr=1, fn=1, value=1.5, decimals=3, token=0, unit=1, hold=0):
    emu = Emu(img)
    emu.write_u32(LOCALE_PTR, C_LOCALE_NUMERIC)
    emu.write_u8(PAGE, page)
    emu.write_u8(FN, fn)
    emu.write_u32(VALUE, f32(value))
    emu.write_u8(DECIMALS, decimals)
    emu.write_u8(TOKEN, token)
    emu.write_u8(UNIT, unit)
    emu.write_u8(HOLD, hold)
    emu.uc.mem_write(DTR, struct.pack('<H', dtr))
    emu.uc.mem_write(COUNT, struct.pack('<H', 0))
    emu.uc.mem_write(HEAD, struct.pack('<H', 0))
    emu.stub(DELAY)
    emu.call(CAVE)
    return emu


def sent(emu):
    n = struct.unpack('<H', bytes(emu.uc.mem_read(COUNT, 2)))[0]
    return bytes(emu.uc.mem_read(RING, n))


def test_hook_calls_the_cave(image, stock):
    from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    off = HOOK_SITE - 0x11000
    [stock_ins] = md.disasm(stock[off:off + 4], HOOK_SITE)
    [ins] = md.disasm(image[off:off + 4], HOOK_SITE)
    assert (stock_ins.mnemonic, stock_ins.op_str) == ('bl', f'#0x{DELAY:x}')
    assert (ins.mnemonic, ins.op_str) == ('bl', f'#0x{CAVE:x}')


def test_emits_one_line_on_dmm_page_with_port_open(image):
    emu = run(image, fn=1, value=1.5, decimals=3, unit=1, hold=0)
    assert sent(emu) == b'DMM,DCV,1.500,V,0\r\n'
    assert emu.read_u32(TX_PENDING) == 1


def test_hold_flag_is_sent(image):
    assert sent(run(image, fn=3, value=12.0, decimals=1, unit=3, hold=1)) == b'DMM,RES,12.0,kOhm,1\r\n'


def test_silent_off_dmm_page(image):
    assert sent(run(image, page=2)) == b''


def test_silent_with_port_closed(image):
    assert sent(run(image, dtr=0)) == b''


def test_overload_is_sent_as_the_device_token(image):
    # token 2 of the stock table 0x5A3C4 is '.OL'; module dmm-diode makes it 'OL'
    assert sent(run(image, fn=3, token=2, unit=4)) == b'DMM,RES,.OL,MOhm,0\r\n'


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    for kwargs in ({}, {'token': 2}, {'page': 2}, {'dtr': 0}):
        assert saved_writes(run(image, **kwargs), saved) == []


def test_composes_with_cfg_dump_and_rel(stock):
    build(stock, [load('dmm-stream'), load('cfg-dump'), load('rel')])
