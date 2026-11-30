"""Module rel (wish 6): multimeter relative mode, ported from giray mod 1.4.1.

Long press of Run on the multimeter page stores the reading as zero; the big
reading then shows the difference. Long press again clears it; a change of
function or unit clears it too. Short Run is still HOLD.
"""
import json
import struct

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

STRUCT = 0x20000198
PAGE = STRUCT + 0xE33
FUNC, READING, UNIT = STRUCT + 0x460, STRUCT + 0x464, STRUCT + 0x46C
REL_FLAG = 0x200005FB
POST_WIDGET = 0x13C84
VALUE_HOOK = 0x66404               # replaces 'ldr.w r0,[r7,#0x464]' at 0x26A2E
RAW_RUN, SHORT_IDS, LONG_IDS, HANDLERS = 16, 0x5535C, 0x5537A, 0x55398


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'rel.json', encoding='utf-8'))
    return build(stock, [module])


def f32(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def as_float(bits):
    return struct.unpack('<f', struct.pack('<I', bits & 0xFFFFFFFF))[0]


class Meter:
    def __init__(self, img, page=1, func=3, unit=2, reading=0.0):
        self.img, self.emu = img, Emu(img)
        self.emu.write_u8(PAGE, page)
        self.set(func, unit, reading)
        self.emu.stub(POST_WIDGET)

    def set(self, func, unit, reading):
        self.emu.write_u8(FUNC, func)
        self.emu.write_u8(UNIT, unit)
        self.emu.write_u32(READING, f32(reading))

    def long_run(self):
        event_id = self.img[LONG_IDS + RAW_RUN - 0x11000]
        assert event_id, 'long Run has no event'
        func = struct.unpack_from('<I', self.img, HANDLERS - 0x11000 + 4 * (event_id - 1))[0] & ~1
        self.emu.call(func)

    def shown(self):
        return as_float(self.emu.call(VALUE_HOOK, regs={'r7': STRUCT}).r0)


def test_short_run_is_still_hold(image, stock):
    assert image[SHORT_IDS + RAW_RUN - 0x11000] == stock[SHORT_IDS + RAW_RUN - 0x11000] == 5


def test_reading_is_absolute_without_rel(image):
    assert Meter(image, reading=1.25).shown() == 1.25


def test_long_run_zeros_the_reading(image):
    m = Meter(image, reading=0.25)
    m.long_run()
    m.set(3, 2, 1.0)
    assert m.shown() == pytest.approx(0.75)


def test_second_long_run_clears_rel(image):
    m = Meter(image, reading=0.25)
    m.long_run()
    m.long_run()
    m.set(3, 2, 1.0)
    assert m.shown() == 1.0


def test_unit_change_clears_rel(image):
    # giray issue #1: zeroed at 0.2 ohm, then 340 kohm read 0.1296 Mohm
    m = Meter(image, reading=0.2)
    m.long_run()
    m.set(3, 5, 0.34)
    assert m.shown() == pytest.approx(0.34)
    assert m.emu.read_u8(REL_FLAG) == 0


def test_function_change_clears_rel(image):
    m = Meter(image, reading=0.2)
    m.long_run()
    m.set(4, 2, 1.0)
    assert m.shown() == 1.0


def test_long_run_outside_multimeter_does_nothing(image):
    m = Meter(image, page=2, reading=0.25)
    m.long_run()
    assert m.emu.read_u8(REL_FLAG) == 0


def test_no_saved_field_is_written(image, stock):
    m = Meter(image, reading=0.25)
    m.long_run()
    m.shown()
    m.set(4, 2, 1.0)
    m.shown()
    assert saved_writes(m.emu, saved_fields(stock), allowed=set()) == []
