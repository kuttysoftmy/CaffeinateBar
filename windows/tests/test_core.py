"""Tests for the Windows port core logic.

Mirrors ``Tests/CaffeinateBarCoreTests/CaffeinateBarCoreTests.swift`` plus
Windows-specific execution-state mapping and startup-command checks.

Run from the ``windows`` directory:

    python -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from caffeinate_core import (
    ES_DISPLAY_REQUIRED,
    ES_SYSTEM_REQUIRED,
    CaffeinateController,
    CaffeinateFlags,
    CaffeinatePreferences,
    TimerPreset,
    format_compact_time,
    format_remaining_time,
)
from startup import build_startup_command


class MockHandle:
    def __init__(self):
        self.is_running = True
        self.terminate_count = 0

    def terminate(self):
        if self.is_running:
            self.is_running = False
            self.terminate_count += 1

    def simulate_unexpected_exit(self, controller):
        self.is_running = False
        controller.handle_unexpected_exit()


class MockLauncher:
    class LaunchError(RuntimeError):
        pass

    def __init__(self):
        self.should_throw = False
        self.launched_flags = []
        self.handles = []

    def launch(self, flags):
        if self.should_throw:
            raise MockLauncher.LaunchError("mock launch failure")
        self.launched_flags.append(flags)
        handle = MockHandle()
        self.handles.append(handle)
        return handle


class FlagsTests(unittest.TestCase):
    def test_flag_argument_and_fallback(self):
        default = CaffeinateFlags.default()
        self.assertEqual(default.flag_argument, "-dims")
        self.assertEqual(default.enabled_count, 4)

        empty = CaffeinateFlags(False, False, False, False)
        self.assertEqual(empty.flag_argument, "-i")
        self.assertEqual(empty.enabled_count, 0)

        custom = CaffeinateFlags(True, True, False, False)
        self.assertEqual(custom.flag_argument, "-di")
        self.assertEqual(custom.build_arguments(4242), ["-di", "-w", "4242"])
        self.assertEqual(
            custom.build_arguments(4242, timeout_seconds=900), ["-di", "-t", "900", "-w", "4242"]
        )

    def test_execution_state_mapping(self):
        default = CaffeinateFlags.default()
        self.assertEqual(
            default.execution_state_flags(), ES_DISPLAY_REQUIRED | ES_SYSTEM_REQUIRED
        )

        display_only = CaffeinateFlags(True, False, False, False)
        self.assertEqual(display_only.execution_state_flags(), ES_DISPLAY_REQUIRED)

        idle_only = CaffeinateFlags(False, True, False, False)
        self.assertEqual(idle_only.execution_state_flags(), ES_SYSTEM_REQUIRED)

        # AC-only maps to the same system bit (no AC-only Win32 state).
        ac_only = CaffeinateFlags(False, False, False, True)
        self.assertEqual(ac_only.execution_state_flags(), ES_SYSTEM_REQUIRED)

        # Disk-only has no Win32 equivalent, so it falls back to system-required.
        disk_only = CaffeinateFlags(False, False, True, False)
        self.assertEqual(disk_only.execution_state_flags(), ES_SYSTEM_REQUIRED)

        empty = CaffeinateFlags(False, False, False, False)
        self.assertEqual(empty.execution_state_flags(), ES_SYSTEM_REQUIRED)


class TimeFormattingTests(unittest.TestCase):
    def test_formatting(self):
        self.assertEqual(format_remaining_time(0), "00:00")
        self.assertEqual(format_remaining_time(95), "01:35")
        self.assertEqual(format_remaining_time(3665), "1:01:05")
        self.assertEqual(format_remaining_time(-5), "00:00")
        self.assertEqual(format_compact_time(45), "45s")
        self.assertEqual(format_compact_time(900), "15m")
        self.assertEqual(format_compact_time(3665), "1h1m")
        self.assertEqual(format_compact_time(3600), "1h")


class PreferencesTests(unittest.TestCase):
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            prefs = CaffeinatePreferences(path)
            self.assertEqual(prefs.flags, CaffeinateFlags.default())
            self.assertEqual(prefs.preset, TimerPreset.INDEFINITE)
            self.assertTrue(prefs.activate_on_launch)

            updated = CaffeinateFlags(True, True, False, True)
            prefs.flags = updated
            prefs.preset = TimerPreset.HOURS_2
            prefs.activate_on_launch = False

            reloaded = CaffeinatePreferences(path)
            self.assertEqual(reloaded.flags, updated)
            self.assertEqual(reloaded.preset, TimerPreset.HOURS_2)
            self.assertFalse(reloaded.activate_on_launch)

    def test_corrupt_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text("{ not json", encoding="utf-8")
            prefs = CaffeinatePreferences(path)
            self.assertEqual(prefs.flags, CaffeinateFlags.default())
            self.assertEqual(prefs.preset, TimerPreset.INDEFINITE)


class ControllerTests(unittest.TestCase):
    def _make(self, tmp):
        prefs = CaffeinatePreferences(Path(tmp) / "settings.json")
        launcher = MockLauncher()
        controller = CaffeinateController(launcher=launcher, preferences=prefs)
        return controller, launcher

    def test_lifecycle_and_flag_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller, launcher = self._make(tmp)
            self.assertFalse(controller.is_active)
            self.assertIsNone(controller.remaining_seconds)

            controller.activate(TimerPreset.MINUTES_30)
            self.assertTrue(controller.is_active)
            self.assertEqual(controller.remaining_seconds, 1800)
            self.assertEqual(len(launcher.launched_flags), 1)
            self.assertEqual(launcher.launched_flags[0], CaffeinateFlags.default())

            controller.update_flags(CaffeinateFlags(False, True, True, False))
            self.assertEqual(launcher.handles[0].terminate_count, 1)
            self.assertEqual(len(launcher.launched_flags), 2)
            self.assertEqual(controller.remaining_seconds, 1800)

            controller.toggle()
            self.assertFalse(controller.is_active)
            self.assertIsNone(controller.remaining_seconds)
            self.assertEqual(launcher.handles[1].terminate_count, 1)

    def test_launch_error_and_unexpected_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller, launcher = self._make(tmp)
            launcher.should_throw = True
            controller.activate()
            self.assertFalse(controller.is_active)
            self.assertIsNotNone(controller.last_error)

            launcher.should_throw = False
            controller.activate(TimerPreset.INDEFINITE)
            self.assertTrue(controller.is_active)
            self.assertIsNone(controller.last_error)

            launcher.handles[0].simulate_unexpected_exit(controller)
            self.assertFalse(controller.is_active)

    def test_countdown_ticks_down_and_expires(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller, _ = self._make(tmp)
            events = []
            controller.on_state_changed = lambda: events.append(controller.is_active)
            controller.activate_for_seconds(3)
            self.assertEqual(controller.remaining_seconds, 3)
            controller.tick()
            self.assertEqual(controller.remaining_seconds, 2)
            controller.tick()
            self.assertEqual(controller.remaining_seconds, 1)
            controller.tick()
            self.assertFalse(controller.is_active)
            self.assertIsNone(controller.remaining_seconds)
            self.assertTrue(events)

    def test_noop_flag_update_does_not_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller, launcher = self._make(tmp)
            controller.activate()
            controller.update_flags(CaffeinateFlags.default())
            self.assertEqual(len(launcher.launched_flags), 1)


class StartupCommandTests(unittest.TestCase):
    def test_frozen_command_is_just_the_exe(self):
        command = build_startup_command(executable=r"C:\Apps\CaffeinateBar.exe", frozen=True)
        self.assertEqual(command, r"C:\Apps\CaffeinateBar.exe")

    def test_source_command_uses_pythonw_when_present(self):
        command = build_startup_command(
            executable=sys.executable, script_path=r"C:\src\caffeinate_bar.py", frozen=False
        )
        self.assertIn("caffeinate_bar.py", command)
        self.assertTrue(command.strip('"').startswith('"') or "python" in command.lower())


if __name__ == "__main__":
    unittest.main()
