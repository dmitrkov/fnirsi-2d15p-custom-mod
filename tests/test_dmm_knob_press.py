"""Module knobs: pressing the large (Trigger) knob on the multimeter page does
what the Intensity press does in stock (event 19 -> 0x2CAA0: the secondary
mode, AC/DC). On other pages it keeps the stock handler (scope: trigger
level <-> delay, confirmed on the device 2026-12-02).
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
PAGE, FUNC = S + 0xE33, S + 0x460
HANDLERS = 0x55398
LARGE_PRESS, INTENSITY_PRESS = 20, 19
STOCK_LARGE_PRESS = 0x2CCA8
STUBS = (0x50DC4, 0x13C84, 0x14184, 0x4BEB8, 0x1240C)
RAM = (0x20000000, 0x4000)


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'knobs.json', encoding='utf-8'))
    return build(stock, [module])


def handler(img, event_id):
    return struct.unpack_from('<I', img, HANDLERS - 0x11000 + 4 * (event_id - 1))[0] & ~1


def press(img, event_id, page=1, func=1, stop=()):
    emu = Emu(img)
    emu.write_u8(PAGE, page)
    emu.write_u8(FUNC, func)
    emu.write_u32(0x2000324C, 1)
    for s in STUBS:
        emu.stub(s, 1)
    result = emu.call(handler(img, event_id), stop_at=set(stop))
    return emu, result


def test_short_ids_unchanged(image, stock):
    short = 0x5535C - 0x11000
    assert image[short:short + 22] == stock[short:short + 22]


@pytest.mark.parametrize('func', range(8))
def test_large_press_equals_intensity_press_on_the_multimeter(image, func):
    mine, _ = press(image, LARGE_PRESS, func=func)
    theirs, _ = press(image, INTENSITY_PRESS, func=func)
    assert bytes(mine.uc.mem_read(*RAM)) == bytes(theirs.uc.mem_read(*RAM))
    assert mine.calls == theirs.calls


def test_large_press_does_something_on_the_voltage_function(image):
    # guard against two do-nothing handlers comparing equal
    emu, _ = press(image, INTENSITY_PRESS, func=1)
    assert emu.calls or emu.writes - set(range(0x20030000, 0x20040000))


@pytest.mark.parametrize('page', [2, 3, 5])
def test_other_pages_use_the_stock_handler(image, page):
    _, result = press(image, LARGE_PRESS, page=page, stop={STOCK_LARGE_PRESS})
    assert result.stopped_at == STOCK_LARGE_PRESS


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    for func in range(8):
        emu, _ = press(image, LARGE_PRESS, func=func)
        assert saved_writes(emu, saved) == []
