from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import ALLOC, BUFFER, LOG, SAVE, STRUCT, saved_fields


def test_reports_code_that_writes_saved_fields(stock):
    # 0x31DF0 with a code other than 0x55 resets the settings struct to defaults
    emu = Emu(stock)
    emu.stub(LOG)
    emu.stub(ALLOC, BUFFER)
    emu.call(SAVE, r0=0)
    assert STRUCT + 0 in saved_writes(emu, saved_fields(stock))


def test_allowed_fields_are_not_reported(stock):
    emu = Emu(stock)
    emu.stub(LOG)
    emu.stub(ALLOC, BUFFER)
    emu.call(SAVE, r0=0)
    saved = saved_fields(stock)
    assert saved_writes(emu, saved, allowed=saved) == []


def test_silent_for_code_that_writes_only_unsaved_ram(stock):
    emu = Emu(stock)
    emu.write_u8(STRUCT + 0xE33, 5)                  # key-test page
    emu.call(0x2CA60, stop_at={0x13C84})             # DDS key: toggles +0xE3C, then redraw
    assert STRUCT + 0xE3C in emu.writes
    assert saved_writes(emu, saved_fields(stock)) == []
