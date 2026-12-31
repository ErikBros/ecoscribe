# Architecture

One page for whoever changes the code: what Ecoscribe is made of, where each thing lives, and the rules about what
never depends on what. It names only things that rarely change. The why behind each rule is in
[docs/decisions/](docs/decisions/README.md); what each platform has is in [FEATURES.md](FEATURES.md).

## What it is

A tray app for Linux and macOS (Windows frozen at 1.32.0, note 0009). A dictation key records the microphone, a local Whisper model turns speech into
text, and the text is pasted into whatever window has focus. It also records calls (the mic and the computer's
audio) and writes a transcript per meeting. Everything runs on the user's computer (note 0002).

It runs as a few processes of the same program, chosen by a flag in `ecoscribe/__main__.py`:

- **background app** (no flag): the key hook, the pill, the tray, dictation, call detection. `app.py` is its core.
- **window** (`--ui`): Settings, Home, meetings and search, a pywebview page (`window.py` + `web/`).
- **engine worker** (`--engine-worker`): the dictation model, started on demand, leaves when idle (`engine_proc.py`).
- **meeting / file worker** (`--meeting`, `--transcribe`): records or transcribes one session folder, one at a time.
- **watchdog** (`--supervise`), **MCP server** (`--mcp`), and on Windows the **key hook** (`--hook`).

## Codemap

Paths are under `ecoscribe/` unless they say otherwise.

- `__main__.py`: entry point and process flags. `app.py`: idle, recording and the one transcription worker.
- `audio.py`, `micgate.py`, `hotkeys.py`, `keystate.py`: microphone capture, mic unmute, the key and its tap rules.
- `engine.py`, `engine_proc.py`, `models.py`, `routing.py`: the faster-whisper engine, its worker process, the local
  model files, and which model transcribes which language.
- `text.py`, `segclean.py`, `replacements` in `config.py`, `corrections.py`, `command_mode.py`: cleanup of the text.
  `text.py` is rules only; the optional Claude steps go through `claude_cli.py`.
- `deliver.py`: paste into the focused window. `live.py`: the live text in the pill.
- `ui.py`, `meetui.py`, `notice.py`, `palette.py`, `glyphs.py`, `icon.py`: what the pill, tray and prompt box show.
- `detect.py`, `meetwatch.py`, `meetings.py`, `meeting.py`, `session_rec.py`, `flacw.py`: call detection, the one
  meeting worker, recording to FLAC.
- `transcribe.py`, `sessions.py`, `speakers.py`, `diarize.py`, `voices.py`: a session folder in, a transcript out,
  with Me / Others and optional speaker names.
- `keep.py`: how long finished meetings keep their audio and transcript, off until the user picks a time and says yes to
  the list; only the background app deletes, through `meetings.Controller`.
- `search.py`, `meaning.py`, `export.py`, `summary.py`, `todos.py`, `insights.py`, `coach.py`: what the window does
  with finished transcripts and dictations.
- `mcp_server.py`, `claude_link.py`: the read-only MCP server for Claude and its hookup (note 0003). `databox.py`:
  meeting text goes to Claude marked as data, from here, the copy buttons and `summary.py` alike.
- `config.py`, `tomlw.py`, `paths.py`: settings (TOML) and where every file lives. `private.py`: file modes, the first
  thing every process does: the app's files are for the user's account only, a download gets the usual modes.
- `crash.py`, `supervise.py`, `restart.py`, `spool.py`: crash reports, the watchdog, nothing lost on a restart.
- `updates.py`, `selfupdate.py`, `update_sig.py`, `whatsnew.py`: new versions (`update_sig.py`: the Linux update file's
  signature).
- `window.py` + `web/index.html`, `web/app.js`, `web/app.css`: the window. JavaScript reaches Python only through
  the `Api` class in `window.py`.
- `platform/base.py`: the platform contract, every OS capability and where each platform provides it.
- `platform/windows/`, `platform/macos/`: the OS code (key hook, paste, tray and pill drawing, audio routes,
  process tools, start at login). Shared modules such as `deliver.py`, `startup.py`, `context.py`, `ipc.py` and
  `winutil.py` pick the right one. `platform/linux/`: the third platform, empty until its dictado-dbae tickets land;
  until then the shared modules pick the Windows half on every OS but macOS, so on Linux a test that reaches a
  Windows- or macOS-only module skips, named (`tests/other_os.py`).

Outside the package:

- `tests/`: pytest (markers `gpu` and `win` for the GPU and the real desktop); `tests/ui/` runs the window's
  JavaScript in jsdom. `tools/quick_tests.sh` is the fast set.
- `tools/`: builds (`tools/build.py`, `tools/build_mac.py`), releases, benches, the privacy guard and checks.
- `packaging/`: the installers (`packaging/windows/ecoscribe.iss`, `packaging/macos/ecoscribe-mac.spec`).
- `docs/`: the user guides; `docs/decisions/`: the decision notes.

## Invariants

Each one is written as something that never happens. The test or note that holds it is in brackets.

- Feature code never imports `platform/windows/`, `platform/macos/` or `platform/linux/` directly; it goes through the dispatcher
  modules. The imports that exist today are a fixed list: the dispatcher modules, plus `__main__.py`, `ui.py` and
  `window.py`, each with its reason written beside it. [`tests/test_structure.py`, note 0001]
- `platform/windows/`, `platform/macos/` and `platform/linux/` never import each other. [`tests/test_structure.py`]
- An OS capability never exists on one platform without an entry for each other one (done, a ticket, or not needed).
  [`tests/test_platform_contract.py`]
- No module but `window.py` imports pywebview: the window stays its own process. [`tests/test_structure.py`]
- `paths.py` imports nothing else from the app, so anything can ask where files live. [`tests/test_structure.py`]
- `text.py` never calls Claude: the built-in cleanup is rules only and needs no network. [`tests/test_structure.py`]
- A keep time never deletes anything without a yes for exactly those days, nor a meeting in use. [`tests/test_keep.py`]
- No audio or recording ever leaves the computer; speech models run locally. [note 0002]
- The MCP server never changes a meeting. [`tests/test_mcp.py`, note 0003]
- A ticket file, a dictation or meeting text never lands in this repo. [`tests/test_repo_hygiene.py`,
  `tests/test_no_personal_data.py`, note 0005]
- A heavy run (GPU tests, benches) never starts while the user is at the computer. [`tests/test_heavy_gate.py`]
