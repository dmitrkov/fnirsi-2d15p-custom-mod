"""Module dmm-danger (issue #2): the big multimeter reading and its unit turn red at a dangerous voltage.

Stock draw of widget 16 (10,45 460x97) = 0x269E4. It passes one colour, r6 = 0xFFFF, in [sp+8] to the
text function 0x1984C for three texts: the reading at (0x36,0x28) (0x26A66), the AC frequency '%d Hz'
at (0x190,0x2D) (0x26AC2) and the unit at (0x190,0x6F) (args stored by 'stm.w sp,{r0,r1,r6}' at 0x26AE0,
call at 0x26AF0, which module rel turns into its cave that also draws 'REL' at (0xC,0x2E)).

Voltage = the stock test of 0x269E4 for the frequency: function S+0x460 == 1 (V), or 0 (Auto) with the
detected kind S+0x462 == 1 (0x14ADE). S+0x46A: 1 = DC, 2 = AC (0x14322, 0x14ADE). Reading S+0x464 (float,
raw: rel subtracts its offset only in a register), unit S+0x46C (0 mV, 1 V), token S+0x469 (2 = OL).

Thresholds of issue #2: red at |U| >= 30 V AC / 60 V DC, off below 28.5 / 57 V.
"""
import pytest
from unicorn import UC_HOOK_CODE

from build import build
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields
from test_battery_pct import bl_target
from test_dmm_stream import f32, load

S = 0x20000198
FUNC, KIND, VALUE, TOKEN, ACDC, UNIT = S + 0x460, S + 0x462, S + 0x464, S + 0x469, S + 0x46A, S + 0x46C
STATE = 0x2000FF1A                                   # hysteresis byte, mod RAM zeroed by ram-init
REL_FLAG, REL_FUNC, REL_UNIT, REL_OFFSET = 0x200005FB, 0x20000609, 0x2000060A, 0x20000FDC
DRAW, TEXT = 0x269E4, 0x1984C
FORMAT_STUBS = (0x12450, 0x12424, 0x54D28)            # snprintf, sprintf, f2d: the text is not checked here
MAIN_SITE, UNIT_SITE = 0x26A66, 0x26AE0
MAIN, FREQ, UNIT_TEXT, REL_TEXT = (0x36, 0x28), (0x190, 0x2D), (0x190, 0x6F), (0xC, 0x2E)
WHITE, RED = 0xFFFF, 0xF800
AUTO, VOLT, OHM = 0, 1, 2
DC, AC = 1, 2
MV, V = 0, 1
OL, AUTO_TOKEN = 2, 1


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [load('dmm-danger')])


@pytest.fixture(scope='module')
def image_rel(stock):
    return build(stock, [load('dmm-danger'), load('rel')])


class Meter:
    """One emulator, several draws of widget 16 (the hysteresis state lives on between draws)."""

    def __init__(self, img):
        self.emu = Emu(img)
        for f in (TEXT, *FORMAT_STUBS):
            self.emu.stub(f)
        self.texts = {}
        # every text call reuses the caller's [sp+8]: read the colour at the call, not after the draw
        self.emu.uc.hook_add(UC_HOOK_CODE, self._on_text, begin=TEXT, end=TEXT)

    def _on_text(self, uc, addr, size, _):
        e = self.emu
        self.texts[(e.reg('r0'), e.reg('r1'))] = e.read_u32(e.reg('sp') + 8) & 0xFFFF

    def draw(self, volts=0.0, acdc=DC, func=VOLT, kind=1, unit=V, token=0):
        e = self.emu
        for addr, v in ((FUNC, func), (KIND, kind), (ACDC, acdc), (UNIT, unit), (TOKEN, token)):
            e.write_u8(addr, v)
        e.write_u32(VALUE, f32(volts))
        self.texts = {}
        e.call(DRAW)
        texts = self.texts
        assert texts[MAIN] == texts[UNIT_TEXT], 'reading and unit must share the colour'
        return texts

    def colour(self, *args, **kwargs):
        return self.draw(*args, **kwargs)[MAIN]


def test_hooks_replace_the_stock_instructions(image, stock):
    assert stock[MAIN_SITE - 0x11000:MAIN_SITE - 0x11000 + 4] == bytes.fromhex('f2 f7 f1 fe')   # bl 0x1984C
    assert stock[UNIT_SITE - 0x11000:UNIT_SITE - 0x11000 + 4] == bytes.fromhex('8d e8 43 00')   # stm.w sp,{r0,r1,r6}
    for site in (MAIN_SITE, UNIT_SITE):
        assert 0x66600 <= bl_target(image, site) < 0x6C249


@pytest.mark.parametrize('volts,acdc,colour', [
    (29.99, AC, WHITE), (30.0, AC, RED), (-30.0, AC, RED), (230.0, AC, RED),
    (59.9, DC, WHITE), (60.0, DC, RED), (-60.0, DC, RED), (-59.9, DC, WHITE), (45.0, DC, WHITE),
    (0.0, DC, WHITE), (5.0, DC, WHITE)])
def test_threshold(image, volts, acdc, colour):
    assert Meter(image).colour(volts, acdc) == colour


def test_millivolts_are_below_the_threshold(image):
    assert Meter(image).colour(999.0, AC, unit=MV) == WHITE


@pytest.mark.parametrize('mv,colour', [(29990.0, WHITE), (30000.0, RED), (-30000.0, RED)])
def test_millivolts_scale_to_volts(image, mv, colour):
    assert Meter(image).colour(mv, AC, unit=MV) == colour


@pytest.mark.parametrize('acdc', [0, 3])
def test_unknown_acdc_uses_the_ac_thresholds(image, acdc):
    assert Meter(image).colour(30.0, acdc) == RED


@pytest.mark.parametrize('acdc,band,below', [(AC, 29.0, 28.4), (DC, 58.0, 56.9)])
def test_hysteresis(image, acdc, band, below):
    on = 30.0 if acdc == AC else 60.0
    m = Meter(image)
    assert m.colour(band, acdc) == WHITE              # stock after stock
    assert m.colour(on, acdc) == RED
    assert m.colour(band, acdc) == RED                # red after red
    assert m.colour(below, acdc) == WHITE             # below the off level
    assert m.colour(band, acdc) == WHITE


def test_off_level_itself_keeps_red(image):
    m = Meter(image)
    m.colour(35.0, AC)
    assert m.colour(28.5, AC) == RED                  # off only below 28.5 V


def test_acdc_change_clears_the_state(image):
    m = Meter(image)
    assert m.colour(65.0, DC) == RED
    assert m.colour(29.0, AC) == WHITE                # would stay red in the AC band without the clear


def test_non_voltage_function_clears_the_state(image):
    m = Meter(image)
    assert m.colour(35.0, AC) == RED
    assert m.colour(35.0, AC, func=OHM) == WHITE
    assert m.emu.read_u8(STATE) == 0
    assert m.colour(29.0, AC) == WHITE


def test_auto_measuring_voltage(image):
    assert Meter(image).colour(35.0, AC, func=AUTO, kind=1) == RED
    assert Meter(image).colour(65.0, DC, func=AUTO, kind=1) == RED
    assert Meter(image).colour(35.0, AC, func=AUTO, kind=2) == WHITE


@pytest.mark.parametrize('func', [2, 3, 4, 5, 6, 7])
def test_other_functions_keep_stock(image, func):
    assert Meter(image).colour(100.0, AC, func=func) == WHITE


def test_overload_in_voltage_is_red(image):
    m = Meter(image)
    assert m.colour(0.0, AC, token=OL) == RED
    assert m.colour(29.0, AC) == RED                  # OL is above the range, so above the threshold


def test_overload_in_other_function_keeps_stock(image):
    assert Meter(image).colour(0.0, AC, func=OHM, token=OL) == WHITE


def test_other_tokens_keep_stock(image):
    assert Meter(image).colour(100.0, AC, token=AUTO_TOKEN) == WHITE


def test_frequency_label_stays_stock(image):
    texts = Meter(image).draw(230.0, AC)
    assert texts[MAIN] == RED and texts[FREQ] == WHITE


def rel_meter(img, offset, func=VOLT, unit=V):
    m = Meter(img)
    for addr, v in ((REL_FLAG, 1), (REL_FUNC, func), (REL_UNIT, unit)):
        m.emu.write_u8(addr, v)
    m.emu.write_u32(REL_OFFSET, f32(offset))
    return m


def test_rel_compares_the_real_voltage(image_rel):
    texts = rel_meter(image_rel, 34.0).draw(35.0, AC)            # shows ~1 V
    assert texts[MAIN] == RED and texts[REL_TEXT] == WHITE
    assert rel_meter(image_rel, -60.0).colour(5.0, DC) == WHITE  # shows ~65 V


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    m = Meter(image)
    for kwargs in ({'volts': 35.0, 'acdc': AC}, {'volts': 29.0, 'acdc': AC}, {'func': OHM}, {'token': OL}):
        m.draw(**kwargs)
    assert saved_writes(m.emu, saved) == []


def test_text_calls_get_an_8_byte_aligned_stack(image):
    m = Meter(image)
    sps = []
    m.emu.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: sps.append(m.emu.reg('sp')), begin=TEXT, end=TEXT)
    m.draw(35.0, AC)
    assert len(sps) == 3 and all(sp % 8 == 0 for sp in sps)
