"""Tests for the Linux port (core mapping, launcher command, autostart).

Run from the ``linux`` directory:

    python3 -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from caffeinate_core import (
    CaffeinateController,
    CaffeinateFlags,
    CaffeinatePreferences,
    TimerPreset,
    format_compact_time,
    format_remaining_time,
)
from linux_awake import build_inhibit_command
from startup import (
    build_desktop_entry,
    is_launch_at_login_enabled,
    set_launch_at_login,
)


class MockHandle:
    def __init__(self):
        self.is_running = True
        self.terminate_count = 0

    def terminate(self):
        if self.is_running:
            self.is_running = False
            self.terminate_count += 1


class MockLauncher:
    def __init__(self):
        self.should_throw = False
        self.launched_flags = []
        self.handles = []

    def launch(self, flags):
        if self.should_throw:
            raise RuntimeError("mock launch failure")
        self.launched_flags.append(flags)
        handle = MockHandle()
        self.handles.append(handle)
        return handle


class InhibitWhatTests(unittest.TestCase):
    def test_mapping_and_fallback(self):
        self.assertEqual(CaffeinateFlags.default().inhibit_what(), ["idle", "sleep"])
        self.assertEqual(CaffeinateFlags(True, False, False, False).inhibit_what(), ["idle"])
        self.assertEqual(
            CaffeinateFlags(False, True, False, False).inhibit_what(), ["idle", "sleep"]
        )
        self.assertEqual(CaffeinateFlags(False, False, False, True).inhibit_what(), ["sleep"])
        # Disk-only has no logind equivalent -> falls back to idle (parity with -i fallback)
        self.assertEqual(CaffeinateFlags(False, False, True, False).inhibit_what(), ["idle"])
        self.assertEqual(CaffeinateFlags(False, False, False, False).inhibit_what(), ["idle"])

    def test_flag_argument_parity(self):
        self.assertEqual(CaffeinateFlags.default().flag_argument, "-dims")
        self.assertEqual(CaffeinateFlags(False, False, False, False).flag_argument, "-i")


class InhibitCommandTests(unittest.TestCase):
    def test_command_shape(self):
        cmd = build_inhibit_command(CaffeinateFlags.default(), "/usr/bin/systemd-inhibit")
        self.assertEqual(cmd[0], "/usr/bin/systemd-inhibit")
        self.assertIn("--what=idle:sleep", cmd)
        self.assertIn("--mode=block", cmd)
        self.assertEqual(cmd[-2:], ["sleep", "infinity"])

    def test_display_only(self):
        cmd = build_inhibit_command(CaffeinateFlags(True, False, False, False))
        self.assertIn("--what=idle", cmd)


class ControllerTests(unittest.TestCase):
    def test_lifecycle_countdown_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs = CaffeinatePreferences(Path(tmp) / "settings.json")
            launcher = MockLauncher()
            controller = CaffeinateController(launcher=launcher, preferences=prefs)

            controller.activate(TimerPreset.MINUTES_30)
            self.assertTrue(controller.is_active)
            self.assertEqual(controller.remaining_seconds, 1800)

            controller.tick()
            self.assertEqual(controller.remaining_seconds, 1799)

            controller.update_flags(CaffeinateFlags(False, True, True, False))
            self.assertEqual(launcher.handles[0].terminate_count, 1)
            self.assertEqual(len(launcher.launched_flags), 2)
            self.assertEqual(controller.remaining_seconds, 1799)

            controller.toggle()
            self.assertFalse(controller.is_active)

            launcher.should_throw = True
            controller.activate()
            self.assertFalse(controller.is_active)
            self.assertIsNotNone(controller.last_error)

    def test_command_description(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs = CaffeinatePreferences(Path(tmp) / "settings.json")
            controller = CaffeinateController(launcher=MockLauncher(), preferences=prefs)
            self.assertEqual(
                controller.active_command_description,
                "systemd-inhibit --what=idle:sleep --mode=block",
            )


class PreferencesAndFormatTests(unittest.TestCase):
    def test_persistence_and_formatting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            prefs = CaffeinatePreferences(path)
            prefs.preset = TimerPreset.HOURS_1
            prefs.flags = CaffeinateFlags(True, True, False, True)
            reloaded = CaffeinatePreferences(path)
            self.assertEqual(reloaded.preset, TimerPreset.HOURS_1)
            self.assertEqual(reloaded.flags, CaffeinateFlags(True, True, False, True))
        self.assertEqual(format_remaining_time(95), "01:35")
        self.assertEqual(format_compact_time(5400), "1h30m")


class AutostartTests(unittest.TestCase):
    def test_desktop_entry_and_roundtrip(self):
        entry = build_desktop_entry("/usr/bin/caffeinatebar")
        self.assertIn("Exec=/usr/bin/caffeinatebar", entry)
        self.assertIn("[Desktop Entry]", entry)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(is_launch_at_login_enabled(tmp))
            set_launch_at_login(True, config_home=tmp, exec_command="/usr/bin/caffeinatebar")
            self.assertTrue(is_launch_at_login_enabled(tmp))
            set_launch_at_login(False, config_home=tmp)
            self.assertFalse(is_launch_at_login_enabled(tmp))


if __name__ == "__main__":
    unittest.main()
