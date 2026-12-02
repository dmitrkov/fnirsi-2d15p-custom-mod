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
                 f'and r0, r0, #0xc; movt r1, #5; ldr r0, [r1, r0]; bx lr; '   # stock does not mask bits 4-7
                 f'ours: movw r1, {lo(PLAB - 4)}; movt r1, {hi(PLAB - 4)}; ldr.w r0, [r1, ip, lsl #2]; bx lr')
# CH2 stock index = (S[0x106] >> 2) * 3 + vdiv is not masked by the stock code: recompute it with & 3
# (module dmm-remember keeps the DMM function in bits 4-6 of S+0x106)
STOCK_INDEX = {0: 'ldr.w r0, [r1, r0, lsl #2]; bx lr',
               1: f'movw r0, {lo(S_PROBE)}; movt r0, {hi(S_PROBE)}; ldrb r0, [r0]; ubfx r0, r0, #2, #2; '
                  f'add.w r0, r0, r0, lsl #1; movw ip, {lo(S_VDIV)}; movt ip, {hi(S_VDIV)}; ldrb.w ip, [ip]; '
                  f'add.w r0, r0, ip, lsr #4; ldr.w r0, [r1, r0, lsl #2]; bx lr'}
for addr, name, ch in ((0x673E0, 'vdiv_label1', 0), (0x67880, 'vdiv_label2', 1)):
    vd = 'and r0, r0, #0xf' if ch == 0 else 'lsrs r0, r0, #4'
    CODE[addr] = (name, f'CH{ch + 1} V/div label: r1 = 0x5A24C, r0 = stock index -> r0',
                  f'movw ip, {lo(MODE + ch)}; movt ip, {hi(MODE + ch)}; ldrb.w ip, [ip]; cmp.w ip, #0; '
                  f'bne ours; {STOCK_INDEX[ch]}; '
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
for site, target in ((0x2C32A, 0x673E0), (0x2C4EC, 0x67880)):
    assert hx(stock_bytes(site, 4)) == '51 f8 20 00', hx(stock_bytes(site, 4))
    hooks.append({'note': f'V/div label @0x{site:X} -> bl 0x{target:X}', 'addr': f'0x{site:X}',
                  'find': '51 f8 20 00', 'asm': f'bl #0x{target:x}'})

# ---------------- Vertical panel: 'Probe: 1X 10X 100X 20X' + 'Clamp: 100mV/A 10mV/A 1mV/A' ----------------
sys.path.insert(0, 'tools')
import fw_font  # noqa: E402
TW = lambda s: fw_font.text_width(fw_font.load(STOCK)[14], s)   # noqa: E731  font 0x20001074
FONT14, B = 0x20001074, 0x2000326E
ROW_Y, CLAMP_Y = 0xAA, 0xCC
X100_X0 = 140                       # stock zone of 100X (x 140..181), from the stock touch map builder
x20 = X100_X0 + TW('100X') + 0x12   # same spacing rule as the stock buttons
buttons = [(0x91, 1, '20X', x20, ROW_Y)]
x = 68                              # = stock 1X x
for zid, mode, label in ((0x92, 2, '100mV/A'), (0x93, 3, '10mV/A'), (0x94, 4, '1mV/A')):
    buttons.append((zid, mode, label, x, CLAMP_Y))
    x += TW(label) + 0x12
assert x < 292                      # right column (BW / Coupling) starts at x = 0x124

P = 0x674A0                         # panel data: handler table, touch records, strings
HTAB, RECS, PSTR = P, P + 0x10, P + 0x38
H = {0x91: 0x677A0, 0x92: 0x677A4, 0x93: 0x677A8, 0x94: 0x677AC}
pdata = b''.join(struct.pack('<I', H[zid] | 1) for zid, *_ in buttons)
pdata += b''.join(struct.pack('<4HBB', bx, by, bx + TW(lb) + 0xB, by + 0x17, zid, 0)
                  for zid, _, lb, bx, by in buttons)
assert P + len(pdata) == PSTR
pstr = {}
for s in ('20X', 'Clamp:'):
    pstr[s] = P + len(pdata)
    pdata += s.encode() + b'\0'
assert P + len(pdata) <= 0x67500

CODE[0x67500] = ('probe_highlight', 'stock button highlight: S+0x106, or 0xFF (no stock button selected) when our '
                 'mode is set for channel r1',
                 f'movw r0, {lo(S_PROBE)}; movt r0, {hi(S_PROBE)}; ldrb r0, [r0]; movw r2, {lo(MODE)}; '
                 f'movt r2, {hi(MODE)}; ldrb r2, [r2, r1]; cmp r2, #0; beq done; movs r0, #0xff; done: bx lr')
CODE[0x67520] = ('panel_button', 'button r0 = x, r1 = y, r2 = w, r3 = text; sl = selected, fp = channel enabled; '
                 'as the stock buttons: rect + text (font 0x20001074) + strike when disabled',
                 f'push {{r4, r5, r6, r7, r8, lr}}; sub sp, #24; movw r4, {lo(S)}; movt r4, {hi(S)}; '
                 f'mov r5, r0; mov r6, r1; mov r7, r2; mov r8, r3; movw r0, #0xffff; cmp.w sl, #0; beq plain; '
                 f'ldrb.w r1, [r4, #0xe2b]; ldrb.w r2, [r4, #0xe35]; movw r3, #0xab30; movt r3, #7; '
                 f'add.w r3, r3, r1, lsl #2; ldrh.w r0, [r3, r2, lsl #1]; '
                 f'plain: str r0, [sp, #4]; movs r0, #2; str r0, [sp]; movs r0, #0; str r0, [sp, #8]; '
                 f'str r0, [sp, #12]; mov r0, r5; mov r1, r6; mov r2, r7; movs r3, #0x18; bl #0x2fb14; '
                 f'str.w r8, [sp]; movw r0, {lo(FONT14)}; movt r0, {hi(FONT14)}; str r0, [sp, #4]; '
                 f'movw r0, #0xffff; str r0, [sp, #8]; movs r0, #1; str r0, [sp, #12]; mov r0, r5; mov r1, r6; '
                 f'mov r2, r7; movs r3, #0x18; bl #0x1984c; cmp.w fp, #0; bne done; mov r0, r5; mov r1, r6; '
                 f'add.w r2, r5, r7; subs r2, #1; add.w r3, r6, #0x17; bl #0x2ebc8; '
                 f'done: add sp, #24; pop {{r4, r5, r6, r7, r8, pc}}')
CODE[0x675C0] = ('panel_disabled', 'exit for a disabled channel: the stock strike of Coupling, then our rows',
                 'bl #0x2ebc8; b #0x675d0')
draw = [f'movw r4, {lo(S)}', f'movt r4, {hi(S)}', 'ldrb.w r6, [r4, #0xe35]', f'movw r7, {lo(MODE)}',
        f'movt r7, {hi(MODE)}', 'ldrb r7, [r7, r6]', 'ldrb r0, [r4, #0xa]', 'adds r1, r6, #1', 'mov.w fp, #0',
        'tst r0, r1', 'beq en', 'mov.w fp, #1', 'en: nop']
for k, (zid, mode, label, bx, by) in enumerate(buttons):
    text = pstr['20X'] if label == '20X' else where[label]
    draw += [f'movs r0, #0', f'cmp r7, #{mode}', f'bne s{k}', 'movs r0, #1', f's{k}: mov sl, r0',
             f'movs r0, #{bx}', f'movs r1, #{by}', f'movs r2, #{TW(label) + 0xC}', f'movw r3, {lo(text)}',
             f'movt r3, {hi(text)}', 'bl #0x67520']
    if k == 0:                                           # 'Clamp:' label, as the stock 'Probe:' label
        draw += [f'movw r0, {lo(pstr["Clamp:"])}', f'movt r0, {hi(pstr["Clamp:"])}', 'str r0, [sp]',
                 f'movw r0, {lo(FONT14)}', f'movt r0, {hi(FONT14)}', 'str r0, [sp, #4]', 'movw r0, #0xffff',
                 'str r0, [sp, #8]', 'movs r0, #2', 'str r0, [sp, #12]', 'movs r0, #0xc',
                 f'movs r1, #{CLAMP_Y - 2}', 'movs r2, #46', 'movs r3, #0x1c', 'bl #0x1984c']
draw += ['add sp, #0x24', 'pop.w {r4, r5, r6, r7, r8, sb, sl, fp, pc}']
CODE[0x675D0] = ('panel_rows', 'draw 20X and the Clamp row, then return from 0x23018', '; '.join(draw))
CODE[0x67720] = ('touch_records', 'append our 4 zones (records 22..25) before the catch-all, return from 0x4D3F0',
                 f'movw r0, {lo(RECS)}; movt r0, {hi(RECS)}; movw r1, {lo(B + 0xA + 220)}; '
                 f'movt r1, {hi(B + 0xA + 220)}; movs r2, #10; copy: ldr r3, [r0], #4; str r3, [r1], #4; '
                 f'subs r2, #1; bne copy; add sp, #0x14; pop.w {{r4, r5, r6, r7, r8, sb, sl, fp, pc}}')
CODE[0x67760] = ('touch_dispatch', 'ids 0x91..0x94 -> our handlers, others -> stock table 0x55418',
                 f'sub.w r1, r0, #0x91; cmp r1, #4; blo ours; movw r1, #0x5418; b #0x4414c; '
                 f'ours: movw r0, {lo(HTAB)}; movt r0, {hi(HTAB)}; ldr.w r0, [r0, r1, lsl #2]; blx r0; '
                 f'b #0x44156')
for zid, addr in H.items():
    mode = dict((z, m) for z, m, *_ in buttons)[zid]
    CODE[addr] = (f'set_mode_{mode}', f'touch id 0x{zid:X}', f'movs r0, #{mode}; b #0x677b0')
CODE[0x677B0] = ('set_mode', 'r0 = mode for the panel channel S[0xE35] (if enabled); S+0x441 = 0xFF '
                 '(recompute measurements); redraw the channel plate',
                 f'movw ip, {lo(S)}; movt ip, {hi(S)}; ldrb.w r1, [ip, #0xe35]; ldrb.w r2, [ip, #0xa]; '
                 f'lsrs r2, r1; lsls r2, r2, #0x1f; beq done; movw r2, {lo(MODE)}; movt r2, {hi(MODE)}; '
                 f'strb r0, [r2, r1]; movs r2, #0xff; strb.w r2, [ip, #0x441]; adds r0, r1, #7; '
                 f'b #0x13c84; done: bx lr')
CODE[0x677F0] = ('clear_mode', 'stock 1X/10X/100X pressed: clear our mode of the panel channel (if set and enabled)',
                 f'movw ip, {lo(S)}; movt ip, {hi(S)}; ldrb.w r1, [ip, #0xe35]; ldrb.w r2, [ip, #0xa]; '
                 f'lsrs r2, r1; lsls r2, r2, #0x1f; beq done; movw r2, {lo(MODE)}; movt r2, {hi(MODE)}; '
                 f'ldrb r3, [r2, r1]; cmp r3, #0; beq done; movs r3, #0; strb r3, [r2, r1]; movs r3, #0xff; '
                 f'strb.w r3, [ip, #0x441]; adds r0, r1, #7; b #0x13c84; done: bx lr')
STOCK_PROBE_HANDLERS = {0x5547C: 0x49C04, 0x55480: 0x49C40, 0x55484: 0x49C88}
for k, (slot, fn) in enumerate(STOCK_PROBE_HANDLERS.items()):
    CODE[0x67830 + 0x10 * k] = (f'stock_probe_{k}', f'clear our mode, then the stock handler 0x{fn:X}',
                                f'push {{r4, lr}}; bl #0x677f0; pop.w {{r4, lr}}; b #0x{fn:x}')
    assert struct.unpack_from('<I', STOCK, slot - 0x11000)[0] == fn | 1
    hooks.append({'note': f'handler slot 0x{slot:X}: 0x{fn | 1:X} -> stock_probe_{k}', 'addr': f'0x{slot:X}',
                  'find': hx(struct.pack('<I', fn | 1)), 'replace': hx(struct.pack('<I', (0x67830 + 0x10 * k) | 1))})

# channel plates: the probe label field is widened symmetrically (text is centred, flag 1) and clamp labels
# use the 12 px font, so '100mV/A' (42 px) fits; stock X1/X10/X100 keep their centre (device 2026-12-02)
FONT12 = 0x20001044
for ch, (strd_at, x_at, w_at, addr) in enumerate(((0x2C2F6, 0x2C2FA, 0x2C300, 0x67940),
                                                   (0x2C4BA, 0x2C4BE, 0x2C4C4, 0x67980))):
    assert hx(stock_bytes(strd_at, 4)) == 'cd e9 00 08'          # strd r0, r8, [sp]
    assert hx(stock_bytes(x_at, 4)) == '4f f4 dd 70' and hx(stock_bytes(w_at, 2)) == '1e 22'
    CODE[addr] = (f'probe_label_font{ch + 1}', f'CH{ch + 1} probe label args: [sp] = text, [sp+4] = 12 px font in '
                  'clamp modes, else the stock font r8',
                  f'str r0, [sp]; movw ip, {lo(MODE + ch)}; movt ip, {hi(MODE + ch)}; ldrb.w ip, [ip]; '
                  f'cmp.w ip, #2; blo stock; movw ip, {lo(FONT12)}; movt ip, {hi(FONT12)}; str.w ip, [sp, #4]; '
                  f'bx lr; stock: str.w r8, [sp, #4]; bx lr')
    hooks += [
        {'note': f'CH{ch + 1} plate @0x{strd_at:X}: strd r0,r8,[sp] -> bl probe_label_font{ch + 1}',
         'addr': f'0x{strd_at:X}', 'find': 'cd e9 00 08', 'asm': f'bl #0x{addr:x}'},
        {'note': f'CH{ch + 1} plate probe label x 0x1BA -> 0x1B2', 'addr': f'0x{x_at:X}', 'find': '4f f4 dd 70',
         'asm': 'mov.w r0, #0x1b2'},
        {'note': f'CH{ch + 1} plate probe label w 0x1E -> 0x2E', 'addr': f'0x{w_at:X}', 'find': '1e 22',
         'replace': '2e 22'},
    ]

for site in (0x232E2, 0x233BE, 0x2349A):
    assert ins(site).mnemonic == 'ldrb.w' and ins(site).op_str.endswith('#0x106]')
    hooks.append({'note': f'panel highlight @0x{site:X}: ldrb.w r0,[S,#0x106] -> bl probe_highlight',
                  'addr': f'0x{site:X}', 'find': hx(stock_bytes(site, 4)), 'asm': 'bl #0x67500'})
hooks += [
    {'note': 'panel frame height 0xAE -> 0xD0 (one row more)', 'addr': '0x23038', 'find': 'ae 23', 'replace': 'd0 23'},
    {'note': 'panel exit (channel enabled) @0x236C2: itt ne; addne sp; popne -> beq stock strike path; b.w panel_rows',
     'addr': '0x236C2', 'find': '1c bf 09 b0 bd e8 f0 8f', 'asm': 'beq #0x236ca; b #0x675d0; nop'},
    {'note': 'panel exit (channel disabled) @0x236E6: add sp; pop; b.w 0x2EBC8 -> b.w panel_disabled',
     'addr': '0x236E6', 'find': '09 b0 bd e8 f0 4f 0b f0 6c ba', 'asm': 'b #0x675c0; nop; nop; nop'},
    {'note': 'touch map: 23 -> 27 records', 'addr': '0x4D404', 'find': '17 20', 'replace': '1b 20'},
    {'note': 'touch map catch-all y1 0xCB -> 0xED (taller panel)', 'addr': '0x4D820', 'find': 'cb 21',
     'replace': 'ed 21'},
    {'note': 'touch map end @0x4D828: add sp; pop -> b.w touch_records', 'addr': '0x4D828',
     'find': '05 b0 bd e8 f0 8f', 'asm': 'b #0x67720; nop'},
    {'note': 'touch dispatch @0x44148: movw r1,#0x5418 -> b.w touch_dispatch', 'addr': '0x44148',
     'find': '45 f2 18 41', 'asm': 'b #0x67760'},
]

patches = hooks + [{'note': 'probe-ext data @0x67000: exponents, label/unit pointer tables, strings',
                    'addr': f'0x{DATA:X}', 'cave': True, 'replace': hx(data)},
                   {'note': f'panel data @0x{P:X}: handler table (ids 0x91..0x94), touch records, strings',
                    'addr': f'0x{P:X}', 'cave': True, 'replace': hx(pdata)}]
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
