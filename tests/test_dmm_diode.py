"""Module dmm-diode: beep in diode mode below 0.05 V, and 'OL' instead of '.OL'.

Stock continuity beep (IRQ38 0x1A506..0x1A528): buzzer block 0x40046890,
duty 0xC8 -> +0x10, clear bit 1 of +0xC, +4 = 2, clear bit 1 of +0, +8 = 0
(running); the display/key task stops it 21 loop ticks after the last restart
(counter byte 0x2000341C). Volume is not used, so it sounds at volume 0 too.

The diode beep runs after each DMM packet: the parser's call 'bl 0x142C8' at
0x43E88 goes through the cave. Reading S+0x464 (float), unit S+0x46C (0 mV,
1 V), token S+0x469 (0 = number; 2 = overload, reading forced to 20.0),
HOLD S+0x470 (the parser returns before this point while HOLD is on).
"""
import json
import struct

import pytest
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

S = 0x20000198
PAGE, FUNC, VALUE, TOKEN, UNIT, HOLD = S + 0xE33, S + 0x460, S + 0x464, S + 0x469, S + 0x46C, S + 0x470
BUZZER, BEEP_TICKS = 0x40046890, 0x2000341C
HOOK_SITE, FINISH = 0x43E88, 0x142C8
OL_STRING, TOKEN_TABLE = 0x7B253, 0x5A3C4
DIODE, CONTINUITY = 4, 3
MV, V = 0, 1


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [json.load(open(ROOT / 'firmware' / 'modules' / 'dmm-diode.json', encoding='utf-8'))])


def cave(img):
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    [ins] = md.disasm(img[HOOK_SITE - 0x11000:HOOK_SITE - 0x11000 + 4], HOOK_SITE)
    assert ins.mnemonic == 'bl'
    return int(ins.op_str[1:], 16)


def packet(img, volts=0.0, unit=V, func=DIODE, token=0, hold=0, page=1):
    emu = Emu(img)
    for addr, v in ((PAGE, page), (FUNC, func), (TOKEN, token), (UNIT, unit), (HOLD, hold)):
        emu.write_u8(addr, v)
    emu.write_u32(VALUE, struct.unpack('<I', struct.pack('<f', volts))[0])
    emu.write_u32(BUZZER + 8, 1)                  # stopped
    emu.write_u8(BEEP_TICKS, 9)
    emu.stub(FINISH)
    emu.call(cave(img), regs={'r8': S})
    return emu


def beeping(emu):
    return emu.read_u32(BUZZER + 8) == 0 and emu.read_u32(BUZZER + 0x10) == 0xC8 and emu.read_u8(BEEP_TICKS) == 0


def test_hook_replaces_the_finish_call(image, stock):
    o = HOOK_SITE - 0x11000
    assert stock[o:o + 4] == bytes.fromhex('d0 f7 1e fa')         # bl 0x142C8
    assert 0x66C40 <= cave(image) < 0x6C249


def test_finish_still_runs(image):
    emu = Emu(image)
    emu.stub(FINISH)
    emu.call(cave(image), regs={'r8': S})
    assert FINISH in [addr for addr, _ in emu.calls]


@pytest.mark.parametrize('volts,unit,beep', [
    (0.0, V, True), (0.049, V, True), (0.05, V, False), (0.6, V, False), (-0.01, V, False),
    (0.0, MV, True), (49.0, MV, True), (50.0, MV, False), (600.0, MV, False)])
def test_diode_beeps_below_50mV(image, volts, unit, beep):
    assert beeping(packet(image, volts=volts, unit=unit)) is beep


def test_diode_silent_on_ol(image):
    assert not beeping(packet(image, volts=20.0, token=2))


def test_diode_silent_on_hold(image):
    assert not beeping(packet(image, volts=0.0, hold=1))


@pytest.mark.parametrize('func', [0, 1, 2, CONTINUITY, 5, 6, 7])
def test_other_functions_untouched(image, func):
    assert not beeping(packet(image, volts=0.0, func=func))


def test_silent_off_the_dmm_page(image):
    assert not beeping(packet(image, volts=0.0, page=2))


def test_continuity_path_unchanged(image, stock):
    a, b = 0x1A4E4 - 0x11000, 0x1A536 - 0x11000
    assert image[a:b] == stock[a:b]


def test_ol_without_dot(image):
    o = struct.unpack_from('<I', image, TOKEN_TABLE - 0x11000 + 4)[0] - 0x11000    # token 2
    assert image[o:image.index(b'\0', o)] == b'OL'


def test_stream_sends_OL(stock):
    import test_dmm_stream as t
    img = build(stock, [t.load('dmm-stream'), t.load('dmm-diode')])
    assert t.sent(t.run(img, fn=3, token=2, unit=4)) == b'DMM,RES,OL,MOhm,0\r\n'


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    for kwargs in ({}, {'volts': 1.0}, {'token': 2}, {'func': 2}):
        assert saved_writes(packet(image, **kwargs), saved) == []
