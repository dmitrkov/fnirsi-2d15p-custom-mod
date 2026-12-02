"""tools/host/cfg_dump.py against the firmware itself: a fake serial port runs
the built image (module cfg-dump) in the emulator for every query."""
import json
import re
import sys

import pytest

from build import build
from conftest import ROOT
from fwemu import Emu

sys.path.insert(0, str(ROOT / 'tools' / 'host'))
import cfg_dump  # noqa: E402

PORT = 0x20002D54
LINE, CONFIG, UNKNOWN_CMD, SEND_REPLY = PORT + 0x106, 0x11000, 0x444D2, 0x447B6
TASK_REGS = {'r4': 0x20002FED, 'sb': PORT, 'sl': 0x20003425, 'fp': 0x30}
BLOCK = bytes([0x55, 0x00, 0x0A, 0x14]) + bytes((i * 13 + 5) & 0xFF for i in range(4092))
SAFE = re.compile(rb'^(\*IDN\?|CFG\?[0-9A-F]{2})$')


@pytest.fixture(scope='module')
def image(stock):
    module = json.load(open(ROOT / 'firmware' / 'modules' / 'cfg-dump.json', encoding='utf-8'))
    return build(stock, [module])


class FakePort:
    """Answers like the device: one write = one command, reply without terminator."""

    def __init__(self, img, block=BLOCK, corrupt=()):
        self.emu = Emu(img)
        self.emu.uc.mem_write(CONFIG, block)
        self.sent, self.buf, self.corrupt = [], b'', list(corrupt)

    def write(self, data):
        self.sent.append(bytes(data))
        if data == b'*IDN?':
            reply = b'FNIRSI 2D15P, NULL, V2.7.0.7'
        else:
            self.emu.uc.mem_write(LINE, bytes(data) + b'\0')
            r = self.emu.call(UNKNOWN_CMD, regs=dict(TASK_REGS, r8=LINE), stop_at={SEND_REPLY})
            reply = bytes(self.emu.uc.mem_read(self.emu.reg('sp') + 0xC, r.r0))
            if self.corrupt and self.corrupt[0] == data:
                self.corrupt.pop(0)
                reply = reply[:10] + (b'0' if reply[10:11] != b'0' else b'1') + reply[11:]
        self.buf += reply

    def read(self, n):
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def reset_input_buffer(self):
        self.buf = b''


def test_reads_the_whole_block(image):
    assert cfg_dump.dump(FakePort(image)) == BLOCK


def test_sends_only_safe_queries(image):
    port = FakePort(image)
    cfg_dump.dump(port)
    assert port.sent and all(SAFE.match(c) for c in port.sent)
    assert not any(c.startswith(b'CAL') for c in port.sent)


def test_a_corrupted_chunk_is_read_again(image):
    port = FakePort(image, corrupt=[b'CFG?10'])
    assert cfg_dump.dump(port) == BLOCK


def test_persistent_corruption_fails(image):
    port = FakePort(image, corrupt=[b'CFG?10'] * 10)
    with pytest.raises(cfg_dump.DumpError, match='chunk 10'):
        cfg_dump.dump(port)


def test_stock_firmware_is_reported(stock):
    with pytest.raises(cfg_dump.DumpError, match='cfg-dump'):
        cfg_dump.dump(FakePort(stock))


def test_two_passes_must_match(image, monkeypatch):
    passes = iter([BLOCK, BLOCK[:-1] + b'\x00'])
    monkeypatch.setattr(cfg_dump, 'read_block', lambda port: next(passes))
    with pytest.raises(cfg_dump.DumpError, match='differ'):
        cfg_dump.dump(FakePort(image))


class StreamingPort(FakePort):
    """On the multimeter page with module dmm-stream the device also sends reading lines."""
    LINE_ = b'DMM,DCV,1.000,V,0\r\n'

    def write(self, data):
        self.buf += self.LINE_
        super().write(data)
        self.buf += self.LINE_[:7]          # a line still being sent when the reply is read


def test_dump_ignores_interleaved_dmm_lines(image):
    assert cfg_dump.dump(StreamingPort(image)) == BLOCK


class EndlessStreamPort(FakePort):
    """dmm-stream: while DTR is set the device sends reading lines without pause (device 2026-12-02);
    with DTR off it sends only replies."""

    def __init__(self, img):
        super().__init__(img)
        self.dtr = True

    def read(self, n):
        if self.dtr:
            self.buf += b'DMM,DCV,0.0000,V,0\r\n' * 4
        return super().read(n)


def test_dump_drops_dtr_so_an_endless_stream_does_not_hang(image):
    port = EndlessStreamPort(image)
    assert cfg_dump.dump(port) == BLOCK
    assert port.dtr is False


def test_query_gives_up_instead_of_waiting_forever(image):
    port = EndlessStreamPort(image)              # DTR left on: lines never stop
    t = __import__('time').monotonic()
    data = cfg_dump.query(port, b'*IDN?', 64, deadline=0.3)
    assert __import__('time').monotonic() - t < 2 and b'2D15P' in data
