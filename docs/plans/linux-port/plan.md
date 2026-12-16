# Plan: Ecoscribe on Linux

Linux becomes the third platform behind the contract in `ecoscribe/platform/base.py` (notes 0001 and 0007). First
target: Bazzite (Fedora Atomic, read-only system image, KDE Plasma 6.8 on Wayland, NVIDIA open driver). Dictation
first, then meetings. The Linux build is a public download from its first release, side by side with Windows and macOS.

Everything below comes from research against sources (KDE, PipeWire, Qt, Bazzite and ctranslate2 code and docs).
Nothing has run on a Bazzite machine yet, so phase 1 starts with probes that confirm each choice before code depends
on it.

## How the work is split

- **From Windows (WSL) and CI:** the contract, the Linux package skeleton, pure logic, the CUDA engine (WSL has CUDA),
  packaging and CI builds.
- **On Bazzite:** a Claude Code session on that machine runs the probes and builds and tests what needs the real
  desktop: the key, pasting, the pill, call audio. The two sessions never run at once (one PC, dual boot), so they hand
  over through tickets.

## Choices

| Area | Choice | Fallback |
|---|---|---|
| Dictation key (tap, hold, combo, Esc, numpad Enter) | Read keyboards through evdev with an exclusive grab and pass the other keys on through a uinput virtual keyboard, in its own `--hook` process like the Windows hook client; the watchdog kills a hung one | Passive evdev (keys not swallowed) without uinput; the GlobalShortcuts portal (single key or combo only) without `/dev/input` |
| One-time setup | The user joins the `input` group (`ujust add-user-to-input-group add`, then log out and in); `/dev/uinput` via the existing uaccess rule | The setup screen explains the step |
| Paste, Tab, undo | `wl-copy --sensitive` for the clipboard; Ecoscribe's own uinput keyboard sends the keys | KWin fake input; the RemoteDesktop portal with a saved restore token |
| Terminals | Ctrl+Shift+V to paste, no undo, copy with Ctrl+Shift+C or the primary selection | |
| Active app and window title, full-screen check, call windows | One small KWin script, installed per user, pushes the active window and the window list to Ecoscribe over D-Bus | |
| "No text box" and names on screen | AT-SPI, only when the user turns it on in Settings (it slows the whole session) | `unknown`: paste as today |
| Tray, pill, prompt box | PySide6 (LGPL). Tray: `QSystemTrayIcon`. Pill and prompt box: layer-shell surfaces (layer-shell-qt built in CI against the pinned Qt), no keyboard focus, input region on the capsule only, position kept as margins per monitor; the pill art from `pillart.py` reused | Run the background app on XWayland (`QT_QPA_PLATFORM=xcb`) |
| Window | pywebview on QtWebEngine (Chromium, like WebView2) | |
| Speech engine | faster-whisper / CTranslate2 on CUDA; the host driver gives `libcuda` and `nvidia-smi`; cuBLAS (`libcublas`, `libcublasLt`) downloads once as the Linux GPU runtime and is preloaded before the engine starts; no cuDNN | CPU model, as on Windows without a GPU |
| Package | PyInstaller folder in `Ecoscribe-<ver>-linux-x86_64.tar.gz`, built on Ubuntu 22.04, installs itself under `~/.local/share/ecoscribe/app/<ver>` with a `current` symlink and a `.desktop` file | AppImage |
| Start at login, single instance, update | XDG autostart file; `flock` like macOS; self-update unpacks beside the old version, swaps `current`, keeps the previous one | |
| Meeting audio | A `pw-record` child capturing the default output's monitor (`stream.capture.sink=true`), restarted when the default output changes; the meeting mic as `pw-record --target` | `parec -d @DEFAULT_MONITOR@` |
| Call detection, call mic and output | pulsectl: capture and playback streams per app (Flatpak app id, then process name; host pid from `pipewire.sec.pid`); Ecoscribe's own recorders filtered out | |
| Unmute the mic while recording | Not needed on Linux | |

## Phases and build tickets

Phase 1, dictation:
1. Linux joins the platform contract, `FEATURES.md`, a Linux package skeleton and a `unit (ubuntu-latest)` CI job.
2. Probes on Bazzite (each research ticket's check list): input group and uinput, layer-shell from pip Qt, cuBLAS-only
   CUDA, wl-copy from the background, KWin script bridge, PipeWire tools.
3. Speech engine on CUDA on Linux, the Linux GPU runtime pack, the CPU fallback.
4. The dictation key (evdev grab, uinput pass-through, hook process, watchdog).
5. Paste: clipboard, keys, terminals, undo, Tab, copy selection.
6. The KWin script bridge (active app and title, window list, full screen).
7. Tray, pill, prompt box and the window.
8. The rest of the dictation contract: dark mode, idle seconds, mic list, reveal, notices, IPC watchers, watchdog,
   Claude Code from the app, the Claude app connection.
9. Package, install, start at login, self-update, Linux release asset and its download on the release page.

Phase 2, meetings:
10. Meeting audio (system audio and mic) on PipeWire.
11. Call detection and which mic and output the call uses.
12. The heavy-program and full-screen check before a GPU transcription (the Linux side of the existing check).
13. The speakers add-on on Linux.

## Pre-mortem: the three likeliest ways this fails

1. **The pill can't sit on top.** layer-shell-qt uses Qt's private API and may not load into the pip Qt.
   *Verify by:* the phase 1 probe loads it in a throwaway venv before the shell is built; if it fails, the shell
   starts on XWayland and a ticket tracks the native path.
2. **The key grab locks the keyboard.** A hung hook process keeps the exclusive grab.
   *Verify by:* the probe kills the hook with `kill -9` and checks a new reader gets events; the watchdog test kills a
   frozen hook within its timeout.
3. **CUDA works in WSL but not on Bazzite.** Driver or library mismatch.
   *Verify by:* the probe runs faster-whisper tiny on the GPU with only cuBLAS preloaded and reads `/proc/self/maps`.
