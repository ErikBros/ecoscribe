"""The platform contract: everything a platform must provide, and where each one does (dictado-8tf).

Shared code (engine logic, text, meetings, sessions, calendar, crash reports, the window) works on
every platform by itself. What differs per OS is listed here. Each capability names, per platform:

- "module:Name[,Name...]"  where it lives (checked from the source: the file defines those names)
- "file:path"              a file that must exist (packaging scripts)
- ("ticket", "dictado-xxx") not built yet; the ticket must be open and listed in FEATURES.md
- ("not_needed", "reason")  the OS doesn't need it; the reason shows in FEATURES.md

tests/test_platform_contract.py fails when a capability lacks an entry for a platform, when an
entry points at code that isn't there, or when FEATURES.md doesn't list it. Add a capability here
the moment one platform gets something OS-specific, with a ticket for the others.

Linux joined as the third platform with dictado-hx6s: each Linux entry names the dictado-dbae build
ticket that delivers it (docs/plans/linux-port/plan.md), until that ticket points it at the code.
"""
from __future__ import annotations

PLATFORMS = ("windows", "macos", "linux")

CAPABILITIES: dict[str, dict] = {
    "Hotkey (tap / hold / combo, Esc cancel)": {
        "windows": "ecoscribe.platform.windows.hook:HookThread",
        "macos": "ecoscribe.platform.macos.keyhook:HookThread",
        "linux": "ecoscribe.platform.linux.keyhook:HookThread",
    },
    "Language key (dictation key + L picks the next language)": {
        "windows": "ecoscribe.platform.windows.hook:VK_LANG",
        "macos": "ecoscribe.platform.macos.keyhook:KC_LANG,HookThread",  # Right Command + L
        "linux": "ecoscribe.platform.linux.keyhook:HookThread",
    },
    "Take back the last paste (\"scratch that\") and paste it again (dictation key + R)": {
        "windows": "ecoscribe.platform.windows.deliver:undo_paste,foreground_window",  # + hook.VK_REPASTE
        "macos": "ecoscribe.platform.macos.deliver:undo_paste,foreground_window",  # + keyhook.KC_REPASTE
        "linux": "ecoscribe.platform.linux.deliver:undo_paste,foreground_window",
    },
    "Voice command Tab: press Tab after the text (\"next field\")": {  # dictado-dy55
        "windows": "ecoscribe.platform.windows.sendkeys:press_tab,VK_TAB",
        "macos": "ecoscribe.platform.macos.keys:press_tab,KC_TAB",
        "linux": "ecoscribe.platform.linux.keys:press_tab,KC_TAB",
    },
    "Voice command Undo: \"undo that\" alone takes back the last dictation": {  # dictado-dy55, App.undo_last
        "windows": "ecoscribe.platform.windows.deliver:undo_paste,foreground_window",
        "macos": "ecoscribe.platform.macos.deliver:undo_paste,foreground_window",
        "linux": "ecoscribe.platform.linux.deliver:undo_paste,foreground_window",
    },
    "Command mode (dictation key + E: say how to change the selection)": {
        "windows": "ecoscribe.platform.windows.deliver:copy_selection",  # + hook.VK_EDIT
        "macos": "ecoscribe.platform.macos.deliver:copy_selection",  # Cmd+C; keyhook.HookThread.action_keys
        "linux": "ecoscribe.platform.linux.deliver:copy_selection",
    },
    "Command mode keys picked in Settings (the dictation key + a letter, or a combo)": {  # dictado-a1d
        "windows": "ecoscribe.platform.windows.hook:HookThread",  # HookThread.action_keys / edit_combo, --hook-edit
        "macos": "ecoscribe.platform.macos.keyhook:HookThread",  # HookThread.action_keys / edit_combo
        "linux": "ecoscribe.platform.linux.keyhook:HookThread",
    },
    "Command mode in the user's writing style (a .md or .txt style file)": {  # dictado-jq7p, shared code
        "windows": "ecoscribe.command_mode:style_text",
        "macos": "ecoscribe.command_mode:style_text",
        "linux": "ecoscribe.command_mode:style_text",
    },
    "Numpad Enter as a second dictation key": {
        "windows": "ecoscribe.platform.windows.hook:HookThread",  # HookThread.numpad_alias
        "macos": "ecoscribe.platform.macos.keyhook:HookThread",  # HookThread.numpad_alias (keycode 76)
        "linux": "ecoscribe.platform.linux.keyhook:HookThread",
    },
    "No text box at the stop: keep it on the clipboard, say so": {
        "windows": "ecoscribe.platform.windows.context:focus_kind,classify_focus",
        "macos": "ecoscribe.platform.macos.context:focus_kind,classify_focus",  # Accessibility: the focused element's role
        "linux": "ecoscribe.platform.linux.context:focus_kind,classify_focus",
    },
    "Dark mode follows the system (Settings > Appearance: Match / Light / Dark)": {  # dictado-u9h
        "windows": "ecoscribe.platform.windows.desktop:system_dark",  # AppsUseLightTheme; the page: prefers-color-scheme
        "macos": "ecoscribe.platform.macos.desktop:system_dark",  # AppleInterfaceStyle
        "linux": "ecoscribe.platform.linux.desktop:system_dark",
    },
    "Title bar matches the window's light or dark look": {  # dictado-u9h
        "windows": "ecoscribe.platform.windows.desktop:dark_title_bar",  # DWMWA_USE_IMMERSIVE_DARK_MODE
        "macos": "ecoscribe.platform.macos.desktop:dark_title_bar",  # NSWindow.appearance Aqua / DarkAqua
        "linux": "ecoscribe.platform.linux.desktop:dark_title_bar",
    },
    "Which app gets the paste, read just before it (Style per app)": {  # dictado-h0m
        "windows": "ecoscribe.platform.windows.deliver:foreground_exe",  # + context.foreground_title for a browser tab
        "macos": "ecoscribe.platform.macos.context:foreground_app,app_key,foreground_title",  # bundle id, not the translated name
        "linux": "ecoscribe.platform.linux.deliver:foreground_exe",
    },
    "Move the pill: drag it (dictating or the meeting chip), it stays there; double-click puts it back": {  # dictado-06i, dictado-dr5s
        "windows": "ecoscribe.platform.windows.shell:Overlay",  # Overlay.remember_at, _chip_mouse; meetui.Drag
        "macos": "ecoscribe.platform.macos.shell:Overlay",  # Overlay.remember_at, _pill_mouse; meetui.Drag (dictado-8dy)
        "linux": "ecoscribe.platform.linux.shell:Overlay",
    },
    "Never for <App> on the call start box (Ask mode): a third button puts the app on Settings > Meetings > Never record": {  # dictado-p49p.5
        "windows": ("not_needed", "Windows frozen, 0009"),
        "macos": "ecoscribe.platform.macos.shell:PromptWindow",  # draws every button of meetui.Prompt; width from all labels
        "linux": "ecoscribe.platform.linux.shell:PromptWindow,_PromptBox",
    },
    "Never for <App> on the open meeting chip (Start by itself): stops the recording, throws it away, the app never records again": {  # dictado-p49p.5
        "windows": ("not_needed", "Windows frozen, 0009"),
        "macos": ("ticket", "dictado-p49p.7"),  # the Mac draws its chip natively
        "linux": "ecoscribe.platform.linux.shell:Overlay",  # Overlay.on_never, pillart.never_box; __main__.never_action
    },
    "Which mic and output a call app uses (the meeting follows the call, the page shows it)": {  # dictado-s1a, 297, c7v
        "windows": "ecoscribe.platform.windows.audio_route:call_devices,sessions",  # each app's audio session per device
        "macos": "ecoscribe.platform.macos.audio_route:call_devices,sessions",  # each process object's devices (dictado-7bw)
        "linux": "ecoscribe.platform.linux.audio_route:call_devices,sessions",
    },
    "Paste text where the cursor is": {
        "windows": "ecoscribe.platform.windows.deliver:deliver,set_clipboard_text",
        "macos": "ecoscribe.platform.macos.deliver:deliver,set_clipboard_text",
        "linux": "ecoscribe.platform.linux.deliver:deliver,set_clipboard_text",
    },
    "Finish later: a put-off meeting save waits until nobody has used the computer for 2 minutes": {  # dictado-gzc3
        "windows": "ecoscribe.platform.windows.sysutil:idle_seconds",  # GetLastInputInfo
        "macos": "ecoscribe.platform.macos.sysutil:idle_seconds",  # ioreg IOHIDSystem HIDIdleTime
        "linux": "ecoscribe.platform.linux.sysutil:idle_seconds,InputActivity",
    },
    "A meeting's transcription waits while another heavy program or a full-screen app uses the graphics card": {  # dictado-e3mn
        "windows": "ecoscribe.platform.windows.sysutil:gpu_taken_by,busy_3d",  # SHQueryUserNotificationState + PDH 3D use
        "macos": "ecoscribe.platform.macos.sysutil:gpu_taken_by,busy_gpu",  # Quartz window list + ioreg GPU time
        "linux": "ecoscribe.platform.linux.sysutil:gpu_taken_by,busy_gpu",
    },
    "Copy a file to paste in another app (Meetings > Share in Slack)": {  # dictado-pnuy
        "windows": "ecoscribe.platform.windows.deliver:set_clipboard_files",  # CF_HDROP, as Explorer copies
        "macos": "ecoscribe.platform.macos.deliver:set_clipboard_files",  # file URLs, as Finder copies
        "linux": "ecoscribe.platform.linux.deliver:set_clipboard_files",
    },
    "Names on your screen": {
        "windows": "ecoscribe.platform.windows.context:window_texts",
        "macos": "ecoscribe.platform.macos.context:window_texts",
        "linux": "ecoscribe.platform.linux.context:window_texts",
    },
    "Speech engine on the GPU": {
        "windows": "ecoscribe.engine:Engine",  # faster-whisper / CTranslate2 on CUDA
        "macos": "ecoscribe.platform.macos.mlx_engine:MlxWhisperModel",  # mlx-whisper on Metal
        "linux": "ecoscribe.engine:Engine",  # faster-whisper on CUDA, cuBLAS preloaded (gpu_runtime.preload, dictado-dbae.2)
    },
    "Show a download in its folder": {
        "windows": "ecoscribe.platform.windows.desktop:reveal",
        "macos": "ecoscribe.platform.macos.desktop:reveal",
        "linux": "ecoscribe.platform.linux.desktop:reveal",
    },
    "Says so when the watchdog stops restarting after 3 crashes": {  # dictado-4w7f.8, supervise.tell_user
        "windows": "ecoscribe.platform.windows.desktop:gave_up_notice,message_box",  # Explorer, then MessageBoxW
        "macos": "ecoscribe.platform.macos.desktop:gave_up_notice",  # open -R, then osascript display alert
        "linux": "ecoscribe.platform.linux.desktop:gave_up_notice",
    },
    "Speech processes run at full speed in the background": {  # dictado-n2gd
        "windows": "ecoscribe.platform.windows.sysutil:full_speed",  # power throttling off: not on the efficiency cores
        "macos": ("ticket", "dictado-ygi6"),  # does background QoS put the mlx work on the efficiency cores?
        "linux": ("not_needed", "Linux doesn't throttle a background process onto efficiency cores"),
    },
    "Mic list in Settings": {
        "windows": "ecoscribe.platform.windows.desktop:input_names",
        "macos": "ecoscribe.platform.macos.desktop:input_names",
        "linux": "ecoscribe.platform.linux.desktop:input_names",
    },
    "Unmute the mic only while recording": {
        "windows": "ecoscribe.micgate:MicGate",
        "macos": ("not_needed", "macOS mics aren't left muted at volume 0; the option is hidden"),
        "linux": ("not_needed", "PipeWire mics aren't left muted at volume 0; the option is hidden"),
    },
    "System audio for meetings (the other side of a call)": {
        "windows": "ecoscribe.loopback:Loopback",
        "macos": "ecoscribe.platform.macos.systap:Loopback",  # Core Audio process tap (ecoscribe-systap helper)
        "linux": "ecoscribe.platform.linux.audio:Loopback",
    },
    "Call detection (who uses the mic, call windows)": {
        "windows": "ecoscribe.platform.windows.detect:read_consent,window_titles,running_apps,health",
        "macos": "ecoscribe.platform.macos.detect:read_consent,window_titles,running_apps,health",
        "linux": "ecoscribe.platform.linux.detect:read_consent,window_titles,running_apps,health",
    },
    "Tray / menu bar, pill and prompt box": {
        "windows": "ecoscribe.platform.windows.shell:Tray,Overlay,PromptWindow",
        "macos": "ecoscribe.platform.macos.shell:Tray,Overlay,PromptWindow",
        "linux": "ecoscribe.platform.linux.shell:Tray,Overlay,PromptWindow",
    },
    "Smooth pill: see-through corners, a soft shadow, the app's font": {
        "windows": "ecoscribe.pillart:dictating,busy,notice,meeting_chip,meeting_open",  # dictado-acm
        "macos": "ecoscribe.platform.macos.shell:font,Overlay,PromptWindow",  # AppKit + the window shadow; Hanken Grotesk (dictado-vx1)
        "linux": "ecoscribe.platform.linux.shell:PictureWindow,Overlay",
    },
    "Live text on the pill while dictating": {
        "windows": "ecoscribe.platform.windows.shell:Overlay",  # Overlay.live: two lines under the timer
        "macos": "ecoscribe.platform.macos.shell:Overlay",  # Overlay.live: a 460x84 box, the newest two lines under the timer
        "linux": "ecoscribe.platform.linux.shell:Overlay",
    },
    "Speakers pass during a call (when the GPU has room)": {
        "windows": "ecoscribe.platform.windows.speakers:gpu_room",  # nvidia-smi free memory >= 3 GB
        "macos": "ecoscribe.platform.macos.speakers:gpu_room,free_mb",  # free memory >= 6 GB (shared with the GPU)
        "linux": "ecoscribe.platform.linux.speakers:gpu_room",
    },
    "Start at login": {
        "windows": "ecoscribe.platform.windows.startup:enable,disable,is_enabled",
        "macos": "ecoscribe.platform.macos.startup:enable,disable,is_enabled",
        "linux": "ecoscribe.platform.linux.startup:enable,disable,is_enabled",
    },
    "Single instance": {
        "windows": "ecoscribe.platform.windows.sysutil:single_instance",
        "macos": "ecoscribe.platform.macos.sysutil:single_instance",
        "linux": "ecoscribe.platform.linux.sysutil:single_instance",
    },
    "Settings saved -> restart signal": {
        "windows": "ecoscribe.platform.windows.ipc:ReloadWatcher",
        "macos": "ecoscribe.platform.macos.ipc:ReloadWatcher",
        "linux": "ecoscribe.platform.linux.ipc:ReloadWatcher",
    },
    "Window buttons -> background app (commands)": {
        "windows": "ecoscribe.platform.windows.commands:Watcher",
        "macos": "ecoscribe.platform.macos.commands:Watcher",
        "linux": "ecoscribe.platform.linux.commands:Watcher",
    },
    "Watchdog: watch, restart, kill a frozen app": {
        "windows": "ecoscribe.supervise:WinProc",
        "macos": "ecoscribe.supervise:MacProc",
        "linux": "ecoscribe.supervise:LinuxProc",
    },
    "A frozen app can't lag the computer's input": {
        "windows": "ecoscribe.platform.windows.hook:HookClient",  # hooks in their own process
        "macos": ("not_needed", "macOS times out a stuck event tap by itself and Ecoscribe re-enables it"),
        "linux": "ecoscribe.platform.linux.keyhook:HookClient",
    },
    "Speakers + Remember voices (add-on)": {
        "windows": "ecoscribe.platform.windows.speakers:addon_exe",  # the old Dictado Speakers still found
        "macos": "ecoscribe.platform.macos.speakers:addon_exe",  # Ecoscribe Speakers.app (the old Dictado Speakers.app still found), pyannote on MPS
        "linux": "ecoscribe.platform.linux.speakers:addon_exe",
    },
    "Claude Code from the app (summaries, self-corrections)": {
        "windows": "ecoscribe.claude_cli:default_command",  # wsl.exe + bash login shell
        "macos": ("ticket", "dictado-1xg"),  # zsh login shell, not yet tried on the Mac
        "linux": "ecoscribe.claude_cli:default_command",
    },
    "Open ends a window process left without its window (it held the one-window lock)": {  # dictado-jaty
        "windows": "ecoscribe.platform.windows.ipc:end_stale_ui",
        "macos": ("ticket", "dictado-jaty.1"),  # the shared end-after-close already stops new leftovers
        "linux": "ecoscribe.platform.linux.ipc:end_stale_ui",
    },
    "Claude app connection (MCP)": {
        "windows": "ecoscribe.platform.windows.claude_link:config_files",
        "macos": "ecoscribe.platform.macos.claude_link:config_files",  # connect() is shared
        "linux": "ecoscribe.platform.linux.claude_link:config_files",
    },
    "Word confidence for Insights (clarity, words it wasn't sure of)": {
        "windows": "ecoscribe.engine:Engine",  # Engine.word_confidence: faster-whisper word timestamps, after the paste
        "macos": "ecoscribe.platform.macos.mlx_engine:MlxWhisperModel",  # the dictation's tokens aligned (find_alignment), ~0.56 s
        "linux": "ecoscribe.engine:Engine",  # the same faster-whisper word timestamps as Windows
    },
    "Window title at the paste (who a dictation was for: people / AI app)": {
        "windows": "ecoscribe.platform.windows.context:foreground_title",  # GetWindowText of the foreground window
        "macos": "ecoscribe.platform.macos.context:foreground_title",  # AXFocusedWindow's AXTitle (desktop check: dictado-9jc.7)
        "linux": "ecoscribe.platform.linux.context:foreground_title",
    },
    "App at the paste by a locale-independent id (people / AI app)": {
        "windows": ("not_needed", "process names (slack.exe) are the same in every language"),
        "macos": "ecoscribe.platform.macos.context:foreground_app",  # bundle id -> the English name coach knows (dictado-uee)
        "linux": "ecoscribe.platform.linux.context:foreground_app",
    },
    "Setup: permissions step (first run)": {
        "windows": ("not_needed", "Windows asks for no permission to listen, type or watch the keyboard"),
        "macos": "ecoscribe.platform.macos.permissions:status,open_pane,DICTATION",  # Api.setup_info / open_permission
        "linux": "ecoscribe.platform.linux.access:status,rows,fix",
    },
    "Setup: speech model download with progress": {
        "windows": "ecoscribe.models:ensure_local,prepare,is_ready",  # progress from the HF blobs (dictado-zpz)
        "macos": "ecoscribe.platform.macos.mlx_engine:ensure_mlx,is_cached_mlx",  # bytes from the HF blobs (dictado-kuu)
        "linux": "ecoscribe.models:ensure_local,prepare,is_ready",  # the Windows download (dictado-dbae.2)
    },
    "No NVIDIA GPU: setup and the app fetch the CPU speech model, with a word on screen": {
        "windows": "ecoscribe.models:no_gpu,CPU_MODEL,setup_models,cpu_model,cpu_choices",  # dictado-7t38, small cards gpu.too_small (5d6y); the pill: __main__._start_cpu_model; KB-Whisper small for Swedish (4w7f.5)
        "macos": ("not_needed", "every supported Mac has its GPU: mlx runs on Metal"),
        "linux": "ecoscribe.models:no_gpu,CPU_MODEL,setup_models,cpu_model,cpu_choices",  # no libcuda.so.1, or a small card (dictado-dbae.2)
    },
    "GPU runtime: the CUDA libraries download once, not in every installer": {
        "windows": "ecoscribe.gpu_runtime:ensure,Fetcher,dll_root",  # %LOCALAPPDATA%\\ecoscribe\\runtime\\<version> (dictado-7e1)
        "macos": ("not_needed", "no CUDA: mlx runs on Metal, which comes with macOS"),
        "linux": "ecoscribe.gpu_runtime:ensure,Fetcher,dll_root,preload,LINUX_LIBS",  # cuBLAS only, ~/.local/share/ecoscribe/runtime/<version> (dictado-dbae.2)
    },
    "Install a new version when the user presses Install now (pop-up when it's downloaded, Installing screen, opens again by itself)": {
        "windows": "ecoscribe.selfupdate:SelfUpdater,run_installer,request_install",  # the Inno Setup installer
        "macos": "ecoscribe.platform.macos.selfinstall:command,app_bundle,requirement,script",  # the .dmg: swaps Ecoscribe.app
        "linux": "ecoscribe.platform.linux.selfinstall:command,script,installed_dir",
    },
    "Files only the user's account can read (recordings, transcripts, settings, logs)": {
        "windows": ("not_needed", "Windows frozen (decision 0009); a user's own folders are private there already"),
        "macos": "ecoscribe.private:start,export_folder,exported,child_umask,tighten_later",  # shared: the umask, set first in main()
        "linux": "ecoscribe.private:start,export_folder,exported,child_umask,tighten_later",
    },
    "Installer": {
        "windows": "file:packaging/windows/ecoscribe.iss",
        "macos": "file:tools/build_mac.py",  # Ecoscribe.app + .dmg, signed so permissions survive updates
        "linux": "file:packaging/linux/install.sh",
    },
}
