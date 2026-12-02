"""Battery discharge curve taken from the UA mod 1.6 (GPL-3.0): 11 points,
100 % .. 0 % in 10 % steps, battery millivolts; 0 % is the stock shutdown
threshold 3.68 V. tools/ua_curve.py extracts it from the UA patch."""
import json
import sys

import pytest

from conftest import ROOT

CURVE = ROOT / 'firmware' / 'modules' / 'data' / 'battery_curve.json'
UA_BPS = ROOT / '.temp' / 'ref' / 'FNIRSI-2D15P-UA' / '2D15P_V2.7.0.7_UA-mod-1.6.bps'


def test_curve_shape():
    c = json.load(open(CURVE, encoding='utf-8'))
    assert c['unit'] == 'mV'
    pts = c['points']
    assert [p for _, p in pts] == list(range(100, -1, -10))
    mv = [m for m, _ in pts]
    assert all(a > b for a, b in zip(mv, mv[1:]))
    assert mv[-1] == 3680


@pytest.mark.skipif(not UA_BPS.exists(), reason='UA patch not downloaded')
def test_extractor_reproduces_the_curve(stock_path):
    sys.path.insert(0, str(ROOT / 'tools'))
    import ua_curve
    c = json.load(open(CURVE, encoding='utf-8'))
    assert ua_curve.extract(str(stock_path), str(UA_BPS)) == [m for m, _ in c['points']]
