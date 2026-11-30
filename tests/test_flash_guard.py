"""Guard: a mod must not add new ways to write the config flash block.

The config block (flash 0x11000) holds settings and calibration. Stock writes
it only through 0x31DF0, which calls the ROM flash API (0x110004xx). New or
changed code and pointers must not reference any of these.
"""
from keystone import KS_ARCH_ARM, KS_MODE_THUMB, Ks

from flash_guard import flash_write_refs

CAVE = 0x66000          # dead CJK glyph area (MCU address), used by mods for code


def with_bytes(stock, mcu_addr, code):
    img = bytearray(stock)
    off = mcu_addr - 0x11000
    img[off:off + len(code)] = code
    return bytes(img)


def thumb(asm, addr):
    return bytes(Ks(KS_ARCH_ARM, KS_MODE_THUMB).asm(asm, addr)[0])


def test_unchanged_image_has_no_refs(stock):
    assert flash_write_refs(stock, stock) == []


def test_data_bytes_in_changed_runs_are_handled(stock):
    # 0xFFFF is not a valid Thumb instruction: capstone returns it as data
    patched = with_bytes(stock, CAVE, b'\xff\xff\xff\xff')
    assert flash_write_refs(stock, patched) == []


def test_reports_new_call_to_settings_save(stock):
    patched = with_bytes(stock, CAVE, thumb('bl #0x31df0', CAVE))
    assert any('0x31DF0' in r for r in flash_write_refs(stock, patched))


def test_reports_new_pointer_to_settings_save(stock):
    patched = with_bytes(stock, CAVE, (0x31DF0 | 1).to_bytes(4, 'little'))
    assert any('0x31DF0' in r for r in flash_write_refs(stock, patched))


def test_reports_rom_flash_api_constant(stock):
    patched = with_bytes(stock, CAVE, thumb('movw r0, #0x471; movt r0, #0x1100', CAVE))
    assert any('ROM flash API' in r for r in flash_write_refs(stock, patched))


def test_reports_config_block_address(stock):
    patched = with_bytes(stock, CAVE, thumb('movw r0, #0x1004; movt r0, #0x1', CAVE))
    assert any('config block' in r for r in flash_write_refs(stock, patched))


def test_config_block_address_allowed_in_a_read_only_range(stock):
    patched = with_bytes(stock, CAVE, thumb('movw r0, #0x1004; movt r0, #0x1', CAVE))
    assert flash_write_refs(stock, patched, config_read_ok=[range(CAVE, CAVE + 8)]) == []


def test_read_only_range_still_forbids_the_save_routine(stock):
    patched = with_bytes(stock, CAVE, thumb('bl #0x31df0', CAVE))
    assert any('0x31DF0' in r for r in flash_write_refs(stock, patched, config_read_ok=[range(CAVE, CAVE + 8)]))
