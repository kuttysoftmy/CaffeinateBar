# CaffeinateBar for Windows

A system-tray keep-awake utility for Windows 10/11 — the Windows port of the
[macOS CaffeinateBar](../README.md) menu-bar app. It lives in the system tray
(the coffee cup icon, bottom-right) and stops the PC from idle-sleeping,
exactly like `caffeinate -dims` does on macOS.

Windows has no `caffeinate` binary, so this port holds a Win32
execution-state assertion (`SetThreadExecutionState` with `ES_CONTINUOUS`)
while it is active. The assertion is released automatically when the app
exits, crashes, or the tray timer runs out — the same safety property the
macOS app gets from `caffeinate -w <app_pid>`.

## Features

- **Tray toggle**: double-click the coffee cup, or right-click → *Keep PC Awake / Allow Sleep*.
- **Timer presets**: Indefinite, 15 Minutes, 30 Minutes, 1 Hour, 2 Hours,
  4 Hours, with a live countdown in the tray tooltip and menu.
- **Sleep flags** (same four switches as macOS):
  - *Prevent Display Sleep* → `ES_DISPLAY_REQUIRED`
  - *Prevent Idle System Sleep* → `ES_SYSTEM_REQUIRED`
  - *Prevent System Sleep on AC* → `ES_SYSTEM_REQUIRED` (Win32 has no AC-only state)
  - *Prevent Disk Sleep* → recorded for parity; Windows controls disk idle
    timeout through the power plan, there is no execution-state equivalent.
- **Launch preferences**: *Activate on App Launch* and *Launch at Login*
  (per-user `Run` registry key; no admin rights needed).
- **Copy Equivalent Command**: copies the `SetThreadExecutionState(...)`
  call that matches your current flags.
- Settings persist in `%APPDATA%\CaffeinateBar\settings.json`.
- Single instance: launching twice just shows an "already running" notice.

## Run from source (no build step)

Requires Python 3.10+ (standard library only — nothing to pip install):

```powershell
cd windows
.\run.ps1                          # tray app
.\run.ps1 --headless --minutes 30  # console mode, Ctrl+C to release
.\run.ps1 --self-test              # verify the keep-awake API + icons
```

Or directly:

```powershell
pythonw caffeinate_bar.py          # tray app, no console window
python  caffeinate_bar.py --headless --seconds 60
```

## Build a single-file exe

Requires PowerShell 5.1+ and network access for the one-time PyInstaller
download (installed into a throwaway `.venv-build`, nothing global):

```powershell
cd windows
.\build.ps1
# -> dist\CaffeinateBar.exe and CaffeinateBar-windows.zip
```

Launch the exe; the coffee cup appears in the system tray (click the `^`
overflow arrow if Windows hides it). Unzip and copy the exe anywhere — it is
fully portable, settings still go to `%APPDATA%`.

## Tests

```powershell
cd windows
python -m unittest discover -s tests -v
```

## Usage notes

- Left-click or right-click the tray icon to open the menu; double-click toggles.
- Picking a *Duration* starts (or restarts) the keep-awake session immediately.
- Changing a flag while awake restarts the session with the new flags,
  keeping the remaining time — same as macOS.
- The last enabled flag cannot be turned off (parity with the macOS app);
  with everything off it would fall back to preventing idle system sleep.

## Layout

| File | Purpose |
| --- | --- |
| `caffeinate_bar.py` | Tray app (Win32 window, tray icon, menus) + CLI modes |
| `caffeinate_core.py` | Flags, presets, preferences, controller (mirrors the Swift core) |
| `execution_state.py` | `SetThreadExecutionState` wrapper |
| `startup.py` | Launch-at-login via the `Run` registry key |
| `assets/*.ico` | Tray icons (active / inactive) |
| `tools/generate_icons.py` | Regenerates the icons (needs Pillow) |
| `run.ps1` / `build.ps1` | Run from source / build `CaffeinateBar.exe` |
| `tests/test_core.py` | Core-logic tests (mirrors the Swift tests) |
