"""Launch-at-login for Windows via the per-user ``Run`` registry key.

Equivalent of the macOS ``SMAppService.mainApp`` registration: a value under
``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`` that points at
this app. No administrator rights are needed for the per-user key.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "CaffeinateBar"


def build_startup_command(
    executable: str | None = None,
    script_path: str | None = None,
    frozen: bool | None = None,
) -> str:
    """Command line stored in the Run value.

    * Frozen (PyInstaller ``.exe``): the exe itself.
    * From source: ``pythonw.exe`` + this script, so no console window pops
      up at login. ``pythonw.exe`` sits next to ``python.exe``.
    """
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        exe = executable or sys.executable
        return subprocess.list2cmdline([exe])
    exe = executable or sys.executable
    exe_path = Path(exe)
    pythonw = exe_path.with_name("pythonw.exe")
    gui_exe = str(pythonw) if pythonw.exists() else exe
    script = script_path or str(Path(__file__).resolve().parent / "caffeinate_bar.py")
    return subprocess.list2cmdline([gui_exe, script])


def is_launch_at_login_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
        return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_launch_at_login(enabled: bool, command: str | None = None) -> None:
    import winreg

    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
    ) as key:
        if enabled:
            winreg.SetValueEx(
                key,
                VALUE_NAME,
                0,
                winreg.REG_SZ,
                command if command is not None else build_startup_command(),
            )
        else:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass
