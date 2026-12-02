# SDD ledger — plan: docs/superpowers/plans/2026-12-02-remaining-features.md
Setup: Ruling: branch `stage6` in place instead of a worktree — firmware/stock and tools/.venv are untracked, a worktree would lack them — cost if wrong: none (branch isolates commits).
Pre-flight: T1->T5/T7/T10 CAVE range: consistent. T2->T3 line format: consistent (giray format). T3->T4 core API: consistent. T6->T7 curve json: consistent. T9->T10/T11 site constants: produced by research, consumed by name: consistent. T10->T11 probe_mult: consistent.
Task 1: complete (commits 933ecff..700e576, tests: tools/.venv/Scripts/python -m pytest -q → 177 passed in 3.36s)
Task 4: Ruling: dmm-core.js is a classic script (global DmmCore + module.exports for node), loaded with <script src> — owner was promised a page that opens by double-click; ES modules do not load from file:// — cost if wrong: none (node tests use require).
Task 2: Ruling: overload is streamed as the device token ('.OL' in stock); after dmm-diode the combined image must stream 'OL' (asserted in Task 5); parser in Task 3 accepts both — giray bytes unchanged — cost if wrong: none.
Task 2: complete (commits 700e576..d423f29, tests: tools/.venv/Scripts/python -m pytest -q → 186 passed in 3.39s)
Task 3: Ruling: tests are CommonJS dmm-core.test.js run as 'node --test tools/host/dmm-panel/dmm-core.test.js' (node 24 does not take a directory argument) and gaugeScale(value, prevMax) has no fn/unit parameters (the scale depends only on the number) — cost if wrong: none.
Task 3: complete (commits d423f29..c8da935, tests: node --test tools/host/dmm-panel/dmm-core.test.js → ℹ duration_ms 90.2871)
Task 4: Ruling: Step 6 (open via http server) replaced by double-click from disk (classic script) + node --check of the inline script; visual check is done by the owner (no browser here) — cost if wrong: a layout bug found later on the device step. Stats and chart reset on a function change; values are normalised to the base unit (mV->V) so auto-ranging does not reset them. Record falls back to an in-memory download when showSaveFilePicker is missing.
Task 4: complete (commits c8da935..33ceabe, tests: node --test tools/host/dmm-panel/dmm-core.test.js → ℹ duration_ms 79.8056)
Task 6: Ruling: curve unit is battery mV (UA converts ADC to mV), not raw ADC; Task 7 converts the stock battery measurement to mV — cost if wrong: Task 7 adds a conversion step.
Task 6: complete (commits 33ceabe..4439346, tests: tools/.venv/Scripts/python -m pytest -q → 188 passed in 3.32s)
Task 8: Ruling: only menu.0 is shortened ('Horiz.'); Pictures/USB Drive/Settings fit the 2-row menu in full (fw_font widths) — the menu layout and the 13 touch maps compute positions from text widths, so any labels that fit 2 rows stay touch-aligned — cost if wrong: touch zones off on the device step.
Task 8: Ruling: Settings keeps two language buttons, both read 'English' (removing a button needs UI code); either choice gives English — cost if wrong: cosmetic.
Task 8: Ruling: About shows 'Version (mod 1.0)' (mod_version in lang/en.json) so the owner can see the mod is flashed — cost if wrong: one string.
Task 8: Ruling: layout.json keeps giray's 59 'CN layout -> EN' entries, drops the 30 3-row entries and the default-language entries 0x31F66/0x37A7E (spec: no change to what the stock reset writes).
Task 8: complete (commits 4439346..c8dd537, tests: tools/.venv/Scripts/python -m pytest -q → 197 passed in 4.13s)
Task 5: Ruling: hook at the packet exit 0x43E88 (research), not in the drawing code; diode beep is gated on page 1 (continuity also allows page 2 — stock quirk not copied) — cost if wrong: none.
Task 5: complete (commits c8dd537..3679fa5, tests: tools/.venv/Scripts/python -m pytest -q → 222 passed in 4.34s)
Task 7: Ruling: keystone switched to KS_MODE_THUMB|KS_MODE_V8 for udiv (Cortex-M33 has it); all 9 existing modules verified byte-identical before/after — cost if wrong: none (capstone MCLASS check stays).
Task 7: Ruling: while charging the number is drawn yellow instead of a separate lightning glyph — the scope status bar has 26 px (widget 2 ends at x=452), only room for '100%'; fonts have no lightning glyph — cost if wrong: cosmetic, owner sees it on the device step.
Task 7: Ruling: the raw ADC value is also sampled in the charging branch (0x14BCC), so the percent follows the real value while charging; nothing is shown until the first sample (~5 s after boot) — cost if wrong: a higher number while charging (charging voltage).
Task 7: Ruling: state in RAM 0x2000FF00..0x2000FF11 (above the main stack top 0x2000FB30, never addressed by stock; UA 1.6 uses the same region) — cost if wrong: a crash would show on the device.
Task 7: complete (commits 3679fa5..d9b9e5e, tests: tools/.venv/Scripts/python -m pytest -q → 252 passed in 6.77s)
Task 9: complete (commits d9b9e5e..045c385, tests: tools/.venv/Scripts/python -m pytest -q → 268 passed in 9.36s)
Task 11: Ruling: done before Task 10 (the research for the panel came later); Task 11 tests set the mode bytes 0x2000FF18/19 directly; Task 10 adds the panel and handlers that write them — cost if wrong: none.
Task 11: Ruling: the plan's probe_mult(ch) interface is replaced by exponent veneers (stock exponent - stock probe + ours, as a double for pow(10, .)) because every stock readout already scales by pow(10, e) — same behaviour, fewer hooks.
Task 11: Ruling: no '—' anywhere: research shows no probe-dependent voltage comes from the FPGA (spec's fallback not needed). '***' (no value) is drawn by a path the module does not touch; checked on the device step.
Task 11: Ruling: generator kept in the repo as tools/gen_probe_ext.py (source of the module) — cost if wrong: none.
Task 11: complete (commits 045c385..8c742a2, tests: tools/.venv/Scripts/python -m pytest -q → 293 passed in 9.17s)
Task 10: Ruling: new module ram-init (boot hook 0x37A2A) zeroes 0x2000FF00..0x2000FF3F — RAM above the stack is not cleared by the C start-up, so battery and probe state would start random; found while designing the probe mode bytes — cost if wrong: none.
Task 10: Ruling: 20X is drawn after 100X ('1X 10X 100X 20X'), not between 10X and 100X as in the mockup — inserting would move the stock 100X button and its touch zone (two more hooks into stock layout code) — cost if wrong: owner may prefer the mockup order; can be changed later.
Task 10: Ruling: panel redraw after our button press mirrors stock (posts only the channel plate 7+ch); whether the panel highlight updates at once is a device check — cost if wrong: highlight appears after reopening the panel.
Task 10: Ruling: touch ids 0x91..0x94 via a dispatcher patch at 0x44148 (stock table ends at id 0x90); stock 1X/10X/100X slots wrapped to clear our mode first.
Task 10: complete (commits 8c742a2..c996f92, tests: tools/.venv/Scripts/python -m pytest -q → 318 passed in 10.58s)
Final review: self-review not used; fresh reviewer (sonnet, per the owner's rule for subagents) — 0 Critical, 5 Important, 7 Minor.
Final: fixed battery batt_draw SP 4 mod 8 at stock calls — test_stock_calls_get_an_8_byte_aligned_stack RED→GREEN, suite 319/319.
Final: fixed Recorder: a failed write no longer skips close (file lost) — 'recorder still closes the file after a failed write' RED→GREEN, node 18/18.
Final: fixed chart RangeError on >125k points (Math.min spread) — range() + 'range of many values...' RED→GREEN; frame() loop in try/finally.
Final: fixed double lost() overwriting the 'saved N rows' hint — guard + port nulled synchronously; Ruling: no DOM test harness for the page, verified by node --check and code reading — cost if wrong: hint text only.
Final: Ruling: clamp mode and '***' — stock shows '***' only for measurement items with unit index <= 7 (cmp r7,#7; bhi at 0x1FA42); voltage items (index >= 8) always print a number, and index <= 7 items are untouched by probe-ext — cost if wrong: a wrong unit on a no-value line, seen on the device step.
Final: minor (deferred): LineSplitter buffer has no cap for a non-device stream without newlines.
Final: minor (deferred): disconnect() ordering insurance (break the read loop when port is null).
Final: minor (deferred): highlight test for tab 1 with mixed modes (correct by code reading).
Final: minor (deferred): device checks — diode beep cadence vs. 21-tick buzzer stop, charge IRQ repeats while plugged, charging ADC sample, touch-record buffer capacity (27 records end below 0x2000341C), RAM above stack unused.
Extra (after plan): dmm-remember added on the owner's request 2026-12-02 (exception for S+0x106 bits 4-6, function only); Ruling: the DMM chip command is sent at boot from the settings init (queue exists, task not yet running) — cost if wrong: chip measures the default mode until a function is picked; device step 7 checks it.
Task 12: device steps done with the owner (all OK); docs updated.
