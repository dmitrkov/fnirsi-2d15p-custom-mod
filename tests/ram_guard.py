"""Test helper: RAM writes that stock would save to the config flash.

Stock saves the settings struct (calibration included) at every power-off,
so a mod must not change those bytes in RAM unless a field is reviewed and
listed in `allowed`. Use in every emulator test of mod code:

    assert saved_writes(emu, saved_fields(stock)) == []
"""


def saved_writes(emu, saved, allowed=frozenset()):
    return sorted((emu.writes & saved) - set(allowed))
