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
