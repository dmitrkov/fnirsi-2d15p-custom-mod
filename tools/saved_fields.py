#!/usr/bin/env python3
"""RAM bytes that the stock settings save (0x31DF0) writes to the config flash.

Runs 0x31DF0(0x55) (the power-off save) in the emulator and records every RAM
byte it reads before the first boot-ROM flash API call. Those bytes are the
saved settings, calibration included (+0x138..+0x3B9 of the struct 0x20000198).

  saved_fields.py <stock.bin>     print the saved ranges
"""
import sys

from fwemu import Emu

SAVE = 0x31DF0
LOG = 0x1240C           # debug printf
ALLOC = 0x42598         # returns the 1 KB flash page buffer
BUFFER = 0x20030000     # where the stubbed ALLOC puts it (above all real data)
STRUCT = 0x20000198


def saved_fields(image: bytes) -> frozenset[int]:
    emu = Emu(image)
    emu.stub(LOG)
    emu.stub(ALLOC, BUFFER)
    result = emu.call(SAVE, r0=0x55)
    if result.stopped_at is None or result.stopped_at < 0x11000000:
        raise RuntimeError('save routine did not reach the flash API; the image or the stubs changed')
    return frozenset(a for a in emu.reads if a < BUFFER)


def ranges(addrs):
    out = []
    for a in sorted(addrs):
        if out and a == out[-1][1]:
            out[-1][1] = a + 1
        else:
            out.append([a, a + 1])
    return out


if __name__ == '__main__':
    for lo, hi in ranges(saved_fields(open(sys.argv[1], 'rb').read())):
        print(f'0x{lo:08X}..0x{hi - 1:08X}  struct +0x{lo - STRUCT:X}..+0x{hi - 1 - STRUCT:X}  ({hi - lo} B)')
