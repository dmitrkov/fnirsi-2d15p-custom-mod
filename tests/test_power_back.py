"""Module power-back (wish 1): a short press of the power key acts as Back.

Multimeter and generator -> scope; scope with a panel open (+0xE34 != 0) ->
close it, the way the stock panel keys do; scope without a panel -> multimeter
(the stock entry 0x49924, as module dds-key); everything else -> nothing.
Ignored for the first 2000 ms after the scheduler starts: the key scan may
report the press that switched the device on as a short press.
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
PAGE, PANEL = STRUCT + 0xE33, STRUCT + 0xE34
TICKS = 0x20003808                     # FreeRTOS xTickCount, 1 kHz
ENTER_SCOPE, ENTER_DMM, REDRAW = 0x472D0, 0x49924, 0x4BEB8
RAW_POWER = 0
SHORT_IDS, LONG_IDS, HANDLERS = 0x5535C, 0x5537A, 0x55398


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'power-back.json', encoding='utf-8'))
    return build(stock, [module])


def press(img, page, panel=0, ticks=60_000):
    event_id = img[SHORT_IDS + RAW_POWER - 0x11000]
    func = struct.unpack_from('<I', img, HANDLERS - 0x11000 + 4 * (event_id - 1))[0] & ~1
    emu = Emu(img)
    emu.write_u8(PAGE, page)
    emu.write_u8(PANEL, panel)
    emu.write_u32(TICKS, ticks)
    emu.stub(ENTER_SCOPE)
    emu.stub(ENTER_DMM)
    result = emu.call(func, stop_at={REDRAW})
    return [a for a, _ in emu.calls], result.stopped_at, emu


def test_power_key_events_unchanged(image):
    assert image[SHORT_IDS + RAW_POWER - 0x11000] == 14
    assert image[LONG_IDS + RAW_POWER - 0x11000] == 32      # long press still saves and powers off


def test_stock_short_power_does_nothing(stock):
    assert press(stock, 1)[:2] == ([], None)


@pytest.mark.parametrize('page', [1, 3])
def test_multimeter_and_generator_go_back_to_scope(image, page):
    assert press(image, page)[:2] == ([ENTER_SCOPE], None)


def test_scope_with_panel_open_closes_it(image):
    called, stopped, emu = press(image, 2, panel=5)
    assert (called, stopped) == ([], REDRAW)
    assert emu.read_u8(PANEL) == 0


def test_scope_without_panel_goes_to_multimeter(image):
    assert press(image, 2, panel=0)[:2] == ([ENTER_DMM], None)


def test_scope_ignored_right_after_boot(image):
    assert press(image, 2, panel=0, ticks=1999)[:2] == ([], None)


@pytest.mark.parametrize('page', [4, 5, 6, 7])
def test_other_pages_do_nothing(image, page):
    called, stopped, emu = press(image, page, panel=5)
    assert (called, stopped) == ([], None)
    assert emu.read_u8(PANEL) == 5


@pytest.mark.parametrize('ticks', [0, 500, 1999])
def test_ignored_right_after_boot(image, ticks):
    assert press(image, 1, ticks=ticks)[:2] == ([], None)


def test_acts_from_2000_ms(image):
    assert press(image, 1, ticks=2000)[:2] == ([ENTER_SCOPE], None)


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    for page in range(1, 8):
        assert saved_writes(press(image, page, panel=5)[2], saved) == []
