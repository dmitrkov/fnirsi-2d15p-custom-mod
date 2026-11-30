"""The emulator runs stock firmware code with a given RAM state.

Reference: the stock DDS key handler 0x2CA60 reads the page byte
(settings struct 0x20000198 + 0xE33) and branches:
page 2 (scope) -> 0x49880 (enter generator), page 3 (generator) -> 0x472D0
(back to scope), page 1 (multimeter) -> return without action.
"""
from fwemu import Emu

DDS_HANDLER = 0x2CA60
PAGE = 0x20000198 + 0xE33
ENTER_GENERATOR = 0x49880
BACK_TO_SCOPE = 0x472D0


def run_dds(stock, page):
    emu = Emu(stock)
    emu.write_u8(PAGE, page)
    return emu.call(DDS_HANDLER, stop_at={ENTER_GENERATOR, BACK_TO_SCOPE})


def test_dds_on_scope_page_enters_generator(stock):
    assert run_dds(stock, 2).stopped_at == ENTER_GENERATOR


def test_dds_on_generator_page_goes_back_to_scope(stock):
    assert run_dds(stock, 3).stopped_at == BACK_TO_SCOPE


def test_dds_on_multimeter_page_returns_without_action(stock):
    result = run_dds(stock, 1)
    assert result.stopped_at is None
    assert result.returned
