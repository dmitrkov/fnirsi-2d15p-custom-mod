import pathlib
import sys
import zlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))

STOCK = ROOT / 'firmware' / 'stock' / '2D15P_V2.7.0.7_260826.bin'
STOCK_CRC32 = 0xB43E8C2D
STOCK_SIZE = 1203945


@pytest.fixture(scope='session')
def stock_path():
    if not STOCK.exists():
        pytest.skip(f'stock image missing: {STOCK} (download it from FNIRSI)')
    return STOCK


@pytest.fixture(scope='session')
def stock(stock_path):
    data = stock_path.read_bytes()
    assert zlib.crc32(data) == STOCK_CRC32, 'firmware/stock holds a different image'
    return data
