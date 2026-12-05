"""rvlockstep: retirement-level lockstep co-simulation of RISC-V cores against Spike."""
from .compare import Comparator, FieldDiff, LockstepMismatch
from .elf import Program, load_elf
from .reference import RefStep, SpikeRef
from .rvfi import Retirement, RVFIMonitor

__all__ = ["Comparator", "FieldDiff", "LockstepMismatch", "Program", "load_elf", "RefStep",
           "SpikeRef", "Retirement", "RVFIMonitor", "Lockstep", "LockstepResult"]


def __getattr__(name):  # cocotb-dependent parts load lazily so the core works without a simulator
    if name in ("Lockstep", "LockstepResult"):
        from . import lockstep
        return getattr(lockstep, name)
    raise AttributeError(name)
