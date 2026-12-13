"""CaffeinateBar for Linux -- tray/headless keep-awake utility.

The Linux port of the macOS menu-bar app. Instead of ``/usr/bin/caffeinate``
it holds a systemd logind inhibitor lock (``systemd-inhibit --mode=block``)
for as long as it is active.

    python3 caffeinate_bar.py            # tray app (needs a desktop + AppIndicator)
    python3 caffeinate_bar.py --headless --minutes 30
    python3 caffeinate_bar.py --self-test

The tray UI uses Gtk3/AppIndicator when available; the headless CLI works
on any systemd machine, including servers over SSH. Python 3.9+, stdlib
only (Gtk is loaded lazily and only for tray mode).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from caffeinate_core import (
    CaffeinateController,
    CaffeinateFlags,
    CaffeinatePreferences,
    TimerPreset,
    format_remaining_time,
)
from linux_awake import SystemdInhibitLauncher
import startup as startup_mod

APP_NAME = "CaffeinateBar"
BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"


def run_headless(preferences, preset, seconds_override=None):
    """Blocking CLI mode: hold the inhibitor lock until the timer ends."""
    controller = CaffeinateController(
        launcher=SystemdInhibitLauncher(), preferences=preferences
    )
    if seconds_override is not None:
        controller.activate_for_seconds(seconds_override)
    else:
        controller.activate(preset)
    if not controller.is_active:
        print("error: failed to activate keep-awake: {0}".format(controller.last_error), file=sys.stderr)
        return 1
    last_remaining = object()
    try:
        print("CaffeinateBar awake: {0}".format(controller.active_command_description), flush=True)
        while controller.is_active:
            time.sleep(1)
            controller.tick()
            if controller.remaining_seconds != last_remaining:
                last_remaining = controller.remaining_seconds
                if controller.remaining_seconds is not None:
                    print("remaining {0}".format(format_remaining_time(controller.remaining_seconds)), flush=True)
    except KeyboardInterrupt:
        print("\ninterrupted, releasing keep-awake lock", flush=True)
    finally:
        controller.deactivate()
    print("CaffeinateBar: keep-awake released")
    return 0


def run_self_test():
    flags = CaffeinateFlags.default()
    launcher = SystemdInhibitLauncher()
    handle = launcher.launch(flags)
    try:
        print("systemd-inhibit --what={0} ... OK (lock held)".format(":".join(flags.inhibit_what())))
        print("flags: {0}".format(flags.flag_argument))
        if not handle.is_running:
            print("self-test FAILED: inhibitor child not running", file=sys.stderr)
            return 1
    finally:
        handle.terminate()
    print("lock released ... OK")
    print("self-test passed")
    return 0


# --- Gtk tray (optional, loaded lazily) --------------------------------------

def _acquire_single_instance():
    """Non-blocking flock; second tray instance exits. Keeps fd open globally."""
    import fcntl
    import os

    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    lock_path = os.path.join(runtime, "caffeinatebar.lock")
    handle = open(lock_path, "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle  # must stay referenced for the process lifetime


def run_tray(preferences, activate_on_launch_override=None):
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("AppIndicator3", "0.1")
        from gi.repository import AppIndicator3, Gdk, GLib, Gtk
    except (ImportError, ValueError) as exc:
        print(
            "error: Gtk3/AppIndicator tray unavailable ({0}).\n"
            "Install python3-gi + gir1.2-appindicator3-0.1 (Debian/Ubuntu) "
            "or libappindicator-gtk3 (Fedora), or use --headless mode, "
            "which works on any systemd machine.".format(exc),
            file=sys.stderr,
        )
        return 2

    lock_handle = _acquire_single_instance()
    if lock_handle is None:
        print("CaffeinateBar tray is already running", file=sys.stderr)
        return 0

    controller = CaffeinateController(
        launcher=SystemdInhibitLauncher(), preferences=preferences
    )

    icon_name = lambda: "caffeinate-active" if controller.is_active else "caffeinate-inactive"  # noqa: E731

    indicator = AppIndicator3.Indicator.new(
        "caffeinatebar", icon_name(), AppIndicator3.IndicatorCategory.APPLICATION_STATUS
    )
    indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
    indicator.set_icon_theme_path(str(ASSETS_DIR))

    menu = Gtk.Menu()
    updating = {"value": False}

    status_item = Gtk.MenuItem(label="")
    status_item.set_sensitive(False)
    menu.append(status_item)

    toggle_item = Gtk.MenuItem(label="")
    toggle_item.connect("activate", lambda _w: controller.toggle())
    menu.append(toggle_item)
    menu.append(Gtk.SeparatorMenuItem())

    duration_menu = Gtk.Menu()
    preset_items = []
    for preset in TimerPreset:

        def on_preset(item, p=preset):
            if not updating["value"] and item.get_active():
                controller.activate(p)

        check = Gtk.CheckMenuItem(label=preset.title)
        check.connect("toggled", on_preset)
        duration_menu.append(check)
        preset_items.append((preset, check))
    duration_root = Gtk.MenuItem(label="Duration")
    duration_root.set_submenu(duration_menu)
    menu.append(duration_root)

    flags_menu = Gtk.Menu()
    flag_names = [
        "prevent_display_sleep",
        "prevent_idle_system_sleep",
        "prevent_disk_sleep",
        "prevent_ac_system_sleep",
    ]
    flag_labels = [
        "Prevent Display Sleep (idle)",
        "Prevent Idle System Sleep (idle:sleep)",
        "Prevent Disk Sleep (no logind API)",
        "Prevent System Sleep on AC (sleep)",
    ]
    flag_items = []
    for index, label in enumerate(flag_labels):

        def on_flag(item, idx=index):
            if updating["value"]:
                return
            current = controller.flags
            values = dict(
                prevent_display_sleep=current.prevent_display_sleep,
                prevent_idle_system_sleep=current.prevent_idle_system_sleep,
                prevent_disk_sleep=current.prevent_disk_sleep,
                prevent_ac_system_sleep=current.prevent_ac_system_sleep,
            )
            values[flag_names[idx]] = item.get_active()
            controller.update_flags(CaffeinateFlags(**values))

        check = Gtk.CheckMenuItem(label=label)
        check.connect("toggled", on_flag)
        flags_menu.append(check)
        flag_items.append(check)
    flags_root = Gtk.MenuItem(label="Caffeinate Flags")
    flags_root.set_submenu(flags_menu)
    menu.append(flags_root)

    menu.append(Gtk.SeparatorMenuItem())

    def on_activate_on_launch(item):
        if not updating["value"]:
            preferences.activate_on_launch = item.get_active()

    activate_item = Gtk.CheckMenuItem(label="Activate on App Launch")
    activate_item.connect("toggled", on_activate_on_launch)
    menu.append(activate_item)

    def on_launch_at_login(item):
        if updating["value"]:
            return
        try:
            startup_mod.set_launch_at_login(item.get_active())
        except Exception as exc:
            controller.last_error = "Launch at Login update failed: {0}".format(exc)
            refresh()

    login_item = Gtk.CheckMenuItem(label="Launch at Login")
    login_item.connect("toggled", on_launch_at_login)
    menu.append(login_item)

    menu.append(Gtk.SeparatorMenuItem())

    def on_copy(_item):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(
            controller.active_command_description, -1
        )

    copy_item = Gtk.MenuItem(label="Copy Equivalent Command")
    copy_item.connect("activate", on_copy)
    menu.append(copy_item)

    def on_quit(_item):
        controller.deactivate()
        Gtk.main_quit()

    quit_item = Gtk.MenuItem(label="Quit CaffeinateBar")
    quit_item.connect("activate", on_quit)
    menu.append(quit_item)

    menu.show_all()
    indicator.set_menu(menu)

    def status_text():
        c = controller
        if c.is_active:
            if c.remaining_seconds is not None:
                return "Awake ({0}) \u2014 {1}".format(
                    c.flags.flag_argument, format_remaining_time(c.remaining_seconds)
                )
            return "Awake Indefinitely ({0})".format(c.flags.flag_argument)
        return "Inactive \u2014 PC can sleep"

    def refresh():
        c = controller
        updating["value"] = True
        try:
            label = status_text()
            if c.last_error:
                label += "\nError: {0}".format(c.last_error)
            status_item.set_label(label)
            toggle_item.set_label(
                "Allow Sleep" if c.is_active else "Keep PC Awake ({0})".format(c.flags.flag_argument)
            )
            for preset, check in preset_items:
                check.set_active(preset == c.selected_preset)
            flag_values = [
                c.flags.prevent_display_sleep,
                c.flags.prevent_idle_system_sleep,
                c.flags.prevent_disk_sleep,
                c.flags.prevent_ac_system_sleep,
            ]
            can_disable_one = c.flags.enabled_count > 1
            for check, value in zip(flag_items, flag_values):
                check.set_active(value)
                check.set_sensitive((not value) or can_disable_one)
            activate_item.set_active(preferences.activate_on_launch)
            try:
                login_item.set_active(startup_mod.is_launch_at_login_enabled())
            except Exception:
                login_item.set_active(False)
            indicator.set_icon_full(icon_name(), status_text())
            set_tooltip = getattr(indicator, "set_tooltip_text", None)
            if set_tooltip is not None:
                set_tooltip(status_text())
        finally:
            updating["value"] = False

    def on_tick():
        controller.tick()
        return True  # keep the GLib timeout registered

    controller.on_state_changed = refresh
    GLib.timeout_add(1000, on_tick)

    should_activate = (
        activate_on_launch_override
        if activate_on_launch_override is not None
        else preferences.activate_on_launch
    )
    if should_activate:
        controller.activate()
    refresh()
    Gtk.main()
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="CaffeinateBar",
        description="Keep this computer awake (Linux port; systemd-inhibit).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless", action="store_true", help="run in the console instead of the tray")
    mode.add_argument("--self-test", action="store_true", help="verify the inhibitor lock, then exit")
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


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return run_self_test()
    preferences = CaffeinatePreferences(args.settings)
    if args.headless:
        if args.seconds is not None:
            return run_headless(preferences, TimerPreset.INDEFINITE, seconds_override=args.seconds)
        if args.minutes is not None:
            matched = None
            for preset in TimerPreset:
                if preset.duration_seconds == args.minutes * 60:
                    matched = preset
            if matched is not None:
                return run_headless(preferences, matched)
            return run_headless(preferences, TimerPreset.INDEFINITE, seconds_override=args.minutes * 60)
        return run_headless(preferences, TimerPreset.INDEFINITE)
    override = False if args.no_activate_on_launch else None
    return run_tray(preferences, activate_on_launch_override=override)


if __name__ == "__main__":
    if not sys.platform.startswith("linux"):
        print(
            "CaffeinateBar's Linux port needs Linux. "
            "On macOS use the Swift app; on Windows use the windows/ port.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    raise SystemExit(main())

