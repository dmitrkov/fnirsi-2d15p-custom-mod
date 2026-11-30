"""Characterisation of tools/fw_patch.py (taken from giray/fnirsi-2d15p-mod)."""
import json
import subprocess
import sys
import zlib

from conftest import ROOT

FW_PATCH = ROOT / 'tools' / 'fw_patch.py'
GIRAY_DMM_FIRST = ROOT / 'reference' / 'giray' / 'firmware' / 'dmm-first.json'


def run_patch(src, patch_set, out):
    return subprocess.run([sys.executable, str(FW_PATCH), str(src), str(patch_set), '-o', str(out)],
                          capture_output=True, text=True)


def test_reference_patch_set_reproduces_upstream_crc(stock_path, tmp_path):
    out = tmp_path / 'out.bin'
    assert run_patch(stock_path, GIRAY_DMM_FIRST, out).returncode == 0
    assert zlib.crc32(out.read_bytes()) == 0x57DF1B45  # giray mod 1.1 dmm-first, notes/giray/flashing.md


def test_refuses_input_that_is_not_stock(stock, tmp_path):
    modified = tmp_path / 'modified.bin'
    modified.write_bytes(stock[:-1] + bytes([stock[-1] ^ 0xFF]))
    out = tmp_path / 'out.bin'
    result = run_patch(modified, GIRAY_DMM_FIRST, out)
    assert result.returncode != 0
    assert 'ABORT: input crc32' in result.stderr
    assert not out.exists()


def test_refuses_patch_that_changes_length(stock_path, tmp_path):
    patch_set = tmp_path / 'bad.json'
    patch_set.write_text(json.dumps({'patches': [{'offset': '0x1000', 'find': '00', 'replace': '00 00'}]}))
    out = tmp_path / 'out.bin'
    result = run_patch(stock_path, patch_set, out)
    assert result.returncode != 0
    assert 'same-length only' in result.stderr
    assert not out.exists()
