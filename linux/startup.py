"""Launch-at-login for Linux via an XDG autostart .desktop entry.

Equivalent of the macOS ``SMAppService`` registration and the Windows
``Run`` key: a ``caffeinate-bar.desktop`` file in
``$XDG_CONFIG_HOME/autostart`` that desktop environments run at login.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

AUTOSTART_FILENAME = "caffeinate-bar.desktop"


def autostart_dir(config_home=None):
    if config_home is not None:
        return Path(config_home) / "autostart"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "autostart"
    return Path.home() / ".config" / "autostart"


def autostart_path(config_home=None):
    return autostart_dir(config_home) / AUTOSTART_FILENAME


def build_startup_command(script_path=None):
    """Exec line for the autostart entry (python3 + this app's entry point)."""
    script = script_path or str(Path(__file__).resolve().parent / "caffeinate_bar.py")
    python = shutil.which("python3") or sys.executable
    return "{0} {1}".format(python, script)


def build_desktop_entry(exec_command):
    """Pure .desktop file builder (unit-testable)."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=CaffeinateBar\n"
        "Comment=Keep this computer awake (system tray)\n"
        "Exec={0}\n"
        "Icon=caffeinate-bar\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        "X-GNOME-Autostart-enabled=true\n"
    ).format(exec_command)


def is_launch_at_login_enabled(config_home=None):
    return autostart_path(config_home).exists()


def set_launch_at_login(enabled, config_home=None, exec_command=None):
    path = autostart_path(config_home)
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        command = exec_command or build_startup_command()
        path.write_text(build_desktop_entry(command), encoding="utf-8")
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
