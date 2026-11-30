"""Module boot-dmm: power on into the multimeter (wish 3)."""
import json

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

STRUCT = 0x20000198
PAGE = STRUCT + 0xE33
CONFIG_MAGIC = 0x11000          # first word of the config flash block
REDRAW_PAGE = 0x1A7F8           # posts the widget ids of the current page
POST_WIDGET = 0x13C84


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'boot-dmm.json', encoding='utf-8'))
    return build(stock, [module])


def boot_page(img, magic):
    emu = Emu(img)
    emu.write_u32(CONFIG_MAGIC, magic)
    emu.call(0x36678, regs={'r4': STRUCT}, stop_at={0x3669E})   # init: page select up to the store
    return emu.read_u8(PAGE), emu


def test_stock_boots_into_the_scope(stock):
    assert boot_page(stock, 0x55)[0] == 2


def test_boots_into_the_multimeter(image):
    assert boot_page(image, 0x55)[0] == 1


def test_magic_0xaa_page_unchanged(image):
    assert boot_page(image, 0xAA)[0] == 4


def test_page_select_writes_no_saved_field(image, stock):
    page, emu = boot_page(image, 0x55)
    assert saved_writes(emu, saved_fields(stock), allowed={PAGE}) == []


def test_multimeter_page_draws_back_button_second(image):
    # giray fix: the first widget drawn after the boot screen clear is lost,
    # so the function label (0xE) goes first and Back (0xD) second
    emu = Emu(image)
    emu.write_u8(PAGE, 1)
    emu.stub(POST_WIDGET)
    emu.call(REDRAW_PAGE)
    assert [r0 for addr, r0 in emu.calls if addr == POST_WIDGET][:3] == [0x0, 0xE, 0xD]
