# Findings (append-only, dated)

Addresses are MCU addresses (file offset + 0x11000). Stock V2.7.0.7, CRC32 B43E8C2D.

## 2026-11-30 — reference mods: byte overlap

- UA 1.6 `.bps`: 62,480 B in 240 runs. giray 1.4.1 `+en`: 2,848 B in 159 runs.
  Overlap: 89 runs, 2,632 B (menu code and the dead CJK glyph area). UA puts
  Cyrillic there, giray puts code (0x66000 stream, 0x66400 REL).
- Community v1.0.0.0 `.bin` vs stock: 14,435 B in 417 runs, mostly
  0x5CDB4..0x62CF8 (same CJK area). New strings include `FNMOD03`,
  `MOD Firmware:`, `Step: kHz`.
- Result: the three mods cannot be stacked. One base, own code.

## 2026-11-30 — config save 0x31DF0 (emulated)

- 0x31DF0(0x55) reads 712 RAM bytes, then calls the ROM flash API
  0x11000470, 0x11000400, 0x110004C0, 0x11000400. No more struct reads
  after the first ROM call.
- Saved fields (struct 0x20000198): +0x0..+0xD, +0x18, +0x20..+0x2C, +0x2F,
  +0x45..+0x48, +0x4A, +0xF4..+0xFF, +0x106, +0x10A..+0x112,
  **+0x138..+0x3B9 (642 B, calibration tables)**, +0x450..+0x451,
  +0x454..+0x459, +0xE28..+0xE2A, +0xE2C, +0xE2E..+0xE2F.
- Not saved: page +0xE33, DMM function +0x460. Stock does not remember the
  instrument or the DMM function (wish 4 would need new saved data).
- 0x31DF0 with a code other than 0x55 resets the struct to defaults
  (writes +0x0 etc.).

## 2026-11-30 — emulator on Windows

- unicorn 2.1.4 raises and handles an access violation inside `mem_map`.
  pytest's faulthandler prints it as fatal; disabled in `pytest.ini`.

## 2026-11-30 — keys, ticks, page changes (stage 1)

- Key scan 0x44ED0: per-key counter at 0x20003425 (22 B, not initialised by
  code, zero at boot), 10 ms per scan. Held 0x46 scans -> long id (fires
  while held, suppresses the short); released after 2..0x45 scans -> short id.
  So the press that switches the device on may arrive as a short power event
  (id 14) if released within ~0.7 s of the scan start. Stock id 14 = `bx lr`,
  so stock never showed it. power-back ignores it for 2000 ms.
- Long id 32 (power) = 0x14E60: `movs r0,#0x55; bl 0x31DF0` (save + off).
- Free type-1 event ids: 14 (power short, `bx lr`), 16, 17, 18 (`bx lr`
  stubs). REL uses 16, DDS long uses 17.
- FreeRTOS xTickCount = 0x20003808 (xTaskIncrementTick 0x517C4); SysTick
  reload = SystemCoreClock/1000 - 1 (0x4F680): 1 ms per tick.
- Page changes: 0x472D0 scope (page 2), 0x49924 DMM (1), 0x49880 generator
  (3); only the DDS handler branches to them, plus touch tables 0x5541C
  (0x470D9 open main menu), 0x5545C/0x55460 (menu popup generator/DMM),
  0x555CC (0x472D1). 0x48E14 (table 0x55638) also sets page 2; it is in the
  picture-viewer handler group (+0x3EA index), not the DMM Back.
- Scope panels: byte +0xE34 (Menu toggles 0/1, Measure 0/5, ...); every panel
  key closes with `+0xE34 = 0; b.w 0x4BEB8`.
- REL RAM bytes +0x463, +0x471, +0x472, +0xE44: no stock access (also no
  wider str/strh/strd covering them; the two `[.., #0x460]` hits are
  peripheral registers 0x400A0490).

## 2026-11-30 — knobs, multimeter functions, generator (stage 2)

- Four encoders (ISR 0x1A53C, byte 0x20003424): 23/24 Function (cursor
  positions +0x10A..+0x110), 25/26 Trigger = large knob (+0x18, accel
  +0x3C3), 27/28 Horizontal (0x30A20: timebase +0x01, 0..30), 29/30 Vertical
  (0x40E10 +-1). Key-test counters: 24, 26, 27, 29 count up (taken as
  clockwise, to confirm on the device). All knob handlers act only on pages
  2 and 5. Vertical press = event 10 (raw 3; opens panel 3 on the scope).
- DMM functions: icons Auto, V, Ohm, continuity, diode, capacitance, mA, A =
  +0x460 0..7. Touch handler 0x473C4: index = touch X / 58 (0x2000326E);
  same index -> 0x2CAA0 (secondary); else 0x47412: +0x460 = idx, DMM chip
  cmd 0x500 + table 0x5565F[idx], +0x46A = 1, b.w 0x14184. Ignored when
  +0xE24 > 1 (and +0xE24 is set to 0 first).
- Generator (page 3): +0x450 output (cmd 0x16), +0x451 waveform (0 Sine,
  1 Square, 2 Ramp, 3 DC, 4 Noise, 5 Half, 6 Full, 7 POS stair, 8 NEG stair),
  +0x454 frequency Hz u32, +0x458 duty 0..99 (arrows 0x48B90/0x48C40, cmd
  0x14), +0x459 amplitude 1..30 = 0.1..3.0 V (arrows 0x48A00/0x48AA0, cmd
  0x15), +0x45C keypad buffer, +0xE34 keypad panel. All of +0x450..+0x459
  are saved fields. Keypad commit 0x47CDA: clamp 2 MHz (non-sine) / 10 MHz,
  store +0x454, cmd 0x10. Commands go as one byte to the sync queue
  [0x20003250] (stock checks [0x2000324C] != 0 first).
- Generator rows (draw 0x28A10, widget 0x1E at 0,124 480x145): frequency row
  hidden for DC and Noise; duty row only for Square. Text draw:
  0x1984C(x, y, w, h; [sp] str, [sp+4] font, [sp+8] colour, [sp+12] 1),
  coordinates relative to the widget; 16 px font 0x200010A4.
- Free RAM byte +0x473 (0x2000060B): no stock access (+0x474 is a word).
- **keystone gotcha 2:** cbz/cbnz to a label beyond 126 B is silently
  encoded with a wrapped (wrong) target; the capstone round-trip does not
  catch it. build.py now checks every label target.

## 2026-11-30 — config backup over USB CDC (cfg-dump)

- Stock parser 0x44422 (display/USB task 0x44170, frame 0x50 B): reply
  buffer [sp+0xC] (64 B), length in r0, r8 = 0, then 0x447B6 (sets r5, r6,
  lr, ip) -> 0x4489C copies the reply into the TX ring. Unknown command:
  0x444D2 writes "ERR" (word 0x00525245) and r0 = 3. Task state that must
  survive: r4 = 0x20002FED, sb = 0x20002D54, sl = 0x20003425, fp.
- cfg-dump hooks 0x444D2 (`b.w 0x66B00`): `CFG?NN` -> `CFG,NN,<32 hex>,<sum8>`
  (42 B), 256 chunks of 16 B from flash 0x11000. Everything else -> stock ERR.
  Verified in the emulator against stock ERR, register survival, no flash
  writes, RAM writes only in the task's reply buffer.
- flash_guard/build: patches may be marked `reads_config` (references to the
  config block allowed in that range only; 0x31DF0 and the ROM API never).
- Scope of the backup (2026-11-30): the block holds what 0x31DF0 saves.
  That +0x138..+0x3B9 is scope calibration is giray's inference, not
  verified. The DMM chip reports its own states incl. "CAL"/"PAS"/"Er1"
  (token table 0x5A3C4), so the DMM calibration most likely lives in the DMM
  chip or its own memory and is NOT in this backup. Open question.

## 2026-12-02 — device log (owner's unit)

- Unit runs V2.7.0.7 (Set -> Regarding). Front panel: knobs Intensity (upper,
  = manual's "Function"), Vertical, Horizontal, large Trigger (blue ring,
  lower right) — as mapped from the firmware.
- **Recovery confirmed:** power off, hold large knob + short power -> USB
  drive E: with `Screenshot file`, `Upgrade file`. Copied stock
  2D15P_V2.7.0.7_260826.bin (CRC32 B43E8C2D, not read-only), ejected,
  power-cycled -> "Firmware update, please wait... upgrade version:V2.7.0.7"
  -> boots, About shows V2.7.0.7. Write path through recovery works.
- Flashed backup-only image (stock + cfg-dump, CRC32 159F6416) via USB
  Sharing -> boots, behaves as stock, About V2.7.0.7. Normal upgrade path OK.
- CDC port on Windows: COM8, `USB\VID_0416&PID_50A1` ("USB Serial Device",
  built-in driver). pyserial list_ports did not list it from Git Bash; use
  --port COM8.
- **Backup taken:** tools/host/cfg_dump.py --port COM8 twice -> identical,
  4096 B, CRC32 CF8B2431, SHA-256 849794e9...a9ed, magic 0x55. Data in the
  first 0x400 B (the 1 KB save buffer), rest 0xFF. Files in
  backup/ (in git since 2026-12-02).
- Full mod flashed (CRC32 28326673): boots into the DMM, "< Back" drawn
  (giray boot-draw fix works). Large knob on the DMM page: clockwise ->
  next icon to the right, stops at Auto and A. **Event 26 = clockwise
  confirmed** for the large knob. AC/DC (DMM secondary) is on the
  Intensity knob press in stock (event 19 -> 0x2CAA0, per giray).
- Large knob press = event 20 (raw 2, 0x2CCA8): on the scope it toggles
  trigger level <-> delay (confirmed on the device). Owner asked for AC/DC
  on it in the DMM: knobs now sends event 20 on page 1 to 0x2CAA0 (the stock
  Intensity-press handler, event 19). Events 11/12 set +0xA (CH1/CH2 keys).
- Stage4 image (CRC32 7E5B44F0) flashed: large knob press on the DMM = AC/DC
  (as Intensity), scope press still trigger level/delay. OK on the device.
- DDS key on the device: short DMM->scope, scope->DMM, generator->DMM; long
  DMM->generator, scope->generator, generator->scope; no second action on
  release after a long press. All OK (dds-key confirmed).
- Power short = Back on the device: DMM->scope, generator->scope, scope menu
  and panels (Menu, Meas/Trigger) close, scope without panels: nothing;
  power-on press (tried 2-3 times) does not leave the DMM; Back works a few
  seconds after boot; long press still powers off. All OK (power-back).
- REL on the device (Ohm, shorted probes): long Run -> REL marker, ~0.00;
  open -> OL with REL kept; short Run = HOLD; long Run again clears REL;
  function change clears REL. All OK (rel).
- Generator on the device (stage4): "Step:" drawn over the frequency box ->
  **0x1984C takes absolute screen coordinates**, not widget-relative.
  Vertical press did nothing: event 10 is the **Display** key (opens Display
  on the scope). Scope check: Vertical press = nothing (event 22, raw 15),
  Horizontal press = timebase 100/50 ms toggle (event 21, raw 11, 0x2CCFC).
  Fixed: step on event 22, Display stays stock, text at (320,248) 150x18.
- Stage5 image (CRC32 F2304F41) on the device: "Step:" under the rows, not
  overlapping (Sine and Square); Vertical press cycles the step; Vertical,
  Horizontal and the large knob clockwise increase frequency, amplitude and
  duty (**events 29, 27, 26 = clockwise confirmed**); keypad open -> knobs
  idle; DC/Noise no step; Display stays stock. All OK (knobs, generator).
- Backup with the full mod (after the device tests): CRC32 02727133. Diff vs
  the first backup (backup-only image): 3 bytes. 0x003 0x0B -> 0x15 = struct
  +0x01 timebase (owner pressed Horizontal: 100 ms); 0x010..0x011
  5E 77 -> 7B 7A, unknown 16-bit field (not a plain CRC16-CCITT over a
  contiguous range; maybe a counter). All other data bytes identical,
  calibration-like tables included. Mod did not change saved data beyond
  normal settings.

## 2026-12-02 — boot splash (owner asked to remove it)

- Video (4 fps): 0-2 s dark; ~2-4.5 s "FNIRSi" logo with an animated
  sparkle; ~4.5-7.3 s the logo with a changed last letter; ~7.3 s key LEDs
  on and the DMM page.
- APP side: main clears the whole screen with a DMA2D register-to-memory
  fill (0x33CB0..0x33CEA, 480x272, colour) — no logo image blit found; no
  widget for a logo; no call with a 1000..5000 constant (no ms-style splash
  delay); vTaskDelay-like 0x4FA88/0x4FABC never called with a constant
  >= 100 (0x4F9F4 is a fixed 10-tick loop delay). "fnirsi.cn" is not a
  string (the About logo+URL is a bitmap).
- Most likely: the logo and its animation come from the recovery
  bootloader (not in the upgrade image), and the screen keeps its last
  frame while the APP initialises the hardware. Not proven (the bootloader
  is not available to us). Removing it would need the bootloader -> out of
  scope; APP init time has no explicit delay to cut.

## 2026-12-02 — boot splash, deeper (owner: it is animated, find the frames)

- Owner did not decide to keep the splash; the animation has many frames
  (sparkle runs along the "i", then the last letter changes).
- Upgrade file: no GIF/JPEG/PNG/BMP/RIFF/gzip signatures, no "logo"/"boot"
  strings, no LVGL image descriptors. The 0x00/0xFF-heavy region (file
  0x60000..0x68000) is 1-bpp CJK glyphs, not images. The only RGB565 data
  are small tables near 0x5567C (icons). About page draws its graphics with
  inline pixel code. File paths in the APP: only Upgrade/FPGA.bin and the
  screenshot folders — no splash file is opened.
- SWM341 peripheral map (swm341-pac 0.2.0 lib.rs): LCD 0x40002000, JPEG
  0x4000B000, DMA2D 0x4000C000, SFC 0x4004A800, SDRAMC 0x88000000.
  The APP never touches the JPEG decoder. LCD regs: init in 0x32508
  (0x3324E) and the LCD IRQ 0x3009C, which only clears the flag and restarts
  the refresh of the same buffer (no frame switching). DMA2D: init fill
  (0x33CEA), widget blit 0x3FAD8, FPGA-key message 0x313C4, ISR 0x14148.
- main 0x3FD24 = clock setup, then 0x32508 (never returns): LCD init, then
  full-screen fill. So no APP code draws an animation; the APP most likely
  starts only at ~7 s, after the animation.
- Conclusion: the frames are outside the upgrade image — in the bootloader
  (internal flash 0..0x11000) or in the external SPI flash (FAT volume P:/
  ~13 MB; the rest of the chip may hold hidden resources). Next: list hidden
  files on the USB Sharing disk; watch the screen in recovery mode.
- USB Sharing disk (read-only check): "Synwit USB Mass Storage", disk 13 MB
  (0xD00000), one FAT volume. Files: screenshots (bmp + hidden "Screenshot
  simple file" bin), empty Upgrade folder, Windows System Volume Information.
  Raw read of the volume: free space holds only the deleted upgrade file
  (stock image at volume 0xCCA00) and deleted screenshots; no JPEG/GIF/PNG,
  no frames. The APP has no constants pointing past 13 MB of the external
  flash (the 0xCC0123-like hits are x/y pairs).
- **Owner decision 2026-12-02: keep the splash.** Removing it needs a new
  write to the bootloader or to the hidden external flash; not worth the risk.

## 2026-12-02 — UA 1.6 battery percentage (for module battery-pct)

- Curve (UA 1.6 @0x6C620, extracted by tools/ua_curve.py -> firmware/modules/data/battery_curve.json):
  mV 4160, 4020, 3950, 3910, 3880, 3850, 3820, 3780, 3740, 3710, 3680 for 100..0 % (10 % steps),
  linear interpolation between points; >= 4160 -> 100, < 3680 -> 0.
- UA converts its averaged ADC word to mV as raw * 6600 / 65520 (rounded: +0x7FF8). The averaged
  value lives at 0x2000FFF0 (low 16 bits; high 16 = marker 0xB7A5); without the marker UA falls
  back to stock +0xE31.
- Smoothing state at 0x2000FFE4: +0 last-change tick, +4 follow-window start, +8 shown % | 0xA5C3<<16.
  Rules: 60 s (0xEA60) after the window start shown = real; then shown never rises and drops by 1
  when the real value is lower and 15000 ms passed (3000 ms if 5 or more behind). Red (0xF800) < 20 %.
- UA keeps its state in RAM above the initial main stack top 0x2000FB30 (0x2000FFE4..0x2000FFF3).

## 2026-12-02 — continuity beep, diode reading, '.OL' (for module dmm-diode)

- Buzzer: block 0x40046890. Start = duty -> +0x10, clear bit 1 of +0xC, +4 = 2, clear bit 1 of +0,
  +8 = 0 (running); +8 = 1 stops. The display/key task (0x451E2) counts byte 0x2000341C while
  running and stops at 0x15 (21 loop passes). Key beeps use volume S+0xE2A as duty; continuity uses
  0xC8 and ignores volume.
- Continuity beep: IRQ38 0x1A3F0 (shared with touch), GPIO 0x40041800 bit 9 (DMM chip comparator,
  inferred), pages 1-2, S+0x460 in {0,3} -> start + counter 0. Not gated by HOLD/OL.
- Diode reading: S+0x464 float, S+0x46C = prefix (0 mV, 1 V, from packet byte 7 bit 0 at 0x43DB4);
  overload = token S+0x469 = 2 with the reading forced to 20.0 (0x43B5E). The packet task returns
  early while HOLD is on (0x43A1C). Single exit of the per-packet path: 0x43E88 'bl 0x142C8'.
- '.OL': only at 0x7B253, only reached through token table 0x5A3C4 slot 2 (users 0x269FA big
  reading, 0x286A8 small widget). Drawn alignment of 'OL' to check on the device.

## 2026-12-02 — stock battery measurement and icon (for module battery-pct)

- 0x14B30 runs once a second (from 0x46218): ADC0 start [0x40049004] |= 1, poll [0x40049010] bit 0,
  data [0x40049014] & 0xFFF; V = raw * 3.3 / 4095 * 2. Coarse level S+0xE31 (100/90/../15/5 from
  thresholds 4.06/3.98/3.92/3.87/3.82/3.79/3.77/3.74/3.68 V, falling only; min kept at 0x2000018A).
  Level 5 (<= 3.68 V) -> low-battery popup (widget 0x25) and 0x31DF0(0x55) power-off after ~10 s.
  The first 5 calls after reset skip the ADC (S+0xE30 < 5).
- Charging: S+0xE32 bit 7, set by GPIO IRQ 0x1A3F0 (status [0x4004181C] bit 15; it disables the IRQ
  at [0x40041814] bit 15). 0x14B30 skips the ADC while it is set; the icon draw function clears bit 7
  and re-enables the IRQ.
- Icon = widget 15 (440,15 28x14, fn 0x26461; multimeter and generator) and widget 6 (457,10 16x9, fn
  0x2BB65; scope with S+0x30 == 0). Drawn with 0x2FB14 rounded rects (x, y, w, h, [sp] radius,
  [sp+4] border colour, [sp+8] fill colour, [sp+12]) and pixel stores into the clip struct 0x20000FE0.
- 12 px font object 0x20001044 ('100%' = 25 px). keystone needs KS_MODE_V8 for udiv.

## 2026-12-02 — probe-dependent scope readouts (for module probe-ext; map in tests/test_probe_map.py)

- Probe of channel ch = (S[0x106] >> 2*ch) & 3; V/div index = (S[0x2C] >> 4*ch) & 0xF.
- Every voltage readout scales by pow(10, e), e from i2d (0x5454E) of an integer:
  measurements Vrms/Avg/Vpp/Vmax/Vmin (task 0x4298C) e = probe, i2d at 0x42F46/0x430A8/0x431C8/0x432F0/
  0x4341C, channel shift at [sp,#0x38]; cursors Y1/Y2/dY e = probe + vdiv/3, i2d at 0x20020/0x2013A/
  0x20248; trigger level e = probe, i2d at 0x1F506 (channel S[4]). Units auto-scale by /1000 from index 8.
- Unit strings: measurements 0x5A538[idx] read by 'ldr.w r3,[r0,r7,lsl #2]' at 0x1FA88/0x1FAD2/0x1FB04/
  0x1FB28; cursors table 0x5A568 (movw at 0x20B58); trigger '%.2fmV'/'%.2fV' via addw at 0x1F580/0x1F5AA.
- Plates: CH1 0x2C1E0, CH2 0x2C3A0; probe label 0x5A240[probe], V/div 0x5A24C[probe*3+vdiv] (17 entries
  5mV..1000V; CH2 code does not mask with &3).
- No probe-dependent voltage comes from the FPGA (frequency and time readouts do not depend on the
  probe), so in clamp mode every voltage readout can be shown in amps; no '—' is needed.
- Vertical panel: draw 0x23018 (frame 2,0x1E 0x190x0xAE; Probe row y=0xAA); touch map builder 0x4D3F0
  (10-byte records at 0x2000326E+0xA+10n; ids 0x19/0x1A/0x1B = X1/X10/X100; catch-all id 0xFF last);
  dispatch 0x55418[id]; handlers 0x49C04/0x49C40/0x49C88. Other panels are up to 0xF1 high.
- Free RAM bytes (not saved, never addressed): S+0x113, S+0x3C4..0x3CF; probe-ext uses 0x2000FF18/19
  (our region above the main stack).

## 2026-12-02 — stage 6 on the device (CRC32 11E389D0)

- Flash via USB Sharing (copied by the PC, SHA-256 checked) -> boots into the multimeter.
- lang-en: top menu in 2 rows 'Horiz. Vertical Trigger Display Measure Cursor Math / X-Y Pictures
  Calibration USB Drive Key Test Settings'; About 'Version (mod 1.0)V2.7.0.7'.
- battery-pct: '100%' in yellow while on USB (charging).
- dmm-diode: open probes 'OL' without the dot; shorted probes beep continuously.
- dmm-stream + dmm-panel: Connected (COM8), Resistance / 'OL MΩ', scale, MIN/MAX/AVG, chart and CSV
  recording work. The needle was invisible: an SVG glow filter on a vertical line (zero-width bbox)
  -> filterUnits="userSpaceOnUse"; labels moved outside the ticks. The device sends a line every
  loop pass (~100 lines/s, CSV ~1000 rows per 10 s, mostly repeated values).
- dmm-panel after fixes: needle moves, big centred reading with the unit below, recording of changes
  only — owner: OK.
- probe-ext on the device: Vertical panel 'Probe: 1X 10X 100X 20X' + 'Clamp' row; 20X highlights at
  once; C1 'X20 200V', Vrms/Vp-p 333.33mV -> 6.67V; 10mV/A: '1KA', Vrms/Vp-p 33.33A, trigger level
  '-66.67A'; 1X returns to 'X1 10V' and mV. Bug: '10mV/A' wrapped onto the V/div line of the plate
  (field 30 px) -> field widened to 46 px (centred), clamp labels in the 12 px font.
- probe-ext fix on the device: plate labels '100mV/A' / '10mV/A' fit (12 px font, 46 px field);
  10 mV/div -> '100mA' (100mV/A) and '1A' (10mV/A).
- dmm-remember: Ω chosen, power off/on -> multimeter opens in Ω and the chip measures Ω (DM corner
  0.16-0.17 Ω).
- Backup from dmm-panel (after fixes): 'ERRERR' at CFG?28 = a command split at the device's 256-byte
  command ring wrap; retried -> OK. backup/2D15P-config-20261202-145300.bin, CRC32 B4633041. cfg_dump.py
  hung on the endless reading stream (*IDN? waited for 64 non-DMM bytes) -> DTR off + deadline.
- Block bytes changed since the morning backup, mapped exactly (differential run of 0x31DF0):
  0x10 S+0x18, 0x11 S+0x2C, 0x17 S+0x106 (0x10 = DMM function V in bits 4-6), 0x18 S+0x45,
  0x1C9 S+0x458 / 0x1CC-0x1CE S+0x454.. (generator), 0x1E5-0x1EB S+0x21..0x27 (scope). Nothing in the
  calibration tables S+0x138..0x3B9.
- Regression on stage 6 (06A37136): DDS, Back, knobs (DMM function, AC/DC press, generator), REL — OK.
  Stage 6 confirmed on the device.

## 2026-12-03 — big DMM reading draw (for module dmm-danger, issue #2)

- Widget 16 (table entry 0x59E2C, 10,45 460x97) draw fn 0x269E4. One colour r6 = 0xFFFF goes in [sp+8]
  to 0x1984C for three texts: reading (0x36,0x28) at 0x26A66 (token string 0x5A3C4[S+0x469 - 1] or
  '%.*f' of S+0x464 with S+0x468 decimals; font 0x20001194), frequency '%d Hz' of S+0x46E (0x190,0x2D,
  16 px) at 0x26AC2, unit 0x5A3E8[S+0x46C] (0x190,0x6F; font 0x20001164) at 0x26AF0 (args by
  'stm.w sp,{r0,r1,r6}' at 0x26AE0). All three reuse the same [sp+8] slot.
- Frequency shown when S+0x46A == 2 and (S+0x460 == 1, or S+0x460 == 0 with S+0x462 == 1).
- 0x142C8 (after each packet) maps the user function S+0x460 to the chip function S+0x461 (1 DCV,
  2 ACV, 3 RES, 4 CONT, 5 DIODE, 7 CAP, 8/9 DC/AC mA, 10/11 DC/AC A, 16 AUTO) and the unit S+0x46C
  (0 mV, 1 V, 2..4 Ohm/k/M, 9..12 nF..F, 13..15 uA/mA/A). V: S+0x461 = S+0x46A == 1 ? DCV : ACV
  (0x14322). Auto: S+0x462 = detected kind (1 voltage; 0x14ADE: S+0x46A 2 -> ACV, 1 -> DCV).
- Unit table 0x5A3E8: mV V Ohm kOhm MOhm nH uH mH H nF uF mF F uA mA A degC degF Hz kHz. Token
  table 0x5A3C4: 1 AUTO, 2 .OL, 3 ' ', 4 CAL, 5 PAS, 6..9 Er1 Er2 Er3 ErC.
- HOLD: the packet task skips whole packets while S+0x470 != 0 (0x43A1C), so no live reading
  exists in RAM during HOLD. Owner decision 2026-12-03: the red colour follows the shown (held)
  reading; the limit is written in the README.

## 2026-12-03 — stage 7 on the device (CRC32 EBBED6D7)

- Image firmware/work/stage7/2D15P_V2.7.0.7_260826.bin, 1203945 B, CRC32 EBBED6D7, SHA-256
  63d1fb05...c9f077, HEAD 754b61b (branch issue-2-dmm-danger, clean). Copied by the PC to
  'E:/Upgrade file' (SHA-256 checked), ejected, power-cycled -> boots into the multimeter.
- dmm-danger: AC 0.0435 V white; mains 229.2 V AC red (reading and 'V'), '50 Hz' white;
  DC 15.019 V white; DC 60.94 V red (reading and 'V'). MIN/MAX, title, HOLD key label: stock.
  Issue #2 confirmed on the device.

## 2026-12-03 — line function and the widget clip (for the high-voltage icon of dmm-danger)

- 0x2E818(x0, y0, x1, y1, [sp] colour): Bresenham line, both ends included. It clips every pixel to
  the struct at 0x20000FE0 (u32 x, y, w, h; +0x10 buffer pointer) and stores RGB565 at
  buf[(y - cy) * w + (x - cx)]. 0x2FB14 (rounded rect) draws its border with it. In the emulator a
  real buffer in RAM + the struct are enough to render a widget.
- Widget 16 draw 0x269E4 ends 'add sp, #0x1c; pop {r4-r7, pc}' at 0x26AF4 (after the unit text, the
  call at 0x26AF0 belongs to rel): a hook here draws over the fresh widget background.
- Power key on the scope: the scope without a panel (S+0xE34 == 0) now goes to the multimeter by the
  stock entry 0x49924 (as dds_short on page 2).

## 2026-12-03 — stage 8 on the device (CRC32 9F2B5B50)

- Image firmware/work/stage8/2D15P_V2.7.0.7_260826.bin, 1203945 B, CRC32 9F2B5B50, SHA-256
  83526bc8...4763f4ec, HEAD 2d26019 (branch danger-icon-power-dmm, clean). Copied by the PC to
  'E:/Upgrade file' (SHA-256 checked), ejected, power-cycled -> boots into the multimeter.
- High-voltage icon: -60.96 V DC and 229.0 V AC -> red reading and 'V', the yellow triangle with the
  bolt left of the reading, no artefacts; '50 Hz' white. Probes out -> white reading, icon gone.
- Power key: multimeter -> scope; scope without a panel -> multimeter; scope with Menu open -> Menu
  closes, the scope stays. Stage 8 confirmed on the device.
