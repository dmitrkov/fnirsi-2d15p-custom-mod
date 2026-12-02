"""Generate firmware/modules/probe-ext.json. Run from the repo root: tools/.venv/Scripts/python tools/gen_probe_ext.py"""
import json
import math
import struct
import sys

sys.path.insert(0, 'tools')
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402

STOCK = open('firmware/stock/2D15P_V2.7.0.7_260826.bin', 'rb').read()
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)


def stock_bytes(addr, n):
    return STOCK[addr - 0x11000:addr - 0x11000 + n]


def ins(addr):
    return next(MD.disasm(stock_bytes(addr, 4), addr))


def hx(b):
    return b.hex(' ')


def lo(a):
    return f'#0x{a & 0xFFFF:x}'


def hi(a):
    return f'#0x{a >> 16:x}'


# ---------------- data ----------------
DATA = 0x67000
EXP = DATA                         # 4 doubles: x20, clamp x10, x100, x1000
PLAB = DATA + 0x20                 # 4 pointers (mode 1..4)
X20T = DATA + 0x30                 # 11 pointers
AMPT = DATA + 0x60                 # 20 pointers
AUNIT = DATA + 0xB0                # 3 pointers: mA, A, KA (unit index 8..10)
STR = DATA + 0xC0

probe_labels = ['X20', '100mV/A', '10mV/A', '1mV/A']
x20 = ['100mV', '200mV', '400mV', '1V', '2V', '4V', '10V', '20V', '40V', '100V', '200V']
amp = ['5mA', '10mA', '20mA', '50mA', '100mA', '200mA', '500mA', '1A', '2A', '5A', '10A', '20A', '50A', '100A',
       '200A', '500A', '1KA', '2KA', '5KA', '10KA']
aunit = ['mA', 'A', 'KA']
fmts = ['%.2fmA', '%.2fA']

blob, where = b'', {}
for s in probe_labels + x20 + amp + aunit + fmts:
    if s not in where:
        where[s] = STR + len(blob)
        blob += s.encode() + b'\0'
while len(blob) % 4:
    blob += b'\0'


def ptrs(lst):
    return b''.join(struct.pack('<I', where[s]) for s in lst)


data = struct.pack('<4d', math.log10(20), 1.0, 2.0, 3.0)
data += ptrs(probe_labels) + bytes(PLAB + 16 - (DATA + len(data) + 16))
assert DATA + len(data) == X20T
data += ptrs(x20) + bytes(X20T + 0x30 - (X20T + 44))
assert DATA + len(data) == AMPT
data += ptrs(amp)
assert DATA + len(data) == AUNIT
data += ptrs(aunit) + bytes(4)
assert DATA + len(data) == STR
data += blob
assert DATA + len(data) <= 0x67200, hex(DATA + len(data))

# ---------------- code ----------------
I2D, DADD = 0x5454E, 0x53FF0
S, S_ACTIVE, S_PROBE, S_VDIV = 0x20000198, 0x2000019C, 0x2000029E, 0x200001C4
MODE = 0x2000FF18
CODE = {}

CODE[0x67200] = ('exp_meas', 'measurement exponent: r0 = stock probe, r1 = 2*ch',
                 'lsrs r2, r1, #1; b #0x67220')
CODE[0x67210] = ('exp_active', 'cursor / trigger exponent: r0 = stock exponent, channel = S[4]',
                 f'movw r2, {lo(S_ACTIVE)}; movt r2, {hi(S_ACTIVE)}; ldrb r2, [r2]; b #0x67220')
CODE[0x67220] = ('exp_common', 'r0 = stock exponent, r2 = ch -> double (stock - probe + ours), or i2d when mode 0',
                 f'push {{r4, lr}}; movw r3, {lo(MODE)}; movt r3, {hi(MODE)}; ldrb r4, [r3, r2]; cmp r4, #0; '
                 f'bne ours; pop {{r4, lr}}; b #0x{I2D:x}; '
                 f'ours: movw r3, {lo(S_PROBE)}; movt r3, {hi(S_PROBE)}; ldrb r3, [r3]; lsls r2, r2, #1; '
                 f'lsr.w r3, r3, r2; and r3, r3, #3; subs r0, r0, r3; bl #0x{I2D:x}; '
                 f'movw r3, {lo(EXP - 8)}; movt r3, {hi(EXP - 8)}; add.w r3, r3, r4, lsl #3; ldrd r2, r3, [r3]; '
                 f'bl #0x{DADD:x}; pop {{r4, pc}}')
CODE[0x67280] = ('meas_unit', "measurement unit string: r0 = table, r7 = index, r8 = ch -> r3",
                 f'movw ip, {lo(MODE)}; movt ip, {hi(MODE)}; ldrb.w ip, [ip, r8]; cmp.w ip, #2; blo stk; '
                 f'cmp r7, #8; blo stk; movw r3, {lo(AUNIT - 32)}; movt r3, {hi(AUNIT - 32)}; '
                 f'ldr.w r3, [r3, r7, lsl #2]; bx lr; stk: ldr.w r3, [r0, r7, lsl #2]; bx lr')
CODE[0x672C0] = ('cursor_unit', 'cursor unit string: r0 = table, r2 = index, sb = slot (Y: 3..5), r5 = S -> r3',
                 f'ldrb r3, [r5, #4]; movw ip, {lo(MODE)}; movt ip, {hi(MODE)}; ldrb.w ip, [ip, r3]; '
                 f'cmp.w ip, #2; blo stk; cmp.w sb, #3; blo stk; cmp r2, #8; blo stk; '
                 f'movw r3, {lo(AUNIT - 32)}; movt r3, {hi(AUNIT - 32)}; ldr.w r3, [r3, r2, lsl #2]; bx lr; '
                 f'stk: ldr.w r3, [r0, r2, lsl #2]; bx lr')
for addr, name, stock_fmt, amp_fmt in ((0x67300, 'trig_mv', 0x2042C, '%.2fmA'), (0x67340, 'trig_v', 0x20434, '%.2fA')):
    CODE[addr] = (name, f'trigger level format -> r1 (stock 0x{stock_fmt:X})',
                  f'movw ip, {lo(S_ACTIVE)}; movt ip, {hi(S_ACTIVE)}; ldrb.w ip, [ip]; movw r1, {lo(MODE)}; '
                  f'movt r1, {hi(MODE)}; ldrb.w ip, [r1, ip]; cmp.w ip, #2; blo stk; '
                  f'movw r1, {lo(where[amp_fmt])}; movt r1, {hi(where[amp_fmt])}; bx lr; '
                  f'stk: movw r1, {lo(stock_fmt)}; movt r1, {hi(stock_fmt)}; bx lr')
CODE[0x67380] = ('probe_label1', 'CH1 probe label: r1 = 0x5A240, r0 = probe -> r0',
                 f'movw ip, {lo(MODE)}; movt ip, {hi(MODE)}; ldrb.w ip, [ip]; cmp.w ip, #0; bne ours; '
                 f'ldr.w r0, [r1, r0, lsl #2]; bx lr; ours: movw r1, {lo(PLAB - 4)}; movt r1, {hi(PLAB - 4)}; '
                 f'ldr.w r0, [r1, ip, lsl #2]; bx lr')
CODE[0x673B0] = ('probe_label2', 'CH2 probe label (replaces movt r1,#5; ldr r0,[r1,r0]): r0 = probe*4 -> r0',
                 f'movw ip, {lo(MODE + 1)}; movt ip, {hi(MODE + 1)}; ldrb.w ip, [ip]; cmp.w ip, #0; bne ours; '
                 f'movt r1, #5; ldr r0, [r1, r0]; bx lr; ours: movw r1, {lo(PLAB - 4)}; movt r1, {hi(PLAB - 4)}; '
                 f'ldr.w r0, [r1, ip, lsl #2]; bx lr')
for addr, name, ch in ((0x673E0, 'vdiv_label1', 0), (0x67440, 'vdiv_label2', 1)):
    vd = 'and r0, r0, #0xf' if ch == 0 else 'lsrs r0, r0, #4'
    CODE[addr] = (name, f'CH{ch + 1} V/div label: r1 = 0x5A24C, r0 = stock index -> r0',
                  f'movw ip, {lo(MODE + ch)}; movt ip, {hi(MODE + ch)}; ldrb.w ip, [ip]; cmp.w ip, #0; '
                  f'bne ours; ldr.w r0, [r1, r0, lsl #2]; bx lr; '
                  f'ours: movw r1, {lo(S_VDIV)}; movt r1, {hi(S_VDIV)}; ldrb r0, [r1]; {vd}; cmp.w ip, #1; '
                  f'bne amp; movw r1, {lo(X20T)}; movt r1, {hi(X20T)}; ldr.w r0, [r1, r0, lsl #2]; bx lr; '
                  f'amp: sub.w ip, ip, #1; add.w ip, ip, ip, lsl #1; add r0, ip; movw r1, {lo(AMPT)}; '
                  f'movt r1, {hi(AMPT)}; ldr.w r0, [r1, r0, lsl #2]; bx lr')

# ---------------- hooks ----------------
hooks = []
EXP_SITES = {'Vrms': 0x42F46, 'Avg': 0x430A8, 'Vpp': 0x431C8, 'Vmax': 0x432F0, 'Vmin': 0x4341C,
             'Y1': 0x20020, 'Y2': 0x2013A, 'dY': 0x20248, 'trigger': 0x1F506}
for name, site in EXP_SITES.items():
    assert (ins(site).mnemonic, ins(site).op_str) == ('bl', f'#0x{I2D:x}')
    target = 0x67200 if name in ('Vrms', 'Avg', 'Vpp', 'Vmax', 'Vmin') else 0x67210
    hooks.append({'note': f'{name} exponent @0x{site:X}: bl i2d -> bl 0x{target:X}', 'addr': f'0x{site:X}',
                  'find': hx(stock_bytes(site, 4)), 'asm': f'bl #0x{target:x}'})
for site in (0x1FA88, 0x1FAD2, 0x1FB04, 0x1FB28):
    assert stock_bytes(site, 4) == bytes.fromhex('50f82730')
    hooks.append({'note': f'measurement unit @0x{site:X}: ldr.w r3,[r0,r7,lsl #2] -> bl meas_unit',
                  'addr': f'0x{site:X}', 'find': '50 f8 27 30', 'asm': 'bl #0x67280'})
assert stock_bytes(0x20B68, 4) == bytes.fromhex('50f82230')
hooks.append({'note': 'cursor unit @0x20B68: ldr.w r3,[r0,r2,lsl #2] -> bl cursor_unit', 'addr': '0x20B68',
              'find': '50 f8 22 30', 'asm': 'bl #0x672c0'})
for site, target, stockb in ((0x1F580, 0x67300, '0f f6 a8 61'), (0x1F5AA, 0x67340, '0f f6 88 61')):
    assert hx(stock_bytes(site, 4)) == stockb
    hooks.append({'note': f'trigger level format @0x{site:X}: addw r1,pc -> bl 0x{target:X}', 'addr': f'0x{site:X}',
                  'find': stockb, 'asm': f'bl #0x{target:x}'})
assert hx(stock_bytes(0x2C2F0, 4)) == '51 f8 20 00'
hooks.append({'note': 'CH1 probe label @0x2C2F0 -> bl probe_label1', 'addr': '0x2C2F0', 'find': '51 f8 20 00',
              'asm': 'bl #0x67380'})
hooks.append({'note': 'CH2 probe label @0x2C4B2: movt r1,#5; ldr r0,[r1,r0] -> bl probe_label2; nop',
              'addr': '0x2C4B2', 'find': hx(stock_bytes(0x2C4B2, 6)), 'asm': 'bl #0x673b0; nop'})
for site, target in ((0x2C32A, 0x673E0), (0x2C4EC, 0x67440)):
    assert hx(stock_bytes(site, 4)) == '51 f8 20 00', hx(stock_bytes(site, 4))
    hooks.append({'note': f'V/div label @0x{site:X} -> bl 0x{target:X}', 'addr': f'0x{site:X}',
                  'find': '51 f8 20 00', 'asm': f'bl #0x{target:x}'})

patches = hooks + [{'note': 'probe-ext data @0x67000: exponents, label/unit pointer tables, strings',
                    'addr': f'0x{DATA:X}', 'cave': True, 'replace': hx(data)}]
for addr, (name, note, asm) in sorted(CODE.items()):
    patches.append({'note': f'{name} @0x{addr:X}: {note}', 'addr': f'0x{addr:X}', 'cave': True, 'asm': asm})

module = {
    'name': 'probe-ext',
    'description': 'Wishes 7 and 8: per-channel display modes x20 and current clamps 100/10/1 mV/A (amps), in RAM '
                   '0x2000FF18 (CH1) / 0x2000FF19 (CH2), lost at power-off; the stock probe field S+0x106 is never '
                   'written. Scaling: every probe exponent (measurements, cursors, trigger level) becomes stock '
                   'exponent - stock probe + ours (log10(20); 1, 2, 3), V unit strings become A in clamp modes, '
                   'channel plates show our probe and V/div labels. Mode 0 is stock. Map: tests/test_probe_map.py.',
    'patches': patches,
}
json.dump(module, open('firmware/modules/probe-ext.json', 'w', encoding='utf-8'), indent=2)
open('firmware/modules/probe-ext.json', 'a').write('\n')
print(len(patches), 'patches; data ends at', hex(DATA + len(data)))
