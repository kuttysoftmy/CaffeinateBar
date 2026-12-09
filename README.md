# CaffeinateBar

A lightweight, native macOS Menu Bar wrapper around `/usr/bin/caffeinate` (defaulting to `caffeinate -dims`).

## Features

- **Menu Bar Toggle**: Keep your Mac awake without keeping a Terminal window open.
- **Option+Click Shortcut**: Option-click the menu bar coffee cup icon to toggle immediately.
- **Equivalent to `caffeinate -dims`**:
  - `-d`: Prevent the display from sleeping
  - `-i`: Prevent the system from idle sleeping
  - `-m`: Prevent the disk from idle sleeping
  - `-s`: Prevent the system from sleeping when connected to AC power
- **Timer Presets**: Indefinite, 15 Minutes, 30 Minutes, 1 Hour, 2 Hours, and 4 Hours with live countdown in the menu bar.
- **Process Safety**: Launches `/usr/bin/caffeinate` with `-w <app_pid>` so macOS cleans up the assertion automatically if the app exits unexpectedly, and terminates cleanly on quit.
- **Launch Preferences**: Toggle *Activate on App Launch* and *Launch at Login* (`SMAppService`).

## Download (macOS Universal: Apple Silicon & Intel)

Download `CaffeinateBar-1.0.0-macOS.dmg` (or `.zip`) from [Releases](https://github.com/kuttysoftmy/CaffeinateBar/releases), drag `CaffeinateBar.app` into **Applications**, and launch it.

> **Note for Gatekeeper (ad-hoc signed build)**: If macOS says the app cannot be opened because it is from an unidentified developer, run:
> ```bash
> xattr -cr /Applications/CaffeinateBar.app
> ```
> or Control-click `CaffeinateBar.app` → **Open**.

## Requirements

- macOS 13.0 (Ventura) or later
- Swift 6 toolchain (Xcode or Xcode Command Line Tools, when building from source)

## Build from Source

```bash
chmod +x scripts/build-app.sh
./scripts/build-app.sh
ditto build/CaffeinateBar.app /Applications/CaffeinateBar.app
open /Applications/CaffeinateBar.app
```

## Run Tests

```bash
swift test
```
