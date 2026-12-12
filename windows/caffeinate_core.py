"""Platform-independent core logic for CaffeinateBar (Windows port).

This mirrors the Swift ``CaffeinateBarCore`` module:

* ``CaffeinateFlags``  -- which sleeps to prevent (``-d/-i/-m/-s`` on macOS)
* ``TimerPreset``      -- indefinite / 15m / 30m / 1h / 2h / 4h
* ``CaffeinatePreferences`` -- persisted settings (JSON instead of UserDefaults)
* ``CaffeinateController``  -- session lifecycle, countdown, flag updates

The macOS app shells out to ``/usr/bin/caffeinate``; on Windows the keep-awake
assertion is held in-process via ``SetThreadExecutionState``, so the launcher
abstraction swaps a child process for an execution-state handle. Everything
else (presets, countdown, error surfacing, flag-restart behaviour) is kept
identical so the behaviour matches the original app.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Optional, Protocol

# --- Win32 execution-state constants (kernel32.dll) -------------------------
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
ES_CONTINUOUS = 0x80000000


@dataclass
class CaffeinateFlags:
    """Which idle sleeps to prevent.

    Mapping from the macOS ``caffeinate`` flags:

    * ``prevent_display_sleep``  (``-d``) -> ``ES_DISPLAY_REQUIRED``
    * ``prevent_idle_system_sleep`` (``-i``) -> ``ES_SYSTEM_REQUIRED``
    * ``prevent_disk_sleep`` (``-m``) -> no direct Win32 equivalent; Windows
      manages disk idle timeout via the power plan, not execution state.
      The flag is kept for parity and recorded in settings, but it does not
      change the execution state.
    * ``prevent_ac_system_sleep`` (``-s``) -> also ``ES_SYSTEM_REQUIRED``;
      Win32 has no AC-only execution state, so this maps to the same bit
      as the idle-system flag.
    """

    prevent_display_sleep: bool = True
    prevent_idle_system_sleep: bool = True
    prevent_disk_sleep: bool = True
    prevent_ac_system_sleep: bool = True

    @classmethod
    def default(cls) -> "CaffeinateFlags":
        return cls(True, True, True, True)

    @property
    def flag_argument(self) -> str:
        """Compact macOS-style flag string, e.g. ``-dims`` (falls back to ``-i``)."""
        chars = ""
        if self.prevent_display_sleep:
            chars += "d"
        if self.prevent_idle_system_sleep:
            chars += "i"
        if self.prevent_disk_sleep:
            chars += "m"
        if self.prevent_ac_system_sleep:
            chars += "s"
        if not chars:
            chars = "i"
        return "-" + chars

    @property
    def enabled_count(self) -> int:
        return sum(
            [
                self.prevent_display_sleep,
                self.prevent_idle_system_sleep,
                self.prevent_disk_sleep,
                self.prevent_ac_system_sleep,
            ]
        )

    def execution_state_flags(self) -> int:
        """Win32 execution-state bits (without ``ES_CONTINUOUS``) for these flags.

        Falls back to ``ES_SYSTEM_REQUIRED`` when nothing is selected,
        mirroring the macOS fallback to ``-i``.
        """
        bits = 0
        if self.prevent_display_sleep:
            bits |= ES_DISPLAY_REQUIRED
        if self.prevent_idle_system_sleep or self.prevent_ac_system_sleep:
            bits |= ES_SYSTEM_REQUIRED
        if bits == 0:
            bits = ES_SYSTEM_REQUIRED
        return bits

    def windows_flag_names(self) -> list[str]:
        bits = self.execution_state_flags()
        names = []
        if bits & ES_DISPLAY_REQUIRED:
            names.append("ES_DISPLAY_REQUIRED")
        if bits & ES_SYSTEM_REQUIRED:
            names.append("ES_SYSTEM_REQUIRED")
        return names

    def build_arguments(self, watch_pid: int, timeout_seconds: Optional[int] = None) -> list[str]:
        """CLI arguments the macOS app would pass to ``caffeinate`` (kept for parity/tests)."""
        args = [self.flag_argument]
        if timeout_seconds is not None and timeout_seconds > 0:
            args += ["-t", str(timeout_seconds)]
        args += ["-w", str(watch_pid)]
        return args

    def to_dict(self) -> dict:
        return {
            "prevent_display_sleep": self.prevent_display_sleep,
            "prevent_idle_system_sleep": self.prevent_idle_system_sleep,
            "prevent_disk_sleep": self.prevent_disk_sleep,
            "prevent_ac_system_sleep": self.prevent_ac_system_sleep,
        }

    @classmethod
    def from_dict(cls, data: object) -> "CaffeinateFlags":
        if not isinstance(data, dict):
            return cls.default()
        return cls(
            prevent_display_sleep=bool(data.get("prevent_display_sleep", True)),
            prevent_idle_system_sleep=bool(data.get("prevent_idle_system_sleep", True)),
            prevent_disk_sleep=bool(data.get("prevent_disk_sleep", True)),
            prevent_ac_system_sleep=bool(data.get("prevent_ac_system_sleep", True)),
        )


class TimerPreset(Enum):
    INDEFINITE = "indefinite"
    MINUTES_15 = "15m"
    MINUTES_30 = "30m"
    HOURS_1 = "1h"
    HOURS_2 = "2h"
    HOURS_4 = "4h"

    @property
    def duration_seconds(self) -> Optional[int]:
        return {
            TimerPreset.INDEFINITE: None,
            TimerPreset.MINUTES_15: 15 * 60,
            TimerPreset.MINUTES_30: 30 * 60,
            TimerPreset.HOURS_1: 60 * 60,
            TimerPreset.HOURS_2: 2 * 60 * 60,
            TimerPreset.HOURS_4: 4 * 60 * 60,
        }[self]

    @property
    def title(self) -> str:
        return {
            TimerPreset.INDEFINITE: "Indefinite",
            TimerPreset.MINUTES_15: "15 Minutes",
            TimerPreset.MINUTES_30: "30 Minutes",
            TimerPreset.HOURS_1: "1 Hour",
            TimerPreset.HOURS_2: "2 Hours",
            TimerPreset.HOURS_4: "4 Hours",
        }[self]

    @property
    def storage_key(self) -> str:
        return self.value

    @classmethod
    def from_storage_key(cls, key: Optional[str]) -> "TimerPreset":
        for preset in cls:
            if preset.storage_key == key:
                return preset
        return cls.INDEFINITE


def format_remaining_time(total_seconds: int) -> str:
    clamped = max(0, total_seconds)
    hours, rem = divmod(clamped, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def format_compact_time(total_seconds: int) -> str:
    clamped = max(0, total_seconds)
    hours, rem = divmod(clamped, 3600)
    minutes = rem // 60
    if hours > 0:
        return f"{hours}h{minutes}m" if minutes > 0 else f"{hours}h"
    if minutes > 0:
        return f"{minutes}m"
    return f"{clamped}s"


def default_settings_path() -> Path:
    """``%APPDATA%\\CaffeinateBar\\settings.json`` (falls back to ``~/.caffeinatebar``)."""
    import os

    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "CaffeinateBar" / "settings.json"
    return Path.home() / ".caffeinatebar" / "settings.json"


class CaffeinatePreferences:
    """Persistent preferences backed by a JSON file (UserDefaults equivalent)."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path is not None else default_settings_path()
        self._data: dict = {}
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._data = loaded
        except Exception:
            self._data = {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass

    @property
    def flags(self) -> CaffeinateFlags:
        return CaffeinateFlags.from_dict(self._data.get("flags"))

    @flags.setter
    def flags(self, value: CaffeinateFlags) -> None:
        self._data["flags"] = value.to_dict()
        self._save()

    @property
    def preset(self) -> TimerPreset:
        return TimerPreset.from_storage_key(self._data.get("preset"))

    @preset.setter
    def preset(self, value: TimerPreset) -> None:
        self._data["preset"] = value.storage_key
        self._save()

    @property
    def activate_on_launch(self) -> bool:
        return bool(self._data.get("activate_on_launch", True))

    @activate_on_launch.setter
    def activate_on_launch(self, value: bool) -> None:
        self._data["activate_on_launch"] = bool(value)
        self._save()


class AwakeHandle(Protocol):
    """A held keep-awake assertion (child process on macOS, execution state here)."""

    @property
    def is_running(self) -> bool: ...

    def terminate(self) -> None: ...


class AwakeLauncher(Protocol):
    def launch(self, flags: CaffeinateFlags) -> AwakeHandle: ...


@dataclass
class _NullHandle:
    active: bool = True

    @property
    def is_running(self) -> bool:
        return self.active

    def terminate(self) -> None:
        self.active = False


class CaffeinateController:
    """Manages keep-awake lifecycle, assertion flags, and optional countdown.

    Mirrors the Swift controller: ``activate``/``deactivate``/``toggle``,
    flag updates restart the session keeping the remaining time, launch
    failures surface in ``last_error``, and ``tick()`` advances the
    countdown (driven by the tray timer on Windows instead of a RunLoop
    timer). There is no ``-w <pid>`` watch-child on Windows: the execution
    state is held by this process's thread and the OS releases it
    automatically when the process exits.
    """

    def __init__(
        self,
        launcher: AwakeLauncher,
        preferences: Optional[CaffeinatePreferences] = None,
    ):
        self._launcher = launcher
        self._preferences = preferences or CaffeinatePreferences()
        self._handle: Optional[AwakeHandle] = None
        self.is_active: bool = False
        self.remaining_seconds: Optional[int] = None
        self.flags: CaffeinateFlags = self._preferences.flags
        self.selected_preset: TimerPreset = self._preferences.preset
        self.last_error: Optional[str] = None
        self.on_state_changed: Optional[Callable[[], None]] = None

    @property
    def preferences(self) -> CaffeinatePreferences:
        return self._preferences

    @property
    def active_command_description(self) -> str:
        names = " | ".join(self.flags.windows_flag_names())
        return f"SetThreadExecutionState(ES_CONTINUOUS | {names})"

    def _notify(self) -> None:
        if self.on_state_changed is not None:
            self.on_state_changed()

    def activate(self, preset: Optional[TimerPreset] = None) -> None:
        target = preset if preset is not None else self.selected_preset
        self.selected_preset = target
        self._preferences.preset = target
        self._start_session(target.duration_seconds)

    def activate_for_seconds(self, seconds: int) -> None:
        """Start a one-off session without changing the saved preset (CLI headless mode)."""
        self._start_session(seconds)

    def deactivate(self) -> None:
        if self._handle is not None:
            handle, self._handle = self._handle, None
            handle.terminate()
        self.remaining_seconds = None
        self.is_active = False
        self.last_error = None
        self._notify()

    def toggle(self) -> None:
        if self.is_active:
            self.deactivate()
        else:
            self.activate()

    def update_flags(self, new_flags: CaffeinateFlags) -> None:
        if new_flags == self.flags:
            return
        self.flags = new_flags
        self._preferences.flags = new_flags
        if self.is_active:
            self._start_session(self.remaining_seconds)
        else:
            self._notify()

    def tick(self) -> None:
        """Advance the countdown by one second; called by the UI timer / CLI loop."""
        if not self.is_active or self.remaining_seconds is None:
            return
        if self.remaining_seconds <= 1:
            self.deactivate()
        else:
            self.remaining_seconds -= 1
            self._notify()

    # Unexpected-exit equivalent (used by tests / future launchers).
    def handle_unexpected_exit(self) -> None:
        if self._handle is None:
            return
        self._handle = None
        self.is_active = False
        self.remaining_seconds = None
        self._notify()

    def _start_session(self, duration_seconds: Optional[int]) -> None:
        if self._handle is not None:
            handle, self._handle = self._handle, None
            handle.terminate()
        try:
            self._handle = self._launcher.launch(self.flags)
        except Exception as exc:  # surfaced to the UI like the Swift controller
            self._handle = None
            self.is_active = False
            self.remaining_seconds = None
            self.last_error = str(exc) or exc.__class__.__name__
            self._notify()
            return
        self.is_active = True
        self.remaining_seconds = duration_seconds
        self.last_error = None
        self._notify()

