#!/usr/bin/env python3
"""Back up the FNIRSI 2D15P config block (settings + calibration) to a file.

Needs the mod with the cfg-dump module. The device must be on and NOT in USB
Sharing mode (then it shows up as a COM port, USB ID 0416:50A1).

Sends only two read-only queries: '*IDN?' (stock) and 'CFG?NN' (cfg-dump).
Never sends anything else; never 'CAL:...'. The 4 KB block is read twice in
16-byte chunks; every chunk is checked by its sum and both passes must match.

  pip install pyserial
  python tools/host/cfg_dump.py [--port COM5] [--out backup.bin]
"""
import argparse
import datetime
import hashlib
import re
import sys
import time
import zlib

CHUNKS, CHUNK = 256, 16
REPLY_LEN = 42
REPLY = re.compile(rb'^CFG,([0-9A-F]{2}),([0-9A-F]{32}),([0-9A-F]{2})$')
DMM_LINE = re.compile(rb'DMM,[^\n]*\n')   # module dmm-stream sends these on the multimeter page
USB_ID = (0x0416, 0x50A1)


class DumpError(Exception):
    pass


def query(port, cmd: bytes, size: int, deadline: float = 2.0) -> bytes:
    port.reset_input_buffer()
    port.write(cmd)
    data = b''
    end = time.monotonic() + deadline           # reading lines may never let read() time out
    while len(data) < size and time.monotonic() < end:
        part = port.read(size - len(data))
        if not part:
            break
        data = DMM_LINE.sub(b'', data + part)     # module dmm-stream: reading lines on the DMM page
    return data


def parse(reply: bytes, n: int) -> bytes:
    m = REPLY.match(reply)
    if not m:
        raise ValueError(f'bad reply {reply!r}')
    if int(m.group(1), 16) != n:
        raise ValueError(f'reply for chunk {m.group(1).decode()}')
    chunk = bytes.fromhex(m.group(2).decode())
    if sum(chunk) & 0xFF != int(m.group(3), 16):
        raise ValueError('sum mismatch')
    return chunk


def read_block(port, retries=3) -> bytes:
    out = bytearray()
    for n in range(CHUNKS):
        for _ in range(retries):
            reply = query(port, b'CFG?%02X' % n, REPLY_LEN)
            if reply.startswith(b'ERR'):
                raise DumpError('device answered ERR: the firmware has no cfg-dump module')
            try:
                out += parse(reply, n)
                break
            except ValueError as e:
                last = e
        else:
            raise DumpError(f'chunk {n:02X}: {last}')
    return bytes(out)


def dump(port) -> bytes:
    port.dtr = False                            # module dmm-stream sends readings only while DTR is set
    time.sleep(0.2)
    idn = query(port, b'*IDN?', 64)
    if b'2D15P' not in idn or b'V2.7.0.7' not in idn:
        raise DumpError(f'unexpected device: {idn!r} (need FNIRSI 2D15P V2.7.0.7)')
    first = read_block(port)
    if read_block(port) != first:
        raise DumpError('two passes differ; check the cable and try again')
    return first


def find_port():
    from serial.tools import list_ports
    ports = [p.device for p in list_ports.comports() if (p.vid, p.pid) == USB_ID]
    if len(ports) != 1:
        raise DumpError(f'found {len(ports)} 2D15P ports; use --port (is USB Sharing off?)')
    return ports[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--port', help='COM port (default: find USB ID 0416:50A1)')
    ap.add_argument('--out', help='output .bin (default: 2D15P-config-<date>.bin)')
    a = ap.parse_args()
    import serial
    name = a.port or find_port()
    out = a.out or f'2D15P-config-{datetime.datetime.now():%Y%m%d-%H%M%S}.bin'
    with serial.Serial(name, 115200, timeout=0.5) as port:
        block = dump(port)
    open(out, 'wb').write(block)
    print(f'{out}: {len(block)} bytes, crc32 {zlib.crc32(block):08X}, sha256 {hashlib.sha256(block).hexdigest()}')
    print(f'config magic 0x{block[0]:02X} ({"normal" if block[0] == 0x55 else "unexpected"})')


if __name__ == '__main__':
    try:
        main()
    except DumpError as e:
        sys.exit(f'ERROR: {e}')
