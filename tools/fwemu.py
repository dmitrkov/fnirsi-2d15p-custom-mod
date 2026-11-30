"""Run single functions of the 2D15P MCU APP in the unicorn emulator.

The APP part (file 0x1000, linked at 0x12000) is mapped at its MCU address,
RAM and peripherals are zeroed, and a function is called with a sentinel
return address. The run stops when the code returns, reaches an address in
`stop_at`, calls the boot ROM (0x11000000.., e.g. the flash API), or exceeds
`max_insns`. FreeRTOS and real peripherals are not emulated: tests set the RAM
state the code needs and replace unwanted calls with `stub()`.

Every RAM read and write is recorded in `reads` / `writes` (byte addresses).
"""
from dataclasses import dataclass

from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ,
                     UC_HOOK_MEM_WRITE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc)
from unicorn import arm_const
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP)

APP_OFF, APP_BASE, APP_SIZE = 0x1000, 0x12000, 0x6A9C0
FLASH_BASE, FLASH_SIZE = 0x0, 0x100000
ROM_BASE, ROM_SIZE = 0x11000000, 0x1000
RAM_BASE, RAM_SIZE = 0x20000000, 0x40000
PERIPH = ((0x40000000, 0x100000), (0xE0000000, 0x100000))
RETURN_SENTINEL = 0xFFF00          # inside mapped flash, never real code
STACK_TOP = RAM_BASE + RAM_SIZE - 0x100


@dataclass
class Result:
    stopped_at: int | None   # address from stop_at (or the boot ROM) that was reached
    returned: bool           # the function returned to the caller
    r0: int


class Emu:
    def __init__(self, image: bytes):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        for base, size in ((FLASH_BASE, FLASH_SIZE), (ROM_BASE, ROM_SIZE), (RAM_BASE, RAM_SIZE), *PERIPH):
            self.uc.mem_map(base, size)
        self.uc.mem_write(APP_BASE, bytes(image[APP_OFF:APP_OFF + APP_SIZE]))
        self.stubs = {}
        self.calls = []
        self.call_args = []      # (func, r0, r1, r2, r3, sp) for every stub call
        self.reads, self.writes = set(), set()
        self.flash_writes = set()  # code must never store to flash (config block included)
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._on_mem, self.flash_writes, FLASH_BASE, FLASH_BASE + FLASH_SIZE - 1)
        self.uc.hook_add(UC_HOOK_MEM_READ, self._on_mem, self.reads, RAM_BASE, RAM_BASE + RAM_SIZE - 1)
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._on_mem, self.writes, RAM_BASE, RAM_BASE + RAM_SIZE - 1)

    @staticmethod
    def _on_mem(uc, access, addr, size, value, log):
        log.update(range(addr, addr + size))

    def write_u8(self, addr: int, value: int):
        self.uc.mem_write(addr, bytes([value]))

    def write_u32(self, addr: int, value: int):
        self.uc.mem_write(addr, value.to_bytes(4, 'little'))

    def read_u8(self, addr: int) -> int:
        return self.uc.mem_read(addr, 1)[0]

    def read_u32(self, addr: int) -> int:
        return int.from_bytes(self.uc.mem_read(addr, 4), 'little')

    def read_str(self, addr: int, limit: int = 64) -> str:
        raw = bytes(self.uc.mem_read(addr, limit))
        return raw.split(b'\0', 1)[0].decode('ascii', 'replace')

    def reg(self, name: str) -> int:
        return self.uc.reg_read(getattr(arm_const, f'UC_ARM_REG_{name.upper()}'))

    def stub(self, func: int, ret: int = 0):
        """Replace the function at `func` by `return ret`. Calls are logged in `calls` as (func, r0)."""
        self.stubs[func & ~1] = ret

    def call(self, func: int, r0: int = 0, regs=None, stop_at=frozenset(), max_insns=100_000) -> Result:
        targets = set(stop_at) | {RETURN_SENTINEL}
        hit = []

        def on_code(uc, addr, size, _):
            if addr in self.stubs:
                self.calls.append((addr, uc.reg_read(UC_ARM_REG_R0)))
                self.call_args.append((addr, *(uc.reg_read(r) for r in (
                    UC_ARM_REG_R0, arm_const.UC_ARM_REG_R1, arm_const.UC_ARM_REG_R2,
                    arm_const.UC_ARM_REG_R3, UC_ARM_REG_SP))))
                uc.reg_write(UC_ARM_REG_R0, self.stubs[addr])
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            elif addr in targets or ROM_BASE <= addr < ROM_BASE + ROM_SIZE:
                hit.append(addr)
                uc.emu_stop()

        hook = self.uc.hook_add(UC_HOOK_CODE, on_code)
        try:
            self.uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
            self.uc.reg_write(UC_ARM_REG_LR, RETURN_SENTINEL | 1)
            self.uc.reg_write(UC_ARM_REG_R0, r0)
            for name, value in (regs or {}).items():
                self.uc.reg_write(getattr(arm_const, f'UC_ARM_REG_{name.upper()}'), value)
            self.uc.emu_start(func | 1, RETURN_SENTINEL, count=max_insns)
        finally:
            self.uc.hook_del(hook)
        pc = self.uc.reg_read(UC_ARM_REG_PC)
        stopped = hit[0] if hit and hit[0] != RETURN_SENTINEL else None
        return Result(stopped, pc == RETURN_SENTINEL, self.uc.reg_read(UC_ARM_REG_R0))
