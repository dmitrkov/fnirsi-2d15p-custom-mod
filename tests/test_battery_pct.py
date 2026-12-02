"""Module battery-pct: battery percentage instead of the icon (idea and curve:
UA mod 1.6, GPL-3.0).

Stock (findings 2026-12-02): 0x14B30 runs once a second; when not charging it
reads ADC0 (12-bit, V = raw * 3.3 / 4095 * 2) and sets a coarse level; while
charging (S+0xE32 bit 7, set by the GPIO IRQ 0x1A3F0) it skips the ADC. The
icon is widget 15 (multimeter, generator; 440,15 28x14, fn 0x26461) and
widget 6 (scope; 457,10 16x9, fn 0x2BB65); their draw function consumes the
charging flag (clears bit 7, re-enables the IRQ at 0x40041814 bit 15).

The module captures the raw ADC value in both branches, and one draw function
for both widgets prints 'NN%' in the 12 px font: white, red below 20 %,
yellow while charging. Smoothing as UA 1.6: the real value for 60 s after
power-on or after charging; then on battery it never rises and falls by 1 %
per 15 s (per 3 s when 5 % or more behind). State: RAM 0x2000FF00.., above
the initial main stack top 0x2000FB30, which stock code never addresses.
"""
import json
import math
import struct

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

S = 0x20000198
CHARGE_FLAGS, TICKS, CLIP = S + 0xE32, 0x20003808, 0x20000FE0
IRQ_ENABLE = 0x40041814
ADC_CTRL, ADC_STATUS, ADC_DATA = 0x40049004, 0x40049010, 0x40049014
STATE = 0x2000FF00                       # +0 raw u16, +2 shown u8, +3 valid u8, +4 window start, +8 last drop
WIDGETS, DMM_ICON, SCOPE_ICON = 0x59D20, 15, 6
FILL, TEXT = 0x2FB14, 0x1984C
FONT_12 = 0x20001044
WHITE, RED, YELLOW = 0xFFFF, 0xF800, 0xFFE0
RAW_SITE, CHARGE_SITE = 0x14B8C, 0x14BCC
CURVE = json.load(open(ROOT / 'firmware' / 'modules' / 'data' / 'battery_curve.json', encoding='utf-8'))['points']


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [json.load(open(ROOT / 'firmware' / 'modules' / 'battery-pct.json', encoding='utf-8'))])


def widget(img, wid):
    return struct.unpack_from('<4HI', img, WIDGETS + 16 * wid - 0x11000 + 0)[:4], \
        struct.unpack_from('<I', img, WIDGETS + 16 * wid + 12 - 0x11000)[0] & ~1


def raw_for(mv):
    return math.ceil(mv * 4095 / 6600)


def bl_target(img, at):
    from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
    [ins] = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS).disasm(img[at - 0x11000:at - 0x11000 + 4], at)
    assert ins.mnemonic == 'bl'
    return int(ins.op_str[1:], 16)


class Battery:
    """One emulator, several draws over time (widget 15 unless told)."""

    def __init__(self, img, wid=DMM_ICON):
        self.img, self.emu = img, Emu(img)
        (x, y, w, h), self.fn = widget(img, wid)
        for i, v in enumerate((x, y, w, h)):
            self.emu.write_u32(CLIP + 4 * i, v)
        self.emu.stub(FILL)
        self.emu.stub(TEXT)

    def draw(self, mv=None, tick=1000, charging=False, raw=None):
        e = self.emu
        if raw is None:
            raw = raw_for(mv)
        e.uc.mem_write(STATE, struct.pack('<H', raw))
        e.write_u32(TICKS, tick)
        e.write_u8(CHARGE_FLAGS, 0x82 if charging else 0x00)
        e.call_args.clear()
        e.call(self.fn)
        texts = [a for a in e.call_args if a[0] == TEXT]
        if not texts:
            return None, None
        sp = texts[-1][5]
        s = e.read_str(e.read_u32(sp))
        return s, e.read_u32(sp + 8) & 0xFFFF


def test_icons_draw_with_our_function(image):
    (_, fn15), (_, fn6) = widget(image, DMM_ICON), widget(image, SCOPE_ICON)
    assert fn15 == fn6 and 0x66C40 <= fn15 < 0x6C249


def test_scope_widget_fits_the_text(image):
    assert widget(image, SCOPE_ICON)[0] == (454, 8, 26, 13)
    assert widget(image, DMM_ICON)[0] == (440, 15, 28, 14)        # stock rect, '100%' is 25 px


@pytest.mark.parametrize('mv,pct', [tuple(p) for p in CURVE])
def test_percent_from_curve(image, mv, pct):
    assert Battery(image).draw(mv)[0] == f'{pct}%'


@pytest.mark.parametrize('mv,pct', [(4300, 100), (3835, 45), (3600, 0)])
def test_percent_between_and_outside_points(image, mv, pct):
    assert Battery(image).draw(mv)[0] == f'{pct}%'


def test_text_font_and_colours(image):
    b = Battery(image)
    assert b.draw(3835) == ('45%', WHITE)
    assert Battery(image).draw(3700) == ('6%', RED)
    assert Battery(image).draw(3835, charging=True) == ('45%', YELLOW)
    sp = b.emu.call_args[-1][5]
    assert b.emu.read_u32(sp + 4) == FONT_12


def test_scope_icon_too(image):
    assert Battery(image, SCOPE_ICON).draw(3835)[0] == '45%'


def test_nothing_before_the_first_sample(image):
    b = Battery(image)
    assert b.draw(raw=0) == (None, None)
    assert [a for a in b.emu.call_args if a[0] == FILL]         # area still cleared


def test_charging_flag_is_consumed_like_stock(image):
    b = Battery(image)
    b.emu.write_u32(IRQ_ENABLE, 0)
    b.draw(3835, charging=True)
    assert b.emu.read_u8(CHARGE_FLAGS) == 0x02
    assert b.emu.read_u32(IRQ_ENABLE) & 0x8000


def test_follows_real_value_first_minute(image):
    b = Battery(image)
    assert b.draw(3910, tick=0)[0] == '70%'
    assert b.draw(3850, tick=30_000)[0] == '50%'


def test_never_rises_on_battery(image):
    b = Battery(image)
    b.draw(3850, tick=0)
    b.draw(3850, tick=61_000)
    assert b.draw(3950, tick=62_000)[0] == '50%'


def test_falls_1pct_per_15s(image):
    b = Battery(image)
    b.draw(3950, tick=0)                                        # 80 %
    real78 = 3910 + (3950 - 3910) * 8 // 10                     # 78 %
    assert b.draw(real78, tick=61_000)[0] == '79%'
    assert b.draw(real78, tick=70_000)[0] == '79%'
    assert b.draw(real78, tick=76_000)[0] == '78%'
    assert b.draw(real78, tick=100_000)[0] == '78%'


def test_falls_1pct_per_3s_when_5pct_behind(image):
    b = Battery(image)
    b.draw(3950, tick=0)                                        # 80 %
    assert b.draw(3880, tick=61_000)[0] == '79%'                # real 60 %
    assert b.draw(3880, tick=63_000)[0] == '79%'
    assert b.draw(3880, tick=64_000)[0] == '78%'


def test_unplug_restarts_follow_window(image):
    b = Battery(image)
    b.draw(3950, tick=0)
    b.draw(3850, tick=61_000)                                   # 79 %, window over
    assert b.draw(4020, tick=1_800_000, charging=True)[0] == '90%'
    assert b.draw(3850, tick=1_801_000)[0] == '50%'             # 60 s window again after charging


def test_raw_capture_normal_path(image, stock):
    assert stock[RAW_SITE - 0x11000:RAW_SITE - 0x11000 + 4] == bytes.fromhex('6f f3 1f 30')   # bfc r0,#12,#20
    e = Emu(image)
    r = e.call(bl_target(image, RAW_SITE), r0=0xABC12345)
    assert r.r0 == 0x345
    assert struct.unpack('<H', bytes(e.uc.mem_read(STATE, 2)))[0] == 0x345


def test_raw_capture_while_charging(image, stock):
    assert stock[CHARGE_SITE - 0x11000:CHARGE_SITE - 0x11000 + 6] == bytes.fromhex('01 31 01 f0 7f 00')
    e = Emu(image)
    e.write_u32(ADC_STATUS, 1)
    e.write_u32(ADC_DATA, 0xF7FF)
    r = e.call(bl_target(image, CHARGE_SITE), regs={'r1': 0x83})
    assert (r.r0, e.reg('r1')) == (0x04, 0x84)
    assert struct.unpack('<H', bytes(e.uc.mem_read(STATE, 2)))[0] == 0x7FF
    assert e.read_u32(ADC_CTRL) & 1


def test_state_ram_is_never_addressed_by_stock(stock):
    app = stock[0x1000:0x1000 + 0x6A9C0]
    words = {struct.unpack_from('<I', app, o)[0] for o in range(0, len(app) - 3, 4)}   # literal pools are 4-aligned
    assert not [w for w in words if STATE <= w < STATE + 0x20]
    for o in range(0, len(app) - 20, 2):                         # movw rd,#0xFF00..0xFF1F + movt rd,#0x2000
        hw1, hw2 = struct.unpack_from('<HH', app, o)
        if hw1 == 0xF64F and (hw2 & 0x7000) == 0x7000 and (hw2 & 0xFF) < 0x20:
            rd = (hw2 >> 8) & 0xF
            for k in range(o + 4, o + 20, 2):
                t1, t2 = struct.unpack_from('<HH', app, k)
                assert not (t1 == 0xF2C2 and t2 == (rd << 8)), hex(o + 0x12000)


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    b = Battery(image)
    for tick, charging in ((0, False), (61_000, False), (62_000, True)):
        b.draw(3850, tick=tick, charging=charging)
    assert saved_writes(b.emu, saved) == []


def test_stock_calls_get_an_8_byte_aligned_stack(image):
    # AAPCS: SP is 8-byte aligned at every public call (unicorn does not enforce it)
    from unicorn import UC_HOOK_CODE
    b = Battery(image)
    sps = []
    for f in (FILL, TEXT):
        b.emu.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: sps.append(b.emu.reg('sp')), begin=f, end=f)
    entry = b.emu.reg('sp')
    b.draw(3835)
    assert sps and entry % 8 == 0 and all(sp % 8 == 0 for sp in sps)
