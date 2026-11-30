"""Module dds-key (wish 2): short DDS = multimeter, long DDS = generator,
again on the target page = back to the scope. Other pages as stock.

Handlers are called through the key tables of the built image, so the tests
cover the wiring (raw key -> event id -> handler) and the behaviour.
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
DMM, SCOPE, GENERATOR, KEY_TEST, PICTURES = 1, 2, 3, 5, 6
ENTER_DMM, ENTER_SCOPE, ENTER_GENERATOR = 0x49924, 0x472D0, 0x49880
POST_WIDGET = 0x13C84
RAW_DDS = 7
SHORT_IDS, LONG_IDS, HANDLERS = 0x5535C, 0x5537A, 0x55398
ALL_TARGETS = {ENTER_DMM, ENTER_SCOPE, ENTER_GENERATOR, POST_WIDGET}


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'dds-key.json', encoding='utf-8'))
    return build(stock, [module])


def u8(img, addr):
    return img[addr - 0x11000]


def handler(img, event_id):
    return struct.unpack_from('<I', img, HANDLERS - 0x11000 + 4 * (event_id - 1))[0] & ~1


def press(img, page, table):
    event_id = u8(img, table + RAW_DDS)
    assert event_id, 'no event for this press'
    emu = Emu(img)
    emu.write_u8(PAGE, page)
    emu.stub(ENTER_SCOPE)     # logged in emu.calls, whether reached by bl or by a tail b.w
    result = emu.call(handler(img, event_id), stop_at=ALL_TARGETS - {ENTER_SCOPE})
    return result, emu


def outcome(img, page, table):
    result, emu = press(img, page, table)
    called = [a for a, _ in emu.calls]
    return called, result.stopped_at, emu


# --- short press -----------------------------------------------------------

def test_short_on_scope_opens_multimeter(image):
    assert outcome(image, SCOPE, SHORT_IDS)[:2] == ([], ENTER_DMM)


def test_short_on_multimeter_goes_back_to_scope(image):
    assert outcome(image, DMM, SHORT_IDS)[:2] == ([ENTER_SCOPE], None)


def test_short_on_generator_opens_multimeter_via_scope(image):
    assert outcome(image, GENERATOR, SHORT_IDS)[:2] == ([ENTER_SCOPE], ENTER_DMM)


def test_short_on_key_test_page_toggles_popup_as_stock(image):
    called, stopped, emu = outcome(image, KEY_TEST, SHORT_IDS)
    assert stopped == POST_WIDGET
    assert STRUCT + 0xE3C in emu.writes


def test_short_on_other_pages_does_nothing(image):
    called, stopped, emu = outcome(image, PICTURES, SHORT_IDS)
    assert (called, stopped) == ([], None)


# --- long press ------------------------------------------------------------

def test_long_press_is_mapped_to_a_free_event(image, stock):
    assert u8(stock, LONG_IDS + RAW_DDS) == 0
    assert u8(image, LONG_IDS + RAW_DDS) == 17
    assert u8(image, SHORT_IDS + RAW_DDS) == 15          # short press unchanged


def test_long_on_scope_opens_generator(image):
    assert outcome(image, SCOPE, LONG_IDS)[:2] == ([], ENTER_GENERATOR)


def test_long_on_multimeter_opens_generator_via_scope(image):
    assert outcome(image, DMM, LONG_IDS)[:2] == ([ENTER_SCOPE], ENTER_GENERATOR)


def test_long_on_generator_goes_back_to_scope(image):
    assert outcome(image, GENERATOR, LONG_IDS)[:2] == ([ENTER_SCOPE], None)


def test_long_on_other_pages_does_nothing(image):
    for page in (KEY_TEST, PICTURES):
        called, stopped, emu = outcome(image, page, LONG_IDS)
        assert (called, stopped) == ([], None)


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    for table in (SHORT_IDS, LONG_IDS):
        for page in (DMM, SCOPE, GENERATOR, KEY_TEST, PICTURES):
            _, emu = press(image, page, table)
            assert saved_writes(emu, saved) == []
