"""Map of the probe-dependent scope code (findings 2026-12-02), checked
against the stock image so the probe-ext module hooks the right
instructions. Probe of channel ch = (S[0x106] >> 2*ch) & 3 (X1/X10/X100);
every voltage readout multiplies by pow(10, exponent) where the exponent
comes from an int->double call (i2d 0x5454E) on the probe (plus the V/div
decade for cursors). No probe-dependent voltage comes from the FPGA.
"""
import pytest
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs

I2D = 0x5454E
# exponent -> double conversions: measurements (Vrms, Avg, Vpp, Vmax, Vmin), cursors Y1/Y2/dY, trigger level
EXPONENT_SITES = {
    'Vrms': 0x42F46, 'Avg': 0x430A8, 'Vpp': 0x431C8, 'Vmax': 0x432F0, 'Vmin': 0x4341C,
    'Y1': 0x20020, 'Y2': 0x2013A, 'dY': 0x20248, 'trigger': 0x1F506,
}
MEAS_UNIT_STRING_LOADS = (0x1FA88, 0x1FAD2, 0x1FB04, 0x1FB28)    # ldr.w r3, [r0, r7, lsl #2], r0 = 0x5A538
CURSOR_UNIT_TABLE_LOAD = 0x20B58                                  # movw rX, #0xa568
PROBE_LABEL_TABLE, VDIV_LABEL_TABLE = 0x5A240, 0x5A24C
PROBE_HANDLERS = {0x5547C: 0x49C04, 0x55480: 0x49C40, 0x55484: 0x49C88}   # X1, X10, X100


def ins_at(img, addr):
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    return next(md.disasm(img[addr - 0x11000:addr - 0x11000 + 4], addr))


@pytest.mark.parametrize('name,addr', EXPONENT_SITES.items())
def test_exponent_sites_convert_int_to_double(stock, name, addr):
    i = ins_at(stock, addr)
    assert (i.mnemonic, i.op_str) == ('bl', f'#0x{I2D:x}'), name


@pytest.mark.parametrize('addr', MEAS_UNIT_STRING_LOADS)
def test_measurement_unit_string_loads(stock, addr):
    i = ins_at(stock, addr)
    assert (i.mnemonic, i.op_str) == ('ldr.w', 'r3, [r0, r7, lsl #2]')
    assert ins_at(stock, addr - 8).op_str.endswith('#0xa538')


def test_cursor_unit_table_load(stock):
    i = ins_at(stock, CURSOR_UNIT_TABLE_LOAD)
    assert i.mnemonic == 'movw' and i.op_str.endswith('#0xa568')


def test_label_tables(stock):
    import struct

    def s(ptr):
        o = ptr - 0x11000
        return stock[o:stock.index(b'\0', o)].decode()

    probes = [s(struct.unpack_from('<I', stock, PROBE_LABEL_TABLE - 0x11000 + 4 * i)[0]) for i in range(3)]
    vdiv = [s(struct.unpack_from('<I', stock, VDIV_LABEL_TABLE - 0x11000 + 4 * i)[0]) for i in range(17)]
    assert probes == ['X1', 'X10', 'X100']
    assert vdiv[:4] == ['5mV', '10mV', '20mV', '50mV'] and len(vdiv) == 17


def test_probe_handlers(stock):
    import struct
    for slot, fn in PROBE_HANDLERS.items():
        assert struct.unpack_from('<I', stock, slot - 0x11000)[0] & ~1 == fn
