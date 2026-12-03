# Danger icon and power → multimeter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task
> (project rule: implementation is not delegated to subagents). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A yellow high-voltage triangle next to the red multimeter reading, and a short power press on the scope
main screen goes to the multimeter.

**Architecture:** Both are patches in existing JSON modules, built by `tools/build.py` and tested in the unicorn
emulator (`tools/fwemu.py`). The icon is a table of horizontal runs from ASCII art, drawn by the stock line function
0x2E818 from a hook at the end of the widget 16 draw (0x26AF4). The power key change is one more branch in the
`power_back` cave.

**Tech Stack:** Python 3 + pytest, keystone/capstone, unicorn.

**Spec:** [docs/superpowers/specs/2026-12-03-danger-icon-power-dmm-design.md](../specs/2026-12-03-danger-icon-power-dmm-design.md)

## Global Constraints

- No flash writes; no writes to fields that 0x31DF0 saves (`saved_writes(emu, saved_fields(stock)) == []`).
- Image length unchanged; patches only on stock CRC32 `B43E8C2D`; caves inside the build's `CAVE`.
- No IT blocks in caves; `cbz/cbnz` only for targets < 126 B ahead.
- Commits in English, no AI attribution; `fw-self-review` before each commit.

## Review Focus

- Icon over 'REL' (12,46): the icon must not cover the REL text — icon top y = 79, REL text is above (test: no icon
  pixel at y < 79).
- Icon leaves no pixels outside its 31×28 box (test: render compares the whole widget buffer).
- State 0 in a non-voltage function → no icon (test: draw with func = Ohm after red).
- Scope with a panel open still closes the panel, not the page (existing test kept).
- Power press in the first 2000 ms on the scope does nothing (test added).

---

### Task 1: power key on the scope main screen → multimeter

**Files:**
- Modify: `firmware/modules/power-back.json` (cave asm and description)
- Test: `tests/test_power_back.py`
- Docs: `README.md`, `README.uk.md` (power key line)

**Interfaces:** consumes the stock multimeter entry 0x49924 (the same target as `dds_short` on page 2).

- [ ] **Step 1: failing test.** Add `ENTER_DMM = 0x49924`, stub it in `press()`. Replace
  `test_scope_without_panel_does_nothing` with
  `test_scope_without_panel_goes_to_multimeter`: `press(image, 2, panel=0)[:2] == ([ENTER_DMM], None)`.
  Add `test_scope_ignored_right_after_boot`: `press(image, 2, panel=0, ticks=1999)[:2] == ([], None)`.
- [ ] **Step 2:** `tools/.venv/Scripts/python -m pytest tests/test_power_back.py` → the new test FAILS (`[]`).
- [ ] **Step 3:** in the cave, page 2 with `+0xE34 == 0` → `b.w #0x49924`; panel open → as now. Update the
  description ("scope without a panel -> multimeter").
- [ ] **Step 4:** test file passes; `tests/test_all_modules.py` passes.
- [ ] **Step 5:** README en/uk, commit `power-back: short power on the scope main screen -> multimeter`.

### Task 2: danger icon

**Files:**
- Create: `tools/gen_danger_icon.py` (ASCII art → runs → rewrites the `icon` patches in `dmm-danger.json`)
- Modify: `firmware/modules/dmm-danger.json` (3 new patches, description)
- Test: `tests/test_dmm_danger.py`
- Docs: `README.md`, `README.uk.md`, `notes/findings.md` (0x2E818 line function, clip struct)

**Interfaces:**
- `tools/gen_danger_icon.py`: `ICON_X, ICON_Y = 14, 79`; `ART` (28 strings × 31 chars: `.` none, `Y` 0xFFE0,
  `B` 0x0000); `runs() -> list[tuple[x0, y, x1, colour]]` (absolute screen coords, non-overlapping);
  `main()` replaces patches whose note starts with `icon` in `dmm-danger.json` (`json.dump(indent=2,
  ensure_ascii=False)` + `\n`, the file round-trips byte-exact).
- Patches: hook `@0x26AF4` find `07 b0 f0 bd` asm `b.w #0x67b00`; `icon_draw @0x67B00` cave asm; `icon runs
  @0x67B40` cave `replace` = 6-byte entries `x0, y, x1, y, colour u16 LE`, terminated by `x0 = 0xFF`.
- `icon_draw`: if byte 0x2000FF1A != 0, for each entry: `[sp] = colour; bl 0x2E818(x0, y0, x1, y1)`;
  then `add sp, #0x1c; pop {r4, r5, r6, r7, pc}` (stock tail). r4/r5 are free here (the function pops them).
- Line function 0x2E818(x0, y0, x1, y1, [sp] colour): Bresenham, clipped to the struct at 0x20000FE0
  (x, y, w, h, buffer ptr +0x10); pixel = RGB565 at `buf[(y - cy) * w + (x - cx)]`.

- [ ] **Step 1: failing tests** in `tests/test_dmm_danger.py` (`Meter` gets a real clip struct: 10,45 460×97,
  buffer at 0x20020000 zeroed; 0x2E818 is NOT stubbed; `max_insns` raised as needed):
  - `test_icon_matches_the_art`: after a red draw (35 V AC) the buffer equals the art from
    `gen_danger_icon.ART` at (14,79), and all other pixels stay 0.
  - `test_no_icon_when_white`: 5 V DC → buffer all 0.
  - `test_icon_follows_hysteresis`: red at 30 V AC, then 29 V AC → icon; then 28 V AC → no icon.
  - `test_no_icon_in_other_functions`: red, then func = Ohm → no icon.
  - `test_icon_hook_replaces_the_stock_tail`: stock bytes at 0x26AF4 are `07 b0 f0 bd`; image branches into
    the cave.
  - existing `saved_writes` test covers the icon path (red draw included).
- [ ] **Step 2:** run, expect FAIL (no icon).
- [ ] **Step 3:** write `tools/gen_danger_icon.py`, run it, check `git diff firmware/modules/dmm-danger.json`
  shows only the new patches.
- [ ] **Step 4:** `python -m pytest` all green (`test_all_modules`, `test_flash_guard` included).
- [ ] **Step 5:** headless picture of the icon from the emulator buffer (`.temp/`) for the owner; README en/uk,
  findings; commit `dmm-danger: high-voltage icon next to the red reading`.

### Task 3: image, review, device

- [ ] Build `firmware/work/stage8/2D15P_V2.7.0.7_260826.bin` from all modules + `mod-stage8.bps`; CRC32, SHA-256.
- [ ] Read-only review of `master..HEAD` (subagent, explicit model/effort); fix findings.
- [ ] Flash only on the owner's word (skill `fw-flash-safety`); step-by-step check on the device; findings,
  flashing log, HANDOFF.
