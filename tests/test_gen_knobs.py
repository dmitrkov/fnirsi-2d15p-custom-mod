"""Module knobs, generator part (wish 9): one knob per parameter.

Vertical turn = frequency by the current step (sine <= 10 MHz, other
waveforms <= 2 MHz, >= 1 Hz; none for DC and Noise), Vertical press = next
step (1k, 10k, 100k, 1M, 1, 10, 100 Hz; 0 after boot = 1 kHz), Horizontal =
amplitude and the large Trigger knob = duty (Square only), both through the
stock on-screen arrow handlers. Knobs do nothing while the keypad is open
(+0xE34 != 0). The step is drawn under the generator rows.

Directions: events 29, 27, 26 count up on the key-test page (taken as
clockwise; 26 confirmed on the device 2026-12-02). Vertical press = event 22
(no stock action outside the key-test page; device 2026-12-02); event 10 is
the Display key and stays stock. Text coordinates of 0x1984C are absolute
screen coordinates (device 2026-12-02): the step goes under the rows.
"""
import json
import struct

import pytest
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

S = 0x20000198
PAGE, PANEL, WAVE = S + 0xE33, S + 0xE34, S + 0x451
FREQ, DUTY, AMP = S + 0x454, S + 0x458, S + 0x459
STEP = 0x2000060B                     # S + 0x473, unused by stock
GENERATOR_FIELDS = set(range(S + 0x450, S + 0x45A))
EVENT_QUEUE, SYNC_QUEUE, SYNC_HANDLE = 0x2000324C, 0x20003250, 0x2222
QUEUE_SEND, POST_WIDGET, DRAW_TEXT, GEN_DRAW = 0x50DC4, 0x13C84, 0x1984C, 0x28A10
AMP_DOWN, AMP_UP, DUTY_DOWN, DUTY_UP = 0x48A00, 0x48AA0, 0x48B90, 0x48C40
TRIG_CCW, TRIG_CW, HOR_CW, HOR_CCW, VERT_CW, VERT_CCW, VERT_PRESS = 25, 26, 27, 28, 29, 30, 22
STOCK = {HOR_CW: 0x2D7D0, HOR_CCW: 0x2D80C, VERT_CW: 0x2D848, VERT_CCW: 0x2D8C0, VERT_PRESS: 0x2CD3C,
         TRIG_CCW: 0x2D400, TRIG_CW: 0x2D5E8}
SINE, SQUARE, RAMP, DC, NOISE = 0, 1, 2, 3, 4
HANDLERS, PARAMS_WIDGET_FN = 0x55398, 0x59D20 + 0x1E * 16 + 0xC
STEP_HZ = [1_000, 10_000, 100_000, 1_000_000, 1, 10, 100]
STEP_TEXT = ['1 kHz', '10 kHz', '100 kHz', '1 MHz', '1 Hz', '10 Hz', '100 Hz']


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'knobs.json', encoding='utf-8'))
    return build(stock, [module])


def setup(img, wave, freq, amp, duty, step, page, panel):
    emu = Emu(img)
    for addr, value in ((PAGE, page), (PANEL, panel), (WAVE, wave), (AMP, amp), (DUTY, duty), (STEP, step)):
        emu.write_u8(addr, value)
    emu.write_u32(FREQ, freq)
    emu.write_u32(EVENT_QUEUE, 1)
    emu.write_u32(SYNC_QUEUE, SYNC_HANDLE)
    emu.stub(QUEUE_SEND, 1)
    emu.stub(POST_WIDGET)
    sent = []
    emu.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d: sent.append(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 1)[0]),
                    None, QUEUE_SEND, QUEUE_SEND)
    return emu, sent


def state(emu, sent, result):
    return {'freq': emu.read_u32(FREQ), 'amp': emu.read_u8(AMP), 'duty': emu.read_u8(DUTY),
            'step': emu.read_u8(STEP), 'sent': sent,
            'posted': [r0 for a, r0 in emu.calls if a == POST_WIDGET], 'stopped': result.stopped_at}


def run(img, func, wave=SINE, freq=1000, amp=10, duty=50, step=0, page=3, panel=0, stop=()):
    emu, sent = setup(img, wave, freq, amp, duty, step, page, panel)
    result = emu.call(func, stop_at=set(stop))
    return state(emu, sent, result), emu


def knob(img, event_id, **kw):
    func = struct.unpack_from('<I', img, HANDLERS - 0x11000 + 4 * (event_id - 1))[0] & ~1
    return run(img, func, stop=STOCK.values(), **kw)


# --- frequency (Vertical) --------------------------------------------------

def test_vertical_clockwise_adds_one_step(image):
    st, _ = knob(image, VERT_CW, freq=1000, step=0)
    assert (st['freq'], st['sent']) == (2000, [0x10])
    assert 0x1E in st['posted']


def test_vertical_counter_clockwise_subtracts_one_step(image):
    assert knob(image, VERT_CCW, freq=5000, step=0)[0]['freq'] == 4000


def test_frequency_does_not_go_below_1_hz(image):
    assert knob(image, VERT_CCW, freq=500, step=0)[0]['freq'] == 1


def test_sine_frequency_stops_at_10_mhz(image):
    assert knob(image, VERT_CW, wave=SINE, freq=9_999_500, step=0)[0]['freq'] == 10_000_000


@pytest.mark.parametrize('wave', [SQUARE, RAMP, 5, 6, 7, 8])
def test_other_waveforms_stop_at_2_mhz(image, wave):
    assert knob(image, VERT_CW, wave=wave, freq=1_999_900, step=0)[0]['freq'] == 2_000_000


@pytest.mark.parametrize('step', range(7))
def test_step_sizes(image, step):
    assert knob(image, VERT_CW, freq=1_000_000, step=step)[0]['freq'] == 1_000_000 + STEP_HZ[step]


@pytest.mark.parametrize('wave', [DC, NOISE])
def test_no_frequency_for_dc_and_noise(image, wave):
    st, _ = knob(image, VERT_CW, wave=wave, freq=1000)
    assert (st['freq'], st['sent']) == (1000, [])


# --- step (Vertical press) -------------------------------------------------

def test_vertical_press_selects_the_next_step(image):
    st, _ = knob(image, VERT_PRESS, step=0)
    assert st['step'] == 1 and 0x1E in st['posted']


def test_step_wraps_around(image):
    assert knob(image, VERT_PRESS, step=6)[0]['step'] == 0


# --- amplitude (Horizontal) and duty (Trigger) = stock arrows --------------

@pytest.mark.parametrize('event_id,arrow,amp', [(HOR_CW, AMP_UP, 10), (HOR_CW, AMP_UP, 30),
                                                (HOR_CCW, AMP_DOWN, 10), (HOR_CCW, AMP_DOWN, 1)])
def test_amplitude_knob_equals_the_stock_arrow(image, stock, event_id, arrow, amp):
    mine, _ = knob(image, event_id, amp=amp)
    theirs, _ = run(stock, arrow, amp=amp)
    assert (mine['amp'], mine['sent']) == (theirs['amp'], theirs['sent'])


@pytest.mark.parametrize('event_id,arrow,duty', [(TRIG_CW, DUTY_UP, 50), (TRIG_CW, DUTY_UP, 99),
                                                 (TRIG_CCW, DUTY_DOWN, 50), (TRIG_CCW, DUTY_DOWN, 0)])
def test_duty_knob_equals_the_stock_arrow_for_square(image, stock, event_id, arrow, duty):
    mine, _ = knob(image, event_id, wave=SQUARE, duty=duty)
    theirs, _ = run(stock, arrow, wave=SQUARE, duty=duty)
    assert (mine['duty'], mine['sent']) == (theirs['duty'], theirs['sent'])


@pytest.mark.parametrize('wave', [SINE, RAMP, DC, NOISE])
def test_no_duty_without_a_duty_row(image, wave):
    st, _ = knob(image, TRIG_CW, wave=wave, duty=50)
    assert (st['duty'], st['sent']) == (50, [])


# --- keypad open, other pages ----------------------------------------------

@pytest.mark.parametrize('event_id', [VERT_CW, VERT_CCW, VERT_PRESS, HOR_CW, HOR_CCW, TRIG_CW, TRIG_CCW])
def test_knobs_do_nothing_while_the_keypad_is_open(image, event_id):
    st, _ = knob(image, event_id, wave=SQUARE, panel=1)
    assert (st['freq'], st['amp'], st['duty'], st['step'], st['sent']) == (1000, 10, 50, 0, [])


@pytest.mark.parametrize('event_id', [VERT_CW, VERT_CCW, VERT_PRESS, HOR_CW, HOR_CCW])
def test_other_pages_use_the_stock_handler(image, event_id):
    for page in (2, 5):
        assert knob(image, event_id, page=page)[0]['stopped'] == STOCK[event_id]


# --- step shown on screen --------------------------------------------------

def draw_params(img, wave, step):
    func = struct.unpack_from('<I', img, PARAMS_WIDGET_FN - 0x11000)[0] & ~1
    emu, _ = setup(img, wave, 1000, 10, 50, step, 3, 0)
    emu.stub(GEN_DRAW)
    emu.stub(DRAW_TEXT)
    emu.call(func)
    order = [a for a, _ in emu.calls if a in (GEN_DRAW, DRAW_TEXT)]
    texts = [emu.read_str(emu.read_u32(sp)) for a, *_, sp in emu.call_args if a == DRAW_TEXT]
    boxes = [(r0, r1, r2, r3) for a, r0, r1, r2, r3, sp in emu.call_args if a == DRAW_TEXT]
    return order, texts, boxes


@pytest.mark.parametrize('step', range(7))
def test_step_is_drawn_after_the_stock_rows(image, step):
    order, texts, _ = draw_params(image, SINE, step)
    assert order == [GEN_DRAW, DRAW_TEXT]
    assert texts == ['Step: ' + STEP_TEXT[step]]


def test_step_is_drawn_under_the_rows(image):
    # absolute screen box: below the duty row (Square, y ~217..241), inside widget 0x1E (y 124..269)
    [(x, y, w, h)] = draw_params(image, SINE, 0)[2]
    assert (x, y, w, h) == (320, 248, 150, 18)
    assert y + h <= 269 and x + w <= 480


@pytest.mark.parametrize('wave', [DC, NOISE])
def test_no_step_without_frequency(image, wave):
    assert draw_params(image, wave, 0) == ([GEN_DRAW], [], [])


def test_display_key_stays_stock(image, stock):
    off = HANDLERS - 0x11000 + 4 * (10 - 1)
    assert image[off:off + 4] == stock[off:off + 4]


# --- calibration guard -----------------------------------------------------

def test_only_generator_fields_are_written(image, stock):
    saved = saved_fields(stock)
    for event_id in (VERT_CW, VERT_CCW, VERT_PRESS, HOR_CW, HOR_CCW, TRIG_CW, TRIG_CCW):
        for wave in (SINE, SQUARE, DC):
            _, emu = knob(image, event_id, wave=wave)
            assert saved_writes(emu, saved, allowed=GENERATOR_FIELDS) == []
