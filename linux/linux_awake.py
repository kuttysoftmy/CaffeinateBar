"""Linux keep-awake launcher: a ``systemd-inhibit`` child process.

Linux has no ``caffeinate`` binary; the equivalent that every systemd
desktop/server provides is ``systemd-inhibit``. Running

    systemd-inhibit --what=idle:sleep --mode=block <command>

takes a logind inhibitor lock for as long as <command> runs. We use
``sleep infinity`` as the command, so the lock is held until we terminate
the child — the same lifecycle as the macOS ``caffeinate`` child process.

Safety: the child is asked to die with its parent (``PR_SET_PDEATHSIG``),
so if CaffeinateBar is killed unexpectedly the lock is released instead of
leaking until reboot. If ``systemd-inhibit`` is missing (non-systemd
systems), launch fails with a clear error instead of silently not holding
the lock.
"""

from __future__ import annotations

import shutil
import subprocess
import time

from caffeinate_core import CaffeinateFlags


def build_inhibit_command(flags, inhibitor_path="systemd-inhibit"):
    """Pure command builder (unit-testable without systemd)."""
    what = ":".join(flags.inhibit_what())
    return [
        inhibitor_path,
        "--what={0}".format(what),
        "--mode=block",
        "--who=CaffeinateBar",
        "--why=Keep this computer awake",
        "sleep",
        "infinity",
    ]


def _die_with_parent():
    """preexec_fn: ask the kernel to SIGTERM us when our parent dies."""
    try:
        import ctypes

        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        PR_SET_PDEATHSIG = 1
        libc.prctl(PR_SET_PDEATHSIG, 15)  # SIGTERM
    except Exception:
        pass


class InhibitHandle:
    """A held logind inhibitor lock (the systemd-inhibit child)."""

    def __init__(self, command):
        self.command = command
        self._process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            preexec_fn=_die_with_parent,
        )
        # systemd-inhibit exits immediately if it cannot take the lock
        # (e.g. no logind). Give it a moment and surface that as an error
        # instead of reporting "active" with nothing held.
        time.sleep(0.2)
        if self._process.poll() is not None:
            raise RuntimeError(
                "systemd-inhibit exited immediately (code {0}); "
                "could not take an inhibitor lock (is systemd/logind running?)".format(
                    self._process.returncode
                )
            )

    @property
    def is_running(self):
        return self._process.poll() is None

    def terminate(self):
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=3)


class SystemdInhibitLauncher:
    """``AwakeLauncher`` that holds a logind inhibitor lock per session."""

    def launch(self, flags):
        inhibitor = shutil.which("systemd-inhibit")
        if inhibitor is None:
            raise RuntimeError(
                "systemd-inhibit not found on PATH; CaffeinateBar's Linux "
                "port needs systemd/logind to block idle sleep"
            )
        return InhibitHandle(build_inhibit_command(flags, inhibitor))
