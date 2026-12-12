"""Win32 ``SetThreadExecutionState`` wrapper (the Windows ``caffeinate``).

Unlike macOS, Windows has no ``caffeinate`` binary. The equivalent is
``kernel32.SetThreadExecutionState`` called with ``ES_CONTINUOUS`` plus
``ES_DISPLAY_REQUIRED`` / ``ES_SYSTEM_REQUIRED``. The assertion is bound to
the calling thread, so it must be set and cleared from the same thread that
runs the tray message loop (or the blocking CLI loop) -- both entry points
in ``caffeinate_bar.py`` do exactly that. When the process exits, Windows
releases the assertion automatically, which is the same safety property the
macOS app gets from ``caffeinate -w <app_pid>``.
"""

from __future__ import annotations

import ctypes
import sys

from caffeinate_core import (
    ES_CONTINUOUS,
    CaffeinateFlags,
)

_kernel32 = None


def _load_kernel32():
    global _kernel32
    if _kernel32 is None:
        if sys.platform != "win32":
            raise RuntimeError(
                "SetThreadExecutionState is only available on Windows; "
                "CaffeinateBar's Windows port requires Windows."
            )
        _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        _kernel32.SetThreadExecutionState.restype = ctypes.c_uint32
        _kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
    return _kernel32


def set_execution_state(bits_without_continuous: int) -> None:
    """Hold ``bits`` continuously; raises OSError on failure."""
    kernel32 = _load_kernel32()
    ctypes.set_last_error(0)
    previous = kernel32.SetThreadExecutionState(ES_CONTINUOUS | bits_without_continuous)
    # Return value is the *previous* state, so 0 alone does not mean failure;
    # check the last error to disambiguate.
    if previous == 0 and ctypes.get_last_error() != 0:
        err = ctypes.get_last_error()
        raise OSError(err, f"SetThreadExecutionState failed (Win32 error {err})")


def clear_execution_state() -> None:
    kernel32 = _load_kernel32()
    kernel32.SetThreadExecutionState(ES_CONTINUOUS)


class ExecutionStateHandle:
    """Keeps the execution-state bits held until ``terminate()`` is called."""

    def __init__(self, bits: int):
        self._bits = bits
        self._running = True
        set_execution_state(bits)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def bits(self) -> int:
        return self._bits

    def terminate(self) -> None:
        if self._running:
            self._running = False
            clear_execution_state()


class WindowsExecutionStateLauncher:
    """``AwakeLauncher`` that holds a Win32 execution-state assertion."""

    def launch(self, flags: CaffeinateFlags) -> ExecutionStateHandle:
        return ExecutionStateHandle(flags.execution_state_flags())
