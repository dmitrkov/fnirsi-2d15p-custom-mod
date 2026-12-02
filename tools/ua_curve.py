#!/usr/bin/env python3
"""Extract the battery discharge curve of the UA mod 1.6 (GPL-3.0,
github.com/AxonixDev/FNIRSI-2D15P-UA) from its .bps patch.

The UA code converts the battery ADC value to millivolts and looks it up in a
table of 11 u16 values, 100 % .. 0 % in 10 % steps, ending at the stock
shutdown threshold 3680 mV. The table is found among the bytes the patch
changes, so no UA address is hard-coded.

    python tools/ua_curve.py STOCK.bin UA-mod-1.6.bps [OUT.json]
"""
import json
import struct
import sys

from bps_apply import apply

POINTS, LAST_MV = 11, 3680


def extract(stock_path: str, bps_path: str) -> list:
    stock = open(stock_path, 'rb').read()
    patched, _, _ = apply(stock, open(bps_path, "rb").read())
    found = []
    for off in range(0, min(len(stock), len(patched)) - 2 * POINTS, 2):
        if patched[off:off + 2 * POINTS] == stock[off:off + 2 * POINTS]:
            continue
        mv = list(struct.unpack_from(f'<{POINTS}H', patched, off))
        if mv[-1] == LAST_MV and all(a > b for a, b in zip(mv, mv[1:])) and mv[0] < 4400:
            found.append(mv)
    if len(found) != 1:
        raise SystemExit(f'ua_curve: expected one curve, found {len(found)}')
    return found[0]


def main():
    stock_path, bps_path, *out = sys.argv[1:]
    mv = extract(stock_path, bps_path)
    curve = {'source': 'UA mod 1.6 (GPL-3.0), measured on the device 2026-11-24', 'unit': 'mV',
             'points': [[m, 100 - 10 * i] for i, m in enumerate(mv)]}
    text = json.dumps(curve, indent=1) + '\n'
    if out:
        open(out[0], 'w', encoding='utf-8').write(text)
    print(text, end='')


if __name__ == '__main__':
    main()
