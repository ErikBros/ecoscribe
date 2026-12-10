---
status: accepted
date: 2026-12-10
door: two-way
decided-by: Claude
governs: [ecoscribe/platform/base.py, FEATURES.md]
---

# 0007 Linux is the third platform, shipped as a native per-user install, never a Flatpak

## Context
Ecoscribe gets a Linux version, first target Bazzite (Fedora Atomic, read-only system, KDE Plasma 6 on Wayland,
NVIDIA). Dictation needs a global key, pasting into other apps and the active window's name; meetings need the call's
audio and the list of apps on the mic. Wayland and the Flatpak sandbox both limit these.

## Options looked at
- **A** (chosen): a PyInstaller folder in a tarball that installs itself under `~/.local/share/ecoscribe`, like the
  per-user install on Windows. No root, nothing in the read-only system image.
- **B**: Flatpak. Rejected: KWin 6.8 refuses clipboard control, fake input and the window list to sandboxed apps,
  `/dev/uinput` needs `--device=all`, and the app would have to escape the sandbox for nvidia-smi and Claude Code.
- **C**: AppImage. Kept as the fallback: it works on Bazzite, but starts slower and breaks when the file moves.

## Decision
- `ecoscribe/platform/linux/` joins `windows/` and `macos/` behind the same contract (note 0001); `PLATFORMS` gains linux.
- Native per-user install from a release tarball; XDG autostart; self-update swaps a `current` symlink and keeps the
  previous version.
- Building blocks: PySide6 (LGPL) for the tray, the pill and the prompt box (layer-shell surfaces on KDE), pywebview on
  QtWebEngine for the window, evdev with a uinput pass-through for the dictation key, `wl-copy` and Ecoscribe's own
  uinput keyboard for pasting, a small KWin script over D-Bus for the active window, PipeWire (`pw-record`, pulsectl)
  for meeting audio, cuBLAS downloaded once as the Linux GPU runtime.

## Cost and undo
- Costs now: a third OS folder, a Linux CI job and a Linux release asset.
- Cost to undo later: hours. Switching to another package format reuses the same code.

## Confirmation
`tests/test_platform_contract.py` checks every capability has a Linux entry or a ticket. The plan is
`docs/plans/linux-port/plan.md`.
