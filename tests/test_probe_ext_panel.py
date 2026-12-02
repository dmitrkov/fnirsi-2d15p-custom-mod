"""Module probe-ext, Vertical panel: 'Probe: 1X 10X 100X 20X' and a new row
'Clamp: 100mV/A 10mV/A 1mV/A' (owner's choice A; 20X goes after 100X so the
stock buttons and touch zones keep their places). Touch zones ids 0x91..0x94
go to our handlers through a dispatcher patch (table 0x55418 has ids
0..0x90). A stock 1X/10X/100X press clears our mode. Selecting a mode never
writes S+0x106; it sets S+0x441 = 0xFF so the measurements are recomputed.

The panel draw 0x23018 and the touch map builder 0x4D3F0 run in the
emulator with the decompressed RW data (fonts in RAM).
"""
import json
import struct

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

sys_path = str(ROOT / 'tools')
import sys  # noqa: E402
sys.path.insert(0, sys_path)
import fw_font  # noqa: E402

S = 0x20000198
MODE = 0x2000FF18
PROBE, ENABLED, PANEL, TAB, LANG, SNAPSHOT, COLOURSET = S + 0x106, S + 0xA, S + 0xE34, S + 0xE35, S + 0xE28, S + 0x441, S + 0xE2B
B = 0x2000326E
DRAW, TOUCH_MAP, DISPATCH, AFTER_DISPATCH = 0x23018, 0x4D3F0, 0x44148, 0x44156
FILL, TEXT, STRIKE, POST = 0x2FB14, 0x1984C, 0x2EBC8, 0x13C84
CH_COLOURS = 0x7AB30
OURS = {0x91: ('20X', 1), 0x92: ('100mV/A', 2), 0x93: ('10mV/A', 3), 0x94: ('1mV/A', 4)}
STOCK_IDS = {0x19: 0, 0x1A: 1, 0x1B: 2}


def load(name):
    return json.load(open(ROOT / 'firmware' / 'modules' / f'{name}.json', encoding='utf-8'))


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [load('ram-init'), load('probe-ext')])


def emu(img, modes=(0, 0), probe=0, tab=0, enabled=3):
    e = Emu(img)
    e.uc.mem_write(0x20000000, bytes(fw_font.rw_image(img)))
    e.write_u8(PANEL, 2)
    e.write_u8(LANG, 2)
    e.write_u8(TAB, tab)
    e.write_u8(ENABLED, enabled)
    e.write_u8(PROBE, probe)
    e.write_u8(MODE, modes[0])
    e.write_u8(MODE + 1, modes[1])
    return e


def zones(e):
    e.call(TOUCH_MAP, max_insns=3_000_000)
    n = e.read_u8(B + 9)
    out = []
    for k in range(n):
        x0, y0, x1, y1 = struct.unpack('<4H', bytes(e.uc.mem_read(B + 0xA + 10 * k, 8)))
        out.append((e.read_u8(B + 0xA + 10 * k + 8), (x0, y0, x1, y1)))
    return out


def draws(e):
    """Arguments are read when each drawing call starts (stack arguments are overwritten later)."""
    from unicorn import UC_HOOK_CODE
    texts, rects, strikes = {}, [], []

    def on_call(uc, addr, size, _):
        r0, r1, r2, r3, sp = (e.reg(n) for n in ('r0', 'r1', 'r2', 'r3', 'sp'))
        if addr == TEXT:
            texts[e.read_str(e.read_u32(sp))] = (r0, r1, r2, r3)
        elif addr == FILL:
            rects.append(((r0, r1, r2, r3), e.read_u32(sp + 4) & 0xFFFF))
        elif addr == STRIKE:
            strikes.append((r0, r1, r2, r3))
    for f in (FILL, TEXT, STRIKE):
        e.uc.hook_add(UC_HOOK_CODE, on_call, begin=f, end=f)
        e.stub(f)
    e.call(DRAW, max_insns=3_000_000)
    return texts, rects, strikes


def press(img, zone_id, **kw):
    e = emu(img, **kw)
    e.stub(POST)
    e.call(DISPATCH, r0=zone_id, stop_at={AFTER_DISPATCH}, max_insns=3_000_000)
    return e


# ---------- touch map ----------

def test_touch_zones(image, stock):
    stock_z, ours = zones(emu(stock)), zones(emu(image))
    assert len(ours) == len(stock_z) + 4
    assert ours[:22] == stock_z[:22]                                # stock zones unchanged
    assert ours[-1] == (0xFF, (2, 30, 401, 0xED))                   # catch-all, taller
    new = dict(ours[22:26])
    assert set(new) == set(OURS)
    x100 = dict(stock_z)[0x1B]
    assert new[0x91][0] == x100[2] + 7 and new[0x91][1:4:2] == (x100[1], x100[3])    # 20X after 100X, same row
    assert new[0x91][2] < 292                                       # left of the right column
    x1 = dict(stock_z)[0x19]
    clamp = [new[i] for i in (0x92, 0x93, 0x94)]
    assert clamp[0][0] == x1[0] and all(z[1] == 0xCC and z[3] == 0xCC + 0x17 for z in clamp)
    assert all(a[2] < b[0] for a, b in zip(clamp, clamp[1:]))


# ---------- drawing ----------

def test_panel_draws_both_rows(image):
    e = emu(image)
    z = dict(zones(emu(image)))
    texts, rects, _ = draws(e)
    assert rects[0][0] == (2, 0x1E, 0x190, 0xD0)                    # frame one row taller
    for zid, (label, _) in OURS.items():
        x, y, w, h = texts[label]
        assert (x, y, x + w - 1, y + h - 1) == z[zid], label
    assert texts['Clamp:'][1] == 0xCA
    for label in ('1X', '10X', '100X'):
        assert label in texts


def border(rects, x, y):
    return [c for (rx, ry, _, _), c in rects if (rx, ry) == (x, y)][0]


def test_highlight_follows_our_mode(image):
    e = emu(image, modes=(1, 0), probe=0b01)                       # CH1: stock X10, our x20
    texts, rects, _ = draws(e)
    colour = struct.unpack_from('<H', image, CH_COLOURS - 0x11000)[0]
    assert border(rects, *texts['20X'][:2]) == colour
    for label in ('1X', '10X', '100X', '100mV/A'):
        assert border(rects, *texts[label][:2]) == 0xFFFF


def test_stock_highlight_without_our_mode(image):
    e = emu(image, probe=0b01)
    texts, rects, _ = draws(e)
    colour = struct.unpack_from('<H', image, CH_COLOURS - 0x11000)[0]
    assert border(rects, *texts['10X'][:2]) == colour
    assert border(rects, *texts['20X'][:2]) == 0xFFFF


def test_disabled_channel_strikes_our_buttons(image):
    e = emu(image, enabled=0)
    texts, _, strikes = draws(e)
    for label in ('20X', '100mV/A', '10mV/A', '1mV/A'):
        x, y, w, h = texts[label]
        assert (x, y, x + w - 1, y + h - 1) in strikes


# ---------- touch handlers ----------

@pytest.mark.parametrize('zone_id', list(OURS))
@pytest.mark.parametrize('tab', [0, 1])
def test_our_buttons_set_the_mode(image, zone_id, tab):
    e = press(image, zone_id, tab=tab, probe=0b0110)
    mode = OURS[zone_id][1]
    assert (e.read_u8(MODE), e.read_u8(MODE + 1)) == ((mode, 0) if tab == 0 else (0, mode))
    assert e.read_u8(PROBE) == 0b0110                               # stock field untouched
    assert e.read_u8(SNAPSHOT) == 0xFF                              # measurements recomputed
    assert (POST, 7 + tab) in e.calls                               # channel plate redrawn


def test_disabled_channel_ignores_our_buttons(image):
    e = press(image, 0x92, enabled=0)
    assert e.read_u8(MODE) == 0


@pytest.mark.parametrize('zone_id,probe', list(STOCK_IDS.items()))
def test_stock_probe_button_clears_our_mode(image, zone_id, probe):
    e = press(image, zone_id, modes=(3, 2), tab=0)
    assert (e.read_u8(MODE), e.read_u8(MODE + 1)) == (0, 2)
    assert e.read_u8(PROBE) & 3 == probe
    assert (POST, 7) in e.calls


@pytest.mark.parametrize('zone_id,probe', list(STOCK_IDS.items()))
def test_stock_probe_buttons_unchanged_without_our_mode(image, stock, zone_id, probe):
    ours, theirs = press(image, zone_id, probe=0b0101), press(stock, zone_id, probe=0b0101)
    assert ours.read_u8(PROBE) == theirs.read_u8(PROBE)


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    for zid in OURS:
        assert saved_writes(press(image, zid), saved) == []
    assert saved_writes(emu(image), saved) == []
