"""Module knobs, multimeter part (wish 5): the large (Trigger) knob selects the multimeter
function on the DMM page, in icon order Auto, V, Ohm, continuity, diode,
capacitance, mA, A (+0x460 = 0..7), and stops at both ends. The new function
is set through the stock touch path 0x47412 (store +0x460, send the DMM chip
command). Other pages keep the stock knob handlers.

Event 26 is taken as clockwise (the key-test page counts it up), 25 as
counter-clockwise. To be confirmed on the device.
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
PAGE, SUBSTATE, FUNC = STRUCT + 0xE33, STRUCT + 0xE24, STRUCT + 0x460
EVENT_QUEUE, QUEUE_SEND, DMM_REDRAW = 0x2000324C, 0x50DC4, 0x14184
CCW, CW = 25, 26
STOCK = {CCW: 0x2D400, CW: 0x2D5E8}
HANDLERS = 0x55398


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'knobs.json', encoding='utf-8'))
    return build(stock, [module])


def turn(img, event_id, func=3, page=1, substate=0, stop_in_stock=True):
    handler = struct.unpack_from('<I', img, HANDLERS - 0x11000 + 4 * (event_id - 1))[0] & ~1
    emu = Emu(img)
    emu.write_u8(PAGE, page)
    emu.write_u8(SUBSTATE, substate)
    emu.write_u8(FUNC, func)
    emu.write_u32(EVENT_QUEUE, 1)          # queues exist
    emu.stub(QUEUE_SEND, 1)                # xQueueSend succeeds
    emu.stub(DMM_REDRAW)
    result = emu.call(handler, stop_at=set(STOCK.values()) if stop_in_stock else set())
    sent = [a for a, _ in emu.calls if a == QUEUE_SEND]
    return emu.read_u8(FUNC), bool(sent), result.stopped_at, emu


def test_stock_knob_does_nothing_on_the_multimeter_page(stock):
    func, sent, stopped, emu = turn(stock, CW, stop_in_stock=False)
    assert (func, sent, stopped) == (3, False, None)


def test_clockwise_selects_the_next_function(image):
    assert turn(image, CW, func=3)[:3] == (4, True, None)


def test_counter_clockwise_selects_the_previous_function(image):
    assert turn(image, CCW, func=3)[:3] == (2, True, None)


def test_stops_at_the_last_function(image):
    assert turn(image, CW, func=7)[:3] == (7, False, None)


def test_stops_at_the_first_function(image):
    assert turn(image, CCW, func=0)[:3] == (0, False, None)


def test_ignored_in_a_dmm_sub_state(image):
    # stock touch selection is ignored when +0xE24 > 1
    assert turn(image, CW, func=3, substate=2)[:3] == (3, False, None)


@pytest.mark.parametrize('event_id', [CCW, CW])
def test_other_pages_use_the_stock_handler(image, event_id):
    # page 3 (generator) is covered by tests/test_gen_knobs.py
    for page in (2, 5):
        assert turn(image, event_id, page=page)[2] == STOCK[event_id]


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    for event_id in (CCW, CW):
        for func in (0, 3, 7):
            assert saved_writes(turn(image, event_id, func=func)[3], saved) == []
