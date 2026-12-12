"""CaffeinateBar for Windows -- system-tray keep-awake utility.

A native-feeling tray app mirroring the macOS menu-bar app: click the coffee
cup in the system tray to open the menu, double-click to toggle. Instead of
shelling out to ``caffeinate``, it holds a Win32 execution-state assertion
(``SetThreadExecutionState``) for as long as it is active.

Runs on stock Python 3.10+ with no third-party packages:

    python caffeinate_bar.py            # tray app
    python caffeinate_bar.py --headless --minutes 30
    python caffeinate_bar.py --self-test

Or run the packaged build: see build.ps1 (PyInstaller -> CaffeinateBar.exe).
"""

from __future__ import annotations

import argparse
import ctypes
import sys
import time
import traceback
from pathlib import Path

from caffeinate_core import (
    CaffeinateController,
    CaffeinateFlags,
    CaffeinatePreferences,
    TimerPreset,
    format_compact_time,
    format_remaining_time,
)
from execution_state import WindowsExecutionStateLauncher, set_execution_state, clear_execution_state
import startup as startup_mod

APP_NAME = "CaffeinateBar"
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
ASSETS_DIR = BASE_DIR / "assets"
ICON_ACTIVE = ASSETS_DIR / "caffeinate_active.ico"
ICON_INACTIVE = ASSETS_DIR / "caffeinate_inactive.ico"

CLASS_NAME = "CaffeinateBarTrayWindow"
TRAY_ICON_ID = 1
WM_TRAY_CALLBACK = 0x0400 + 20
TIMER_ID = 1

# Menu command ids -----------------------------------------------------------
CMD_TOGGLE = 1001
CMD_PRESET_BASE = 1100  # + index into TimerPreset
CMD_FLAG_BASE = 1200  # + 0..3
CMD_ACTIVATE_ON_LAUNCH = 1301
CMD_LAUNCH_AT_LOGIN = 1302
CMD_COPY_COMMAND = 1303
CMD_QUIT = 1304

# Win32 constants ------------------------------------------------------------
MF_STRING = 0x0000
MF_GRAYED = 0x0001
MF_CHECKED = 0x0008
MF_POPUP = 0x0010
MF_SEPARATOR = 0x0800
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002
NIF_MESSAGE = 0x0001
NIF_ICON = 0x0002
NIF_TIP = 0x0004
NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
WM_DESTROY = 0x0002
WM_TIMER = 0x0113
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_LBUTTONDBLCLK = 0x0203
WM_CONTEXTMENU = 0x007B
ERROR_ALREADY_EXISTS = 183


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class GUID(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_ulong),
        ("data2", ctypes.c_ushort),
        ("data3", ctypes.c_ushort),
        ("data4", ctypes.c_ubyte * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("hWnd", ctypes.c_void_p),
        ("uID", ctypes.c_uint32),
        ("uFlags", ctypes.c_uint32),
        ("uCallbackMessage", ctypes.c_uint32),
        ("hIcon", ctypes.c_void_p),
        ("szTip", ctypes.c_wchar * 128),
        ("dwState", ctypes.c_uint32),
        ("dwStateMask", ctypes.c_uint32),
        ("szInfo", ctypes.c_wchar * 256),
        ("uVersion", ctypes.c_uint32),
        ("szInfoTitle", ctypes.c_wchar * 64),
        ("dwInfoFlags", ctypes.c_uint32),
        ("guidItem", GUID),
        ("hBalloonIcon", ctypes.c_void_p),
    ]


WNDPROC_TYPE = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", ctypes.c_uint),
        ("lpfnWndProc", WNDPROC_TYPE),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", ctypes.c_void_p),
        ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p),
        ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", ctypes.c_wchar_p),
        ("lpszClassName", ctypes.c_wchar_p),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_void_p),
        ("lParam", ctypes.c_void_p),
        ("time", ctypes.c_ulong),
        ("pt", POINT),
        ("lPrivate", ctypes.c_ulong),
    ]


def _load_user32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.LoadImageW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.LoadIconW.restype = ctypes.c_void_p
    user32.LoadIconW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    user32.TrackPopupMenu.restype = ctypes.c_uint
    user32.TrackPopupMenu.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    user32.AppendMenuW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p]
    user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.RegisterWindowMessageW.restype = ctypes.c_uint
    user32.RegisterWindowMessageW.argtypes = [ctypes.c_wchar_p]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    user32.CreatePopupMenu.restype = ctypes.c_void_p
    user32.DestroyMenu.argtypes = [ctypes.c_void_p]
    user32.DestroyWindow.argtypes = [ctypes.c_void_p]
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    user32.SetTimer.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_void_p]
    user32.KillTimer.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    user32.MessageBoxW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.CreateWindowExW.argtypes = [
        ctypes.c_ulong,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    return user32


def _load_icon(user32, path: Path):
    """Load an .ico file, falling back to the stock application icon."""
    if path.exists():
        handle = user32.LoadImageW(None, str(path), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        if handle:
            return handle
    return user32.LoadIconW(None, ctypes.cast(ctypes.c_void_p(32512), ctypes.c_wchar_p))


def copy_text_to_clipboard(hwnd, text: str) -> bool:
    """Copy text via the Win32 clipboard (CF_UNICODETEXT)."""
    user32 = _load_user32()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(hwnd):
        return False
    try:
        user32.EmptyClipboard()
        payload = (text + "\0").encode("utf-16-le")
        handle = kernel32.GlobalAlloc(0x0002, len(payload))  # GMEM_MOVEABLE
        if not handle:
            return False
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return False
        ctypes.memmove(ptr, payload, len(payload))
        kernel32.GlobalUnlock(handle)
        return bool(user32.SetClipboardData(13, handle))  # CF_UNICODETEXT; OS owns handle now
    finally:
        user32.CloseClipboard()


class TrayApp:
    def __init__(self, preferences: CaffeinatePreferences, activate_on_launch: bool | None = None):
        self.preferences = preferences
        self.controller = CaffeinateController(
            launcher=WindowsExecutionStateLauncher(), preferences=preferences
        )
        self.controller.on_state_changed = self.refresh_ui
        self._activate_on_launch_override = activate_on_launch

        self._user32 = _load_user32()
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._shell32.Shell_NotifyIconW.argtypes = [ctypes.c_uint, ctypes.POINTER(NOTIFYICONDATAW)]
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        self._kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]

        self._hwnd = None
        self._wndproc = WNDPROC_TYPE(self._window_proc)  # keep alive for process lifetime
        self._icon_active = _load_icon(self._user32, ICON_ACTIVE)
        self._icon_inactive = _load_icon(self._user32, ICON_INACTIVE)
        self._timer_running = False
        self._taskbar_created_msg = self._user32.RegisterWindowMessageW("TaskbarCreated")
        self._mutex_handle = None

    # -- window ---------------------------------------------------------
    def _window_proc(self, hwnd, msg, w_param, l_param):
        try:
            if msg == WM_TRAY_CALLBACK:
                mouse_msg = l_param & 0xFFFF
                if mouse_msg in (WM_LBUTTONUP, WM_RBUTTONUP, WM_CONTEXTMENU):
                    self.show_menu()
                elif mouse_msg == WM_LBUTTONDBLCLK:
                    self.controller.toggle()
                return 0
            if msg == WM_TIMER and w_param == TIMER_ID:
                self.controller.tick()
                return 0
            if self._taskbar_created_msg and msg == self._taskbar_created_msg:
                self._add_tray_icon()
                return 0
            if msg == WM_DESTROY:
                self._user32.PostQuitMessage(0)
                return 0
        except Exception:
            traceback.print_exc()
        return self._user32.DefWindowProcW(hwnd, msg, w_param, l_param)

    def create_window(self) -> bool:
        self._user32.RegisterClassW.restype = ctypes.c_ushort
        self._user32.CreateWindowExW.restype = ctypes.c_void_p
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = self._kernel32.GetModuleHandleW(None)
        wc.lpszClassName = CLASS_NAME
        if not self._user32.RegisterClassW(ctypes.byref(wc)):
            if ctypes.get_last_error() != 183:  # class already registered
                return False
        self._hwnd = self._user32.CreateWindowExW(
            0, CLASS_NAME, APP_NAME, 0, 0, 0, 0, 0, None, None, wc.hInstance, None
        )
        return bool(self._hwnd)

    # -- tray icon --------------------------------------------------------
    def _current_icon(self):
        return self._icon_active if self.controller.is_active else self._icon_inactive

    def _icon_data(self) -> NOTIFYICONDATAW:
        data = NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        data.hWnd = self._hwnd
        data.uID = TRAY_ICON_ID
        data.hIcon = self._current_icon()
        data.szTip = self.tooltip_text()[:127]
        return data

    def _add_tray_icon(self) -> None:
        data = self._icon_data()
        data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage = WM_TRAY_CALLBACK
        self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data))

    def _modify_tray_icon(self) -> None:
        data = self._icon_data()
        data.uFlags = NIF_ICON | NIF_TIP
        self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data))

    def _remove_tray_icon(self) -> None:
        data = self._icon_data()
        self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(data))

    def status_text(self) -> str:
        c = self.controller
        if c.is_active:
            if c.remaining_seconds is not None:
                return f"Awake ({c.flags.flag_argument}) \u2014 {format_remaining_time(c.remaining_seconds)}"
            return f"Awake Indefinitely ({c.flags.flag_argument})"
        return "Inactive \u2014 PC can sleep"

    def tooltip_text(self) -> str:
        c = self.controller
        if c.is_active:
            text = f"CaffeinateBar: Awake ({c.flags.flag_argument})"
            if c.remaining_seconds is not None:
                text += f" \u2014 {format_compact_time(c.remaining_seconds)} remaining"
        else:
            text = "CaffeinateBar: Sleeping normally"
        return text + "\nDouble-click to toggle"

    # -- state refresh / timer --------------------------------------------
    def refresh_ui(self) -> None:
        if self._hwnd:
            self._modify_tray_icon()
            want_timer = self.controller.is_active and self.controller.remaining_seconds is not None
            if want_timer and not self._timer_running:
                self._user32.SetTimer(self._hwnd, TIMER_ID, 1000, None)
                self._timer_running = True
            elif not want_timer and self._timer_running:
                self._user32.KillTimer(self._hwnd, TIMER_ID)
                self._timer_running = False

    # -- context menu -------------------------------------------------------
    def _append(self, menu, flags, item_id, text):
        item = ctypes.cast(item_id, ctypes.c_void_p) if isinstance(item_id, int) else item_id
        self._user32.AppendMenuW(menu, flags, item, text)

    def _checked(self, is_checked: bool) -> int:
        return MF_STRING | (MF_CHECKED if is_checked else 0)

    def build_menu(self):
        c = self.controller
        flags = c.flags
        menu = self._user32.CreatePopupMenu()
        self._append(menu, MF_STRING | MF_GRAYED, 1000, self.status_text())
        if c.last_error:
            self._append(menu, MF_STRING | MF_GRAYED, 1000, f"Error: {c.last_error}")
        toggle_title = "Allow Sleep" if c.is_active else f"Keep PC Awake ({flags.flag_argument})"
        self._append(menu, MF_STRING, CMD_TOGGLE, toggle_title)
        self._append(menu, MF_SEPARATOR, 0, None)

        duration_menu = self._user32.CreatePopupMenu()
        for index, preset in enumerate(TimerPreset):
            self._append(
                duration_menu,
                self._checked(preset == c.selected_preset),
                CMD_PRESET_BASE + index,
                preset.title,
            )
        self._append(menu, MF_POPUP, duration_menu, "Duration")

        flags_menu = self._user32.CreatePopupMenu()
        can_disable_one = flags.enabled_count > 1
        flag_specs = [
            ("Prevent Display Sleep (ES_DISPLAY_REQUIRED)", flags.prevent_display_sleep),
            ("Prevent Idle System Sleep (ES_SYSTEM_REQUIRED)", flags.prevent_idle_system_sleep),
            ("Prevent Disk Sleep (no Win32 API)", flags.prevent_disk_sleep),
            ("Prevent System Sleep on AC (ES_SYSTEM_REQUIRED)", flags.prevent_ac_system_sleep),
        ]
        for index, (title, is_on) in enumerate(flag_specs):
            item_flags = self._checked(is_on)
            if is_on and not can_disable_one:
                item_flags |= MF_GRAYED
            self._append(flags_menu, item_flags, CMD_FLAG_BASE + index, title)
        self._append(menu, MF_POPUP, flags_menu, "Caffeinate Flags")

        self._append(menu, MF_SEPARATOR, 0, None)
        self._append(
            menu,
            self._checked(self.preferences.activate_on_launch),
            CMD_ACTIVATE_ON_LAUNCH,
            "Activate on App Launch",
        )
        try:
            login_enabled = startup_mod.is_launch_at_login_enabled()
        except Exception:
            login_enabled = False
        self._append(menu, self._checked(login_enabled), CMD_LAUNCH_AT_LOGIN, "Launch at Login")
        self._append(menu, MF_SEPARATOR, 0, None)
        self._append(menu, MF_STRING, CMD_COPY_COMMAND, "Copy Equivalent Command")
        self._append(menu, MF_STRING, CMD_QUIT, "Quit CaffeinateBar")
        return menu

    def show_menu(self) -> None:
        menu = self.build_menu()
        try:
            point = POINT()
            self._user32.GetCursorPos(ctypes.byref(point))
            # TrackPopupMenu requires the owner window to be foregrounded,
            # and a follow-up WM_NULL so the menu dismisses correctly.
            self._user32.SetForegroundWindow(self._hwnd)
            command = self._user32.TrackPopupMenu(
                menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, point.x, point.y, 0, self._hwnd, None
            )
            self._user32.PostMessageW(self._hwnd, 0, 0, 0)  # WM_NULL
            if command:
                self.dispatch_command(command)
        finally:
            self._user32.DestroyMenu(menu)

    def _toggle_flag(self, index: int) -> None:
        flags = self.controller.flags
        updated = CaffeinateFlags(
            prevent_display_sleep=flags.prevent_display_sleep,
            prevent_idle_system_sleep=flags.prevent_idle_system_sleep,
            prevent_disk_sleep=flags.prevent_disk_sleep,
            prevent_ac_system_sleep=flags.prevent_ac_system_sleep,
        )
        names = [
            "prevent_display_sleep",
            "prevent_idle_system_sleep",
            "prevent_disk_sleep",
            "prevent_ac_system_sleep",
        ]
        setattr(updated, names[index], not getattr(updated, names[index]))
        self.controller.update_flags(updated)

    def dispatch_command(self, command: int) -> None:
        c = self.controller
        if command == CMD_TOGGLE:
            c.toggle()
        elif CMD_PRESET_BASE <= command < CMD_PRESET_BASE + len(TimerPreset):
            preset = list(TimerPreset)[command - CMD_PRESET_BASE]
            c.activate(preset)
        elif CMD_FLAG_BASE <= command < CMD_FLAG_BASE + 4:
            self._toggle_flag(command - CMD_FLAG_BASE)
        elif command == CMD_ACTIVATE_ON_LAUNCH:
            self.preferences.activate_on_launch = not self.preferences.activate_on_launch
            self.refresh_ui()
        elif command == CMD_LAUNCH_AT_LOGIN:
            try:
                startup_mod.set_launch_at_login(not startup_mod.is_launch_at_login_enabled())
            except Exception as exc:
                c.last_error = f"Launch at Login update failed: {exc}"
            self.refresh_ui()
        elif command == CMD_COPY_COMMAND:
            copy_text_to_clipboard(self._hwnd, c.active_command_description)
        elif command == CMD_QUIT:
            self.controller.deactivate()
            self._user32.DestroyWindow(self._hwnd)

    # -- lifecycle ----------------------------------------------------------
    def acquire_single_instance(self) -> bool:
        self._kernel32.CreateMutexW.restype = ctypes.c_void_p
        self._kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        self._mutex_handle = self._kernel32.CreateMutexW(None, False, r"Local\CaffeinateBarTray")
        if not self._mutex_handle:
            return False
        return ctypes.get_last_error() != ERROR_ALREADY_EXISTS

    def run(self) -> int:
        if not self.acquire_single_instance():
            self._user32.MessageBoxW(
                None,
                "CaffeinateBar is already running (look for the coffee cup in the system tray).",
                APP_NAME,
                0x00000040,  # MB_ICONINFORMATION
            )
            return 0
        if not self.create_window():
            raise RuntimeError("Failed to create the tray window")
        self._add_tray_icon()
        try:
            should_activate = (
                self._activate_on_launch_override
                if self._activate_on_launch_override is not None
                else self.preferences.activate_on_launch
            )
            if should_activate:
                self.controller.activate()
            else:
                self.refresh_ui()
            msg = MSG()
            while self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                self._user32.TranslateMessage(ctypes.byref(msg))
                self._user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self.controller.deactivate()
            self._remove_tray_icon()
            if self._timer_running:
                self._user32.KillTimer(self._hwnd, TIMER_ID)
        return 0


def run_headless(preferences, preset, flags):
    """Blocking CLI mode: hold the assertion on this thread until the timer ends."""
    controller = CaffeinateController(
        launcher=WindowsExecutionStateLauncher(), preferences=preferences
    )
    if flags is not None:
        controller.flags = flags
    controller.activate(preset)
    if not controller.is_active:
        print(f"error: failed to activate keep-awake: {controller.last_error}", file=sys.stderr)
        return 1
    last_remaining = object()
    try:
        print(f"CaffeinateBar awake: {controller.active_command_description}", flush=True)
        while controller.is_active:
            time.sleep(1)
            controller.tick()
            if controller.remaining_seconds != last_remaining:
                last_remaining = controller.remaining_seconds
                if controller.remaining_seconds is not None:
                    print(f"remaining {format_remaining_time(controller.remaining_seconds)}", flush=True)
    except KeyboardInterrupt:
        print("\ninterrupted, releasing keep-awake assertion", flush=True)
    finally:
        controller.deactivate()
    print("CaffeinateBar: keep-awake released")
    return 0


def run_self_test() -> int:
    flags = CaffeinateFlags.default()
    bits = flags.execution_state_flags()
    set_execution_state(bits)
    try:
        print(f"SetThreadExecutionState(ES_CONTINUOUS | 0x{bits:x}) ... OK")
        print(f"flags: {flags.flag_argument} -> {', '.join(flags.windows_flag_names())}")
    finally:
        clear_execution_state()
    print("clear_execution_state() ... OK")
    user32 = _load_user32()
    for path in (ICON_ACTIVE, ICON_INACTIVE):
        handle = _load_icon(user32, path)
        print(f"icon {path.name}: {'OK' if handle else 'FAILED'}")
        if not handle:
            return 1
    print("self-test passed")
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="CaffeinateBar",
        description="Keep this PC awake from the system tray (Windows port of the macOS app).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless", action="store_true", help="run in the console instead of the tray")
    mode.add_argument("--self-test", action="store_true", help="verify the keep-awake API and icons, then exit")
    parser.add_argument("--minutes", type=int, default=None, help="keep awake for N minutes (headless)")
    parser.add_argument("--seconds", type=int, default=None, help="keep awake for N seconds (headless)")
    parser.add_argument("--indefinite", action="store_true", help="keep awake until stopped (headless default)")
    parser.add_argument(
        "--no-activate-on-launch",
        action="store_true",
        help="start inactive even if the saved preference says otherwise",
    )
    parser.add_argument("--settings", type=Path, default=None, help="settings.json path override")
    return parser.parse_args(argv)


def preset_from_args(args) -> TimerPreset:
    if args.seconds is not None:
        # Headless durations need not be one of the tray presets; model them
        # by activating with the closest preset then overriding remaining.
        return TimerPreset.INDEFINITE
    if args.minutes is not None:
        for preset in TimerPreset:
            if preset.duration_seconds == args.minutes * 60:
                return preset
        return TimerPreset.INDEFINITE
    return TimerPreset.INDEFINITE


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.self_test:
        return run_self_test()
    preferences = CaffeinatePreferences(args.settings)
    if args.headless:
        preset = preset_from_args(args)
        # Custom durations: run_headless activates the preset first, so patch
        # the remaining time via a short-lived controller subclass is overkill;
        # instead, seconds/minutes that match a preset use it directly, and
        # arbitrary durations are handled by ticking from a custom start.
        if args.seconds is not None or (
            args.minutes is not None and preset is TimerPreset.INDEFINITE
        ):
            seconds = args.seconds if args.seconds is not None else args.minutes * 60
            return _run_headless_seconds(preferences, seconds)
        return run_headless(preferences, preset, None)
    override = False if args.no_activate_on_launch else None
    app = TrayApp(preferences, activate_on_launch=override)
    return app.run()


def _run_headless_seconds(preferences, seconds: int) -> int:
    controller = CaffeinateController(
        launcher=WindowsExecutionStateLauncher(), preferences=preferences
    )
    controller.activate_for_seconds(seconds)
    if not controller.is_active:
        print(f"error: failed to activate keep-awake: {controller.last_error}", file=sys.stderr)
        return 1
    try:
        print(f"CaffeinateBar awake for {format_remaining_time(seconds)} (headless)", flush=True)
        while controller.is_active:
            time.sleep(1)
            controller.tick()
    except KeyboardInterrupt:
        print("\ninterrupted, releasing keep-awake assertion", flush=True)
    finally:
        controller.deactivate()
    print("CaffeinateBar: keep-awake released")
    return 0


if __name__ == "__main__":
    if sys.platform != "win32":
        print(
            "CaffeinateBar's Windows port needs Windows. "
            "On macOS, use the original Swift app (see ../README.md).",
            file=sys.stderr,
        )
        raise SystemExit(2)
    raise SystemExit(main())



