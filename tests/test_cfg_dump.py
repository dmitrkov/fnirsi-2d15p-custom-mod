"""Module cfg-dump: read-only backup of the config block (settings + calibration).

USB serial query `CFG?NN` (NN = 00..FF, upper-case hex, no CR/LF like every
stock command) returns chunk NN of the 4 KB block at flash 0x11000:
`CFG,NN,<32 hex digits>,<sum8>` (16 bytes, sum of the bytes mod 256).
Anything else still gets the stock "ERR". The hook replaces the stock
unknown-command reply at 0x444D2; the reply goes through the stock copy path
0x447B6 (buffer [sp+0xC], 64 B, length in r0).
"""
import json

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu
from ram_guard import saved_writes
from saved_fields import saved_fields

PORT = 0x20002D54
LINE = PORT + 0x106                 # NUL-terminated command (stock parser)
CONFIG = 0x11000
UNKNOWN_CMD, SEND_REPLY = 0x444D2, 0x447B6
TASK_REGS = {'r4': 0x20002FED, 'sb': PORT, 'sl': 0x20003425, 'fp': 0x30}
BLOCK = bytes((i * 7 + 3) & 0xFF for i in range(4096))


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'cfg-dump.json', encoding='utf-8'))
    return build(stock, [module])


def ask(img, cmd: bytes, block=BLOCK):
    emu = Emu(img)
    emu.uc.mem_write(CONFIG, block)
    emu.uc.mem_write(LINE, cmd + b'\0')
    result = emu.call(UNKNOWN_CMD, regs=dict(TASK_REGS, r8=LINE), stop_at={SEND_REPLY})
    assert result.stopped_at == SEND_REPLY
    reply = bytes(emu.uc.mem_read(emu.reg('sp') + 0xC, result.r0)).decode('ascii')
    return reply, emu


def expected(n):
    chunk = BLOCK[16 * n:16 * n + 16]
    return f'CFG,{n:02X},{chunk.hex().upper()},{sum(chunk) & 0xFF:02X}'


@pytest.mark.parametrize('n', [0x00, 0x01, 0x7F, 0xA7, 0xFF])
def test_chunk_is_returned_as_hex_with_sum(image, n):
    assert ask(image, f'CFG?{n:02X}'.encode())[0] == expected(n)


def test_reply_fits_the_stock_buffer(image):
    assert len(ask(image, b'CFG?00')[0]) == 42 < 64


@pytest.mark.parametrize('cmd', [b'XYZ', b'CFG?', b'CFG?1', b'CFG?123', b'CFG?0a', b'cfg?00', b'CFG?G0', b'CFG00'])
def test_other_commands_get_the_stock_error(image, stock, cmd):
    mine, emu = ask(image, cmd)
    theirs, _ = ask(stock, cmd)
    assert mine == theirs == 'ERR'
    assert emu.reg('r8') == 0


@pytest.mark.parametrize('cmd', [b'CFG?00', b'CFG?FF', b'XYZ'])
def test_task_registers_survive(image, cmd):
    _, emu = ask(image, cmd)
    for name, value in TASK_REGS.items():
        assert emu.reg(name) == value, name
    assert emu.reg('r8') == 0                       # as the stock reply path expects


def test_reads_only(image, stock):
    _, emu = ask(image, b'CFG?A7')
    assert emu.flash_writes == set()
    assert saved_writes(emu, saved_fields(stock)) == []
    sp = emu.reg('sp')
    assert all(sp <= a < sp + 0x50 for a in emu.writes)   # only the task's reply buffer
