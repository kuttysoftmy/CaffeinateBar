# CaffeinateBar for Linux

A tray/headless keep-awake utility for Linux — the Linux port of the
[macOS CaffeinateBar](../README.md) and [Windows port](../windows/README.md).
It stops the machine from idle-sleeping using a systemd logind inhibitor
lock (`systemd-inhibit --mode=block`), the Linux equivalent of
`caffeinate -dims`.

## Requirements

- A systemd-based distro (systemd/logind running) — `systemd-inhibit` must be on `PATH`
- Python 3.9+ (standard library only at runtime)
- For the tray icon: a desktop session with Gtk3 + AppIndicator
  (`python3-gi`, `gir1.2-appindicator3-0.1` on Debian/Ubuntu;
  `libappindicator-gtk3` on Fedora). GNOME users may also need the
  "AppIndicator and KStatusNotifierItem Support" shell extension.
  Headless mode needs none of this and works over SSH / on servers.

## Quick start

```sh
tar xzf CaffeinateBar-1.0.0-linux.tar.gz
cd CaffeinateBar-1.0.0-linux
chmod +x install.sh run.sh
./install.sh                  # per-user install (no sudo)
caffeinatebar                 # tray app
caffeinatebar --headless --minutes 30
```

Or run from source without installing:

```sh
./run.sh                      # tray app
./run.sh --headless --seconds 60
./run.sh --self-test          # verify the inhibitor lock works, then exit
```

## Features

- **Tray toggle** (desktop): menu with status, *Keep PC Awake / Allow Sleep*,
  **Duration** presets (Indefinite, 15m, 30m, 1h, 2h, 4h with countdown),
  and **Caffeinate Flags** checkmarks — same behaviour as macOS/Windows.
- **Flags → logind mapping**: display sleep and idle system sleep block
  `idle`; idle/AC system sleep also block `sleep`. The disk-sleep flag has
  no logind equivalent (kept for parity, recorded in settings).
- **Headless CLI** for servers/SSH: `--minutes`, `--seconds`, `--indefinite`;
  Ctrl+C releases the lock cleanly.
- **Launch preferences**: *Activate on App Launch* and *Launch at Login*
  (XDG autostart entry in `~/.config/autostart/`).
- Settings persist in `~/.config/CaffeinateBar/settings.json`
  (`$XDG_CONFIG_HOME` respected).
- Safety: the inhibitor child dies with the app (`PR_SET_PDEATHSIG`), so
  the lock never leaks if the app is killed.
- Single tray instance (lock file in `$XDG_RUNTIME_DIR`).

## Verify the lock is held

While a session is active, this should list a `CaffeinateBar` inhibitor:

```sh
systemd-inhibit --list | grep -i caffeinate
```

## Tests / release build

```sh
python3 -m unittest discover -s tests -v
./tools/build-release.sh    # tests + self-test + CaffeinateBar-1.0.0-linux.tar.gz
```

## Layout

| File | Purpose |
| --- | --- |
| `caffeinate_bar.py` | CLI (headless/self-test) + Gtk tray app |
| `caffeinate_core.py` | Flags, presets, preferences, controller (mirrors the Swift core) |
| `linux_awake.py` | `systemd-inhibit` launcher / lock handle |
| `startup.py` | Launch-at-login autostart `.desktop` entry |
| `install.sh` / `run.sh` | Per-user install / run from source |
| `assets/*.png` | Tray icons (active / inactive) |
| `tools/build-release.sh` | Build the release tarball (used on the build server) |
| `tests/test_linux.py` | Core-logic tests |
