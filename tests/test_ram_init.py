"""Module ram-init: zero the mod's RAM 0x2000FF00..0x2000FF3F once at boot.

That RAM lies above the initial main stack top 0x2000FB30, so the C start-up
code does not clear it and its content after power-on is random. battery-pct
(0x2000FF00..) and probe-ext (0x2000FF18/19) keep their state there. The
settings init 0x36018 (called once from 0x32508) calls the battery routine
0x14B30 at 0x37A2A; the module zeroes the region first.
"""
import json

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields
from test_battery_pct import bl_target

SITE, BATTERY = 0x37A2A, 0x14B30
REGION = range(0x2000FF00, 0x2000FF40)


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [json.load(open(ROOT / 'firmware' / 'modules' / 'ram-init.json', encoding='utf-8'))])


def test_hook(stock, image):
    assert bl_target(stock, SITE) == BATTERY
    assert 0x66C40 <= bl_target(image, SITE) < 0x6C249


def test_zeroes_the_region_then_runs_the_battery_routine(image):
    e = Emu(image)
    e.uc.mem_write(REGION.start, b'\xa5' * len(REGION))
    e.uc.mem_write(REGION.stop, b'\x5a\x5a\x5a\x5a')
    e.stub(BATTERY)
    e.call(bl_target(image, SITE))
    assert bytes(e.uc.mem_read(REGION.start, len(REGION))) == bytes(len(REGION))
    assert e.read_u32(REGION.stop) == 0x5A5A5A5A
    assert BATTERY in [a for a, _ in e.calls]


def test_no_saved_field_is_written(image, stock):
    e = Emu(image)
    e.stub(BATTERY)
    e.call(bl_target(image, SITE))
    assert saved_writes(e, saved_fields(stock)) == []


def test_modules_with_state_in_the_region_have_ram_init():
    names = {p.stem for p in (ROOT / 'firmware' / 'modules').glob('*.json')}
    for user in ('battery-pct', 'probe-ext'):
        assert user not in names or 'ram-init' in names
