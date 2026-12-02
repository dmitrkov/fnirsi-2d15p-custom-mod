"""Module probe-ext, scaling: per-channel display modes (RAM 0x2000FF18 CH1,
0x2000FF19 CH2: 0 stock, 1 x20, 2 clamp 100 mV/A = x10 in amps, 3 clamp
10 mV/A = x100 A, 4 clamp 1 mV/A = x1000 A). The stock probe field S+0x106
is never written. Every voltage readout scales by pow(10, e) with e from an
int->double call; the module replaces those calls so that
e = stock e - stock probe + our exponent (log10(20) for x20, 1/2/3 clamps),
and switches V unit strings to A in clamp modes (map: test_probe_map.py).
Mode 0 must behave exactly like stock.
"""
import json
import math
import struct

import pytest
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields
from test_probe_map import EXPONENT_SITES, MEAS_UNIT_STRING_LOADS

S = 0x20000198
MODE = 0x2000FF18
PROBE, VDIV, ACTIVE = S + 0x106, S + 0x2C, S + 4
MEAS_UNITS, CURSOR_UNITS = 0x5A538, 0x5A568
PROBE_LABELS, VDIV_LABELS = 0x5A240, 0x5A24C
CURSOR_UNIT_LOAD = 0x20B68
TRIG_MV, TRIG_V = 0x1F580, 0x1F5AA
PLATE = {'probe1': 0x2C2F0, 'probe2': 0x2C4B2, 'vdiv1': 0x2C32A, 'vdiv2': 0x2C4EC}
STOCK_VDIV = ['5mV', '10mV', '20mV', '50mV', '100mV', '200mV', '500mV', '1V', '2V', '5V', '10V']
X20_VDIV = ['100mV', '200mV', '400mV', '1V', '2V', '4V', '10V', '20V', '40V', '100V', '200V']
AMP_VDIV = ['5mA', '10mA', '20mA', '50mA', '100mA', '200mA', '500mA', '1A', '2A', '5A', '10A', '20A', '50A',
            '100A', '200A', '500A', '1KA', '2KA', '5KA', '10KA']
OUR_EXP = {1: math.log10(20), 2: 1.0, 3: 2.0, 4: 3.0}


@pytest.fixture(scope='module')
def image(stock):
    return build(stock, [json.load(open(ROOT / 'firmware' / 'modules' / 'probe-ext.json', encoding='utf-8'))])


def bl_target(img, at):
    [ins] = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS).disasm(img[at - 0x11000:at - 0x11000 + 4], at)
    assert ins.mnemonic == 'bl', hex(at)
    return int(ins.op_str[1:], 16)


def emu(img, modes=(0, 0), probe=0, vdiv=0, active=0):
    e = Emu(img)
    e.write_u8(MODE, modes[0])
    e.write_u8(MODE + 1, modes[1])
    e.write_u8(PROBE, probe)
    e.write_u8(VDIV, vdiv)
    e.write_u8(ACTIVE, active)
    return e


def as_double(e, r):
    return struct.unpack('<d', struct.pack('<II', r.r0, e.reg('r1')))[0]


def cstr(e, ptr):
    return e.read_str(ptr)


def ptr(img, table, i):
    return struct.unpack_from('<I', img, table - 0x11000 + 4 * i)[0]


# ---------- exponent ----------

@pytest.mark.parametrize('name', ['Vrms', 'Avg', 'Vpp', 'Vmax', 'Vmin'])
@pytest.mark.parametrize('ch', [0, 1])
def test_measurement_exponent(image, name, ch):
    site = bl_target(image, EXPONENT_SITES[name])
    for stock_probe in (0, 1, 2):
        e = emu(image)
        assert as_double(e, e.call(site, r0=stock_probe, regs={'r1': 2 * ch})) == stock_probe     # mode 0
        for mode, want in OUR_EXP.items():
            modes = (mode, 0) if ch == 0 else (0, mode)
            e = emu(image, modes=modes, probe=stock_probe << (2 * ch))
            assert as_double(e, e.call(site, r0=stock_probe, regs={'r1': 2 * ch})) == pytest.approx(want)


@pytest.mark.parametrize('name', ['Y1', 'Y2', 'dY', 'trigger'])
def test_active_channel_exponent(image, name):
    site = bl_target(image, EXPONENT_SITES[name])
    stock_e = 1 + 2                                    # CH2 X10 + vdiv decade 2 (cursor form)
    e = emu(image, probe=0b0100, active=1)
    assert as_double(e, e.call(site, r0=stock_e)) == stock_e
    for mode, want in OUR_EXP.items():
        e = emu(image, modes=(0, mode), probe=0b0100, active=1)
        assert as_double(e, e.call(site, r0=stock_e)) == pytest.approx(2 + want)
    e = emu(image, modes=(3, 0), probe=0b0100, active=1)                 # CH1 mode does not matter
    assert as_double(e, e.call(site, r0=stock_e)) == stock_e


# ---------- units ----------

@pytest.mark.parametrize('site', MEAS_UNIT_STRING_LOADS)
def test_measurement_units(image, stock, site):
    v = bl_target(image, site)
    for mode, idx, want in ((0, 9, 'V'), (1, 9, 'V'), (2, 8, 'mA'), (3, 9, 'A'), (4, 10, 'KA'), (3, 5, 'ms'),
                            (3, 7, '%')):
        e = emu(image, modes=(0, mode))
        e.call(v, regs={'r0': MEAS_UNITS, 'r7': idx, 'r8': 1})
        assert cstr(e, e.reg('r3')) == want, (mode, idx)


def test_cursor_units(image):
    v = bl_target(image, CURSOR_UNIT_LOAD)
    for mode, slot, idx, want in ((0, 4, 9, 'V'), (2, 4, 8, 'mA'), (3, 3, 9, 'A'), (3, 1, 5, 'ms'), (1, 5, 9, 'V')):
        e = emu(image, modes=(mode, 0), active=0)
        e.call(v, regs={'r0': CURSOR_UNITS, 'r2': idx, 'sb': slot, 'r5': S})
        assert cstr(e, e.reg('r3')) == want, (mode, slot, idx)


def test_trigger_level_format(image):
    for site, stock_fmt, amp_fmt in ((TRIG_MV, '%.2fmV', '%.2fmA'), (TRIG_V, '%.2fV', '%.2fA')):
        v = bl_target(image, site)
        for mode, want in ((0, stock_fmt), (1, stock_fmt), (2, amp_fmt), (4, amp_fmt)):
            e = emu(image, modes=(0, mode), active=1)
            e.call(v)
            assert cstr(e, e.reg('r1')) == want


# ---------- channel plates ----------

def test_probe_labels(image, stock):
    v1, v2 = bl_target(image, PLATE['probe1']), bl_target(image, PLATE['probe2'])
    for mode, want in ((1, 'X20'), (2, '100mV/A'), (3, '10mV/A'), (4, '1mV/A')):
        e = emu(image, modes=(mode, 0))
        assert cstr(e, e.call(v1, r0=1, regs={'r1': PROBE_LABELS}).r0) == want
        e = emu(image, modes=(0, mode))
        assert cstr(e, e.call(v2, r0=4, regs={'r1': 0xA240}).r0) == want
    for p, want in enumerate(['X1', 'X10', 'X100']):                         # mode 0 = stock
        e = emu(image)
        assert cstr(e, e.call(v1, r0=p, regs={'r1': PROBE_LABELS}).r0) == want
        assert cstr(e, e.call(v2, r0=4 * p, regs={'r1': 0xA240}).r0) == want


@pytest.mark.parametrize('ch', [0, 1])
def test_vdiv_labels(image, ch):
    v = bl_target(image, PLATE['vdiv1' if ch == 0 else 'vdiv2'])
    for vd in range(11):
        nib = vd << (4 * ch)
        e = emu(image, vdiv=nib)
        assert cstr(e, e.call(v, r0=vd, regs={'r1': VDIV_LABELS}).r0) == STOCK_VDIV[vd]          # mode 0, X1
        e = emu(image, vdiv=nib, probe=1 << (2 * ch))                                           # mode 0, X10
        assert cstr(e, e.call(v, r0=3 + vd, regs={'r1': VDIV_LABELS}).r0) == (STOCK_VDIV + ['20V', '50V', '100V'])[3 + vd]
        for mode in (1, 2, 3, 4):
            modes = (mode, 0) if ch == 0 else (0, mode)
            e = emu(image, modes=modes, vdiv=nib)
            got = cstr(e, e.call(v, r0=6 + vd, regs={'r1': VDIV_LABELS}).r0)
            assert got == (X20_VDIV[vd] if mode == 1 else AMP_VDIV[vd + 3 * (mode - 1)]), (mode, vd)


def test_hook_sites(image, stock):
    sites = list(EXPONENT_SITES.values()) + list(MEAS_UNIT_STRING_LOADS) + [CURSOR_UNIT_LOAD, TRIG_MV, TRIG_V] + \
        list(PLATE.values())
    for s in sites:
        assert 0x66C40 <= bl_target(image, s) < 0x6C249


def test_no_saved_field_is_written(image, stock):
    saved = saved_fields(stock)
    e = emu(image, modes=(3, 1), probe=0b0101, vdiv=0x33, active=1)
    e.call(bl_target(image, EXPONENT_SITES['Vpp']), r0=1, regs={'r1': 0})
    e.call(bl_target(image, EXPONENT_SITES['Y1']), r0=2)
    e.call(bl_target(image, PLATE['vdiv2']), r0=6, regs={'r1': VDIV_LABELS})
    assert saved_writes(e, saved) == []


def test_ch2_stock_labels_ignore_high_bits(image):
    # module dmm-remember keeps the DMM function in bits 4-6 of S+0x106; the stock CH2 plate code does
    # not mask them (and #0xFC; lsrs #2), so the CH2 veneers must, also in mode 0
    byte = 0x50 | (1 << 2) | 2                                   # function 5, CH2 X10, CH1 X100
    for vd in (0, 7, 10):
        e = emu(image, probe=byte, vdiv=vd << 4)
        assert cstr(e, e.call(bl_target(image, PLATE['probe2']), r0=byte & 0xFC, regs={'r1': 0xA240}).r0) == 'X10'
        e = emu(image, probe=byte, vdiv=vd << 4)
        stock_index = (byte >> 2) * 3 + vd                       # what the stock code passes
        got = cstr(e, e.call(bl_target(image, PLATE['vdiv2']), r0=stock_index, regs={'r1': VDIV_LABELS}).r0)
        assert got == (STOCK_VDIV + ['20V', '50V', '100V'])[3 + vd]
