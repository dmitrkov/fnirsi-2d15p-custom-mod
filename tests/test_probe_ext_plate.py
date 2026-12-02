"""Module probe-ext, channel plates: the probe label field is widened
symmetrically (x 0x1BA -> 0x1B2, w 0x1E -> 0x2E; the text is centred, so the
stock X1/X10/X100 stay where they were) and the clamp labels use the 12 px
font, so '100mV/A' fits and does not wrap onto the V/div line (device
2026-12-02: '10mV/A' overlapped '1KA').
"""
import json

import pytest
from unicorn import UC_HOOK_CODE

from build import build
from conftest import ROOT
from fwemu import Emu
from test_probe_ext_panel import fw_font, load

S = 0x20000198
MODE, PROBE, ENABLED = 0x2000FF18, S + 0x106, S + 0xA
PLATES = {0: 0x2C1E0, 1: 0x2C3A0}
TEXT, FILL = 0x1984C, 0x2FB14
FONT12, FONT14 = 0x20001044, 0x20001074
PROBE_ROW_Y = {0: 0x48, 1: 0x86}


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [load('ram-init'), load('probe-ext')])


def plate_texts(img, ch, mode=0, probe=0):
    e = Emu(img)
    e.uc.mem_write(0x20000000, bytes(fw_font.rw_image(img)))
    e.write_u8(MODE + ch, mode)
    e.write_u8(PROBE, probe << (2 * ch))
    e.write_u8(ENABLED, 3)
    out = []

    def on_text(uc, addr, size, _):
        sp = e.reg('sp')
        out.append((e.read_str(e.read_u32(sp)), (e.reg('r0'), e.reg('r1'), e.reg('r2'), e.reg('r3')),
                    e.read_u32(sp + 4)))
    e.uc.hook_add(UC_HOOK_CODE, on_text, begin=TEXT, end=TEXT)
    for f in (TEXT, FILL, 0x2EA48):
        e.stub(f)
    e.call(PLATES[ch], max_insns=2_000_000)
    return out


def probe_line(texts, ch):
    return [t for t in texts if t[1][1] == PROBE_ROW_Y[ch]]


@pytest.mark.parametrize('ch', [0, 1])
@pytest.mark.parametrize('mode,label,font', [(0, 'X10', FONT14), (1, 'X20', FONT14), (2, '100mV/A', FONT12),
                                             (3, '10mV/A', FONT12), (4, '1mV/A', FONT12)])
def test_probe_label_fits(image, ch, mode, label, font):
    [(text, rect, used_font)] = probe_line(plate_texts(image, ch, mode=mode, probe=1), ch)
    assert text == label
    assert rect == (0x1B2, PROBE_ROW_Y[ch], 0x2E, 0xE)
    assert used_font == font
    fonts = fw_font.load(image)
    assert fw_font.text_width(fonts[12 if font == FONT12 else 14], text) <= rect[2]


@pytest.mark.parametrize('ch', [0, 1])
def test_stock_label_keeps_its_centre(image, stock, ch):
    [(t1, (x1, _, w1, _), _)] = probe_line(plate_texts(image, ch, probe=2), ch)
    [(t0, (x0, _, w0, _), _)] = probe_line(plate_texts(stock, ch, probe=2), ch)
    assert t1 == t0 == 'X100' and 2 * x1 + w1 == 2 * x0 + w0
