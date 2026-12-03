# FNIRSI 2D15P custom firmware mod

[Українська версія](README.uk.md)

An unofficial modification of the **FNIRSI 2D15P** firmware (oscilloscope, multimeter and signal
generator in one device). It works only with the stock firmware **V2.7.0.7**
(`2D15P_V2.7.0.7_260826.bin`, CRC32 `B43E8C2D`).

This project is not affiliated with FNIRSI. The repository does not contain FNIRSI firmware.
You build the modified image from your own copy of the stock file.

## Rules of the mod

- **No risk to calibration.** The mod adds no flash writes. It does not change the RAM fields that
  the stock firmware saves at power-off. There are two exceptions:
  - the generator settings +0x450..+0x459, changed only through the stock on-screen actions and limits;
  - bits 4-6 of the stock probe byte S+0x106, which keep the last multimeter function
    (module `dmm-remember`, see [Going back to the stock firmware](#going-back-to-the-stock-firmware)).
- English only. Both language settings show English.
- All behavior is fixed at build time. One module per feature.

## Features

All features are tested in an emulator and on the device.

| Feature | Module |
|---|---|
| Short press of the power key = Back (multimeter or generator to the scope, closes an open panel; the scope without a panel goes to the multimeter) | `power-back` |
| DDS key: short press = multimeter, long press = generator, again = scope | `dds-key` |
| The device starts in the multimeter | `boot-dmm` |
| The multimeter remembers its last function after power-off | `dmm-remember` (needs `probe-ext`) |
| Multimeter: the large knob selects the function, its press toggles AC/DC | `knobs` |
| Multimeter: relative mode REL (long press of Run) | `rel` (code by giray) |
| Multimeter: beep in diode mode below 0.05 V, "OL" instead of ".OL" | `dmm-diode` |
| Multimeter: the reading and its unit are red at a dangerous voltage (>= 30 V AC / 60 V DC, and "OL" in volts), with a yellow high-voltage sign left of the reading | `dmm-danger` |
| Scope: x20 probe and current clamps 100/10/1 mV/A with readouts in amps (Vertical panel) | `probe-ext` |
| Generator: one knob per parameter (frequency with a selectable step, amplitude, duty) | `knobs` |
| Battery in percent instead of the icon | `battery-pct` + `ram-init` |
| Corrected English texts, no Chinese, stock two-row menu | `lang-en` (tool by giray) |
| Multimeter readings on a PC: live view, gauge, chart, CSV recording | `dmm-stream` (code by giray) + [dmm-panel](tools/host/dmm-panel/README.md) |
| Read-only backup of the settings block to a file | `cfg-dump` + dmm-panel or `tools/host/cfg_dump.py` |

The probe modes x20 and clamps are kept only until power-off. After power-on the channel uses its
saved stock probe X1, X10 or X100.

The red reading and the high-voltage sign (`dmm-danger`) are a hint, not a safety function. A white
reading without the sign does not mean that the probes are safe:

- The colour follows the reading on the screen. While HOLD is on, the device does not read the
  meter chip, so the held reading keeps its colour whatever voltage is on the probes.
- The colour depends on the correct AC/DC mode. In the wrong mode (a DC voltage in AC, an AC
  voltage in DC) the reading is close to 0 and stays white.
- Red turns off only below 28.5 V AC / 57 V DC. After you leave the multimeter page and come back,
  a reading between these levels and the threshold can still be red.

## Build

You need Python 3, the stock file and Git Bash (or another POSIX shell).

1. Put the stock file into `firmware/stock/2D15P_V2.7.0.7_260826.bin`.
2. Install the tools:

   ```bash
   python -m venv tools/.venv
   tools/.venv/Scripts/python -m pip install -r requirements-dev.txt
   ```

3. Run the tests:

   ```bash
   tools/.venv/Scripts/python -m pytest
   ```

4. Build the image and a BPS patch:

   ```bash
   S=firmware/stock/2D15P_V2.7.0.7_260826.bin
   tools/.venv/Scripts/python tools/build.py $S firmware/work/out/2D15P_V2.7.0.7_260826.bin firmware/modules/*.json
   tools/.venv/Scripts/python tools/bps_make.py $S firmware/work/out/2D15P_V2.7.0.7_260826.bin firmware/work/out/mod.bps
   ```

To leave a feature out, do not pass its module to `tools/build.py`.

## Flash

1. Make sure the recovery bootloader works on your device. Turn the device off, hold the large knob
   and press the power key briefly. The device shows a USB drive. Turn it off again.
2. On the device, open Menu > USB Sharing > ON.
3. Copy `2D15P_V2.7.0.7_260826.bin` into the `Upgrade file` folder on the USB drive.
   The file name must not change.
4. Eject the drive, then turn the device off and on.

If the device does not start, use the recovery bootloader from step 1 and copy the stock file.

## Going back to the stock firmware

The module `dmm-remember` keeps the multimeter function in bits 4-6 of the saved probe byte.
These bits stay in the saved settings after you flash another firmware. The stock firmware reads
this byte without a mask on the CH2 channel plate. It can then show garbage there.

Before you flash the stock firmware or another mod:

1. In the multimeter, select **Auto** (the first icon). This sets the bits to zero.
2. Turn the device off with a long press of the power key, so that the settings are saved.
3. Flash the other firmware.

If you see garbage on the CH2 plate after the change, flash this mod again and do steps 1-3.

## Safety checks in the tests

- `tests/test_fw_patch.py`: a patch applies only to the stock CRC, and the length does not change.
- `tests/test_flash_guard.py`: the changed bytes do not refer to the save function 0x31DF0,
  the flash ROM API or the settings block 0x11000.
- `tests/test_saved_fields.py`: the list of RAM fields that 0x31DF0 saves, found by running it
  in an emulator.
- `tests/ram_guard.py`: each emulator test of new code checks that no saved field is written.

These checks see only direct references and the code paths that the emulator runs.

Never send `CAL:` commands to the USB port of the device.

## Repository layout

```
firmware/modules/      one JSON file per feature (MCU addresses, patches, code)
tools/                 build, emulator, checks, giray's tools; tools/host: PC programs
tests/                 pytest and node tests
backup/                settings backups of the author's device
docs/superpowers/      design, plan and decision log of the last stage
notes/findings.md      reverse-engineering notes (in English)
notes/giray/           giray's lab notebook (GPL-3.0)
reference/giray/       giray's patch sets as a reference (GPL-3.0)
```

Most project documents (HANDOFF.md, README.uk.md, the design and the plan) are in Ukrainian.

## Credits and license

- [giray/fnirsi-2d15p-mod](https://github.com/giray/fnirsi-2d15p-mod) (GPL-3.0): tools
  (`fw_patch`, `fw_xref`, `bps_*`, `lang_build.py`, `fw_font.py`), language data, the REL and
  reading-stream modules, the lab notebook. Commit `ea5b73d`.
- [AxonixDev/FNIRSI-2D15P-UA](https://github.com/AxonixDev/FNIRSI-2D15P-UA) (GPL-3.0): ideas
  (diode beep, "OL", battery percent, generator knobs) and the battery discharge curve.
- [ShoorupA/FNIRSI-2D15P-Community](https://github.com/ShoorupA/FNIRSI-2D15P-Community): ideas only.

License: **GPL-3.0** ([LICENSE](LICENSE)).
