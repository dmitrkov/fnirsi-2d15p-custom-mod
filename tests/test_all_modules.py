"""All modules in firmware/modules build together into one image."""
import json

from build import build
from conftest import ROOT

APP = range(0x1000, 0x1000 + 0x6A9C0)      # file offsets of the MCU part


def test_all_modules_compose(stock):
    # build() itself refuses overlaps and new flash-writer references (flash_guard)
    modules = [json.load(open(p, encoding='utf-8')) for p in sorted((ROOT / 'firmware' / 'modules').glob('*.json'))]
    image = build(stock, modules)
    changed = [i for i in range(len(stock)) if stock[i] != image[i]]
    assert changed and all(i in APP for i in changed)     # header and FPGA bitstream untouched
