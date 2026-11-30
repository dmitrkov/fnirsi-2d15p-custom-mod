"""Which RAM bytes the stock save routine 0x31DF0 copies to the config flash.

Stock saves these at power-off. If mod code changes any of them in RAM, stock
makes the change permanent at the next save, so mod code must not write them
(the guard in tests/ram_guard.py uses this set).
"""
from saved_fields import saved_fields

S = 0x20000198  # settings struct


def test_contains_fields_read_by_the_save_routine(stock):
    fields = saved_fields(stock)
    # read directly in 0x31DF0 (see notes/giray/hardware.md and the disassembly)
    for off in (0x00, 0x01, 0x2C, 0x2F, 0x10A, 0x112, 0xE28, 0xE2A):
        assert S + off in fields, hex(off)


def test_contains_only_ram_outside_the_stack(stock):
    fields = saved_fields(stock)
    assert fields
    assert all(0x20000000 <= a < 0x20030000 for a in fields)
