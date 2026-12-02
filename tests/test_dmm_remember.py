"""Module dmm-remember: the multimeter function survives power-off.

Owner's exception (2026-12-02): the function index 0..7 is kept in bits 4-6
of the stock probe byte S+0x106, which the stock save routine 0x31DF0 writes
to the config block at power-off and the settings init loads at boot. No new
flash write. The stock probe bits 0-3 are never changed by the module.
- select: the stock function store 'strb r0,[r4,#0x460]' at 0x4741A (touch
  and the large knob both go through 0x47412) also stores the bits;
- boot: 'strb r4,[fp,#0x460]' at 0x37A2E (settings init, once) takes the
  function from the bits and sends the DMM chip command 0x500 + 0x5565F[f] to
  the DMM queue [0x20003254], as 0x47412 does.
Needs probe-ext (its CH2 plate veneers mask the bits the stock code does not).
"""
import json
import struct

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import ALLOC, BUFFER, LOG, SAVE, saved_fields
from test_battery_pct import bl_target

S = 0x20000198
FUNC, PROBE = S + 0x460, S + 0x106
SELECT_SITE, BOOT_SITE = 0x4741A, 0x37A2E
DMM_QUEUE, QUEUE_SEND, CHIP_CMDS = 0x20003254, 0x50DC4, 0x5565F


def load(name):
    return json.load(open(ROOT / 'firmware' / 'modules' / f'{name}.json', encoding='utf-8'))


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [load('ram-init'), load('probe-ext'), load('dmm-remember')])


def test_hooks(image, stock):
    for site in (SELECT_SITE, BOOT_SITE):
        assert 0x66C40 <= bl_target(image, site) < 0x6C249
    assert stock[SELECT_SITE - 0x11000:SELECT_SITE - 0x11000 + 4] == bytes.fromhex('84 f8 60 04')
    assert stock[BOOT_SITE - 0x11000:BOOT_SITE - 0x11000 + 4] == bytes.fromhex('8b f8 60 44')


@pytest.mark.parametrize('func', range(8))
def test_select_keeps_the_function_in_bits_4_to_6(image, func):
    e = Emu(image)
    e.write_u8(PROBE, 0x86)                                     # bit 7 and the probe bits must stay
    r = e.call(bl_target(image, SELECT_SITE), r0=func, regs={'r4': S, 'r1': 0x324C, 'r2': 0x565F, 'r3': 0x77})
    assert e.read_u8(FUNC) == func
    assert e.read_u8(PROBE) == 0x86 & 0x8F | func << 4
    assert (r.r0, e.reg('r1'), e.reg('r2'), e.reg('r3')) == (func, 0x324C, 0x565F, 0x77)   # live in 0x47412


def boot(img, byte, default=0, queue=0x2222):
    e = Emu(img)
    e.write_u8(PROBE, byte)
    e.write_u32(DMM_QUEUE, queue)
    e.stub(QUEUE_SEND, 1)
    sent = []
    from unicorn import UC_HOOK_CODE
    e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: sent.append(
        (e.reg('r0'), struct.unpack('<H', bytes(e.uc.mem_read(e.reg('r1'), 2)))[0])), begin=QUEUE_SEND, end=QUEUE_SEND)
    e.call(bl_target(img, BOOT_SITE), regs={'r4': default, 'fp': S})
    return e, sent


@pytest.mark.parametrize('func', range(1, 8))
def test_boot_restores_the_function_and_tells_the_chip(image, func):
    e, sent = boot(image, func << 4 | 0b0110)
    assert e.read_u8(FUNC) == func
    assert sent == [(0x2222, 0x500 + image[CHIP_CMDS - 0x11000 + func])]
    assert e.read_u8(PROBE) == func << 4 | 0b0110


def test_boot_default_without_a_saved_function(image):
    e, sent = boot(image, 0b0110, default=0)
    assert e.read_u8(FUNC) == 0 and sent == []


def test_boot_without_the_queue_does_not_send(image):
    e, sent = boot(image, 3 << 4, queue=0)
    assert e.read_u8(FUNC) == 3 and sent == []


def test_save_routine_writes_the_bits_to_the_config_block(image):
    def packed(byte):
        e = Emu(image)
        e.write_u8(PROBE, byte)
        e.stub(LOG)
        e.stub(ALLOC, BUFFER)
        e.call(SAVE, r0=0x55)
        return bytes(e.uc.mem_read(BUFFER, 0x400))
    a, b = packed(0x06), packed(0x56)
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    assert len(diff) == 1 and a[diff[0]] == 0x06 and b[diff[0]] == 0x56


def test_only_the_probe_byte_is_written(image, stock):
    saved = saved_fields(stock)
    e = Emu(image)
    e.write_u8(PROBE, 0x02)
    e.call(bl_target(image, SELECT_SITE), r0=5, regs={'r4': S})
    assert saved_writes(e, saved, allowed=frozenset({PROBE})) == []
    e, _ = boot(image, 5 << 4)
    assert saved_writes(e, saved) == []


def test_requires_probe_ext():
    names = {p.stem for p in (ROOT / 'firmware' / 'modules').glob('*.json')}
    assert 'dmm-remember' not in names or 'probe-ext' in names
