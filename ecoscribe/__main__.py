"""Entry point: pythonw -m ecoscribe [--test ...]"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from pathlib import Path

from . import __version__, hotkeys, models, paths, private, winutil
from .engine import dictation_model


def parse(argv):
    ap = argparse.ArgumentParser(prog="ecoscribe")
    ap.add_argument("--test", action="store_true", help="accept injected keys, separate instance")
    ap.add_argument("--test-audio", help="wav file or folder with next_clip.txt instead of the mic")
    ap.add_argument("--log", help="log file path")
    ap.add_argument("--config", help="config.toml path")
    ap.add_argument("--no-tray", action="store_true")
    ap.add_argument("--no-sounds", action="store_true")
    ap.add_argument("--ui", action="store_true", help="open the Ecoscribe window")
    ap.add_argument("--page", default=None, help="window page: inicio, historial, ajustes, bienvenida")
    ap.add_argument("--restarted", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--selftest", metavar="WAV", help="load the engine, transcribe WAV, write a JSON result, exit")
    ap.add_argument("--out", help="where --selftest writes its JSON result")
    ap.add_argument("--transcribe", metavar="DIR", help="transcribe one session folder, then exit")
    ap.add_argument("--meeting", metavar="DIR", help="record + live-transcribe a meeting into DIR until stopped")
    ap.add_argument("--speakers", metavar="DIR", help="tell the remote speakers apart in a finished session (needs the add-on)")
    ap.add_argument("--summarize", metavar="DIR", help="write summary.md for one session with Claude Code, then exit")
    ap.add_argument("--engine-worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--mcp", action="store_true", help="read-only MCP server over stdio, for the Claude app")
    ap.add_argument("--meaning-index", action="store_true", help="bring the search-by-meaning index up to date, then exit")
    ap.add_argument("--supervise", action="store_true", help=argparse.SUPPRESS)  # the watchdog (t0u.37)
    ap.add_argument("--after-crash", metavar="REPORT", help=argparse.SUPPRESS)
    ap.add_argument("--after-update", action="store_true", help=argparse.SUPPRESS)  # dictado-9zeo.1
    ap.add_argument("--audio-check", action="store_true", help="Linux: can a mic open through the system's sound? "
                    "exit 0 yes, 1 no (run after an install, dictado-diun)")
    ap.add_argument("--signature-check", action="store_true", help="Linux: can this build check an update's signature? "
                    "exit 0 yes, 1 no (run on every build, dictado-9zeo.5)")
    return ap.parse_args(argv)


PATH_ARGS = ("test_audio", "log", "config", "selftest", "out", "transcribe", "meeting", "speakers", "summarize",
             "after_crash")


def settle_cwd(args, home: Path | None = None) -> None:
    """Run from the home folder, never from the folder we were started in (dictado-531s): that folder can be
    deleted while we run, and every child then inherits a missing working folder (the speech library refuses
    to load in one). Relative path arguments are made absolute first, while they still resolve."""
    for name in PATH_ARGS:
        value = getattr(args, name, None)
        if value:
            try:
                setattr(args, name, os.path.abspath(value))
            except OSError:  # the start folder is already gone: a relative path can't be found anyway
                pass
    try:
        os.chdir(home or Path.home())
    except OSError:
        pass


def again_args(argv: list[str]) -> list[str]:
    """The arguments to start this app again with (a Settings restart, a failed install): never the one-off
    --restarted and --after-update (dictado-9zeo.1: only the start right after an Install now opens the window)."""
    return [a for a in argv if a not in ("--restarted", "--after-update")]


def open_after_update(args, open_ui) -> bool:
    """dictado-9zeo.1: the new version's first start after an Install now (Setup's /OPENHOME=1, the Mac script's
    `open --args --after-update`) opens the window on Home, so the update visibly finishes by itself. A start from
    the login Run key or login item, a watchdog restart or a Quit-time install opens nothing."""
    if not getattr(args, "after_update", False):
        return False
    open_ui("inicio")
    return True


def _migrate_from_script(log) -> None:
    """The installed app replaces the 1.0 script deploy: its Startup shortcut would
    otherwise start a second engine at login (double paste)."""
    lnk = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Dictado.lnk"
    try:
        if lnk.exists():
            lnk.unlink()
            log.info("removed old script Startup shortcut %s", lnk)
    except OSError:
        log.exception("could not remove %s", lnk)


def _migrate_run_key(log) -> None:
    """Start with Windows was the "Dictado" Run value before the rename (dictado-c9u); on the Mac, the
    com.erikbros.dictado LaunchAgent. On if the old one was on, the old one removed."""
    from . import startup
    if not startup.app_command():
        return
    try:
        old = startup.get(startup.OLD_NAME)
        cur = startup.get()
        if old is not None or (cur and "dictado" in cur.lower()):  # Ecoscribe 1.6.0 pointed at Dictado.exe
            startup.enable(startup.app_command())
            startup.disable(startup.OLD_NAME)
            log.info("Run key %s / %s -> %s", old, cur, startup.app_command())
    except Exception:
        log.exception("could not move the Run key")


def decide_launch(have_mutex: bool, restarted: bool, test: bool) -> str:
    """run | wait | open_ui | exit. A second launch must never start a second engine
    (two hooks would paste everything twice)."""
    if have_mutex:
        return "run"
    if restarted:
        return "wait"
    return "exit" if test else "open_ui"


def _loaded_nvidia_dlls() -> list[str]:
    if sys.platform.startswith("linux"):  # /proc/self/maps: libcuda, cuBLAS, CTranslate2 (dictado-dbae.14)
        from . import gpu_runtime
        return gpu_runtime.loaded_libs()
    try:
        import win32api
        import win32process
        mods = win32process.EnumProcessModules(win32api.GetCurrentProcess())
        names = [win32process.GetModuleFileNameEx(win32api.GetCurrentProcess(), m) for m in mods]
        return sorted({Path(n).name for n in names if "nvidia" in n.lower() or "ctranslate2" in n.lower()})
    except Exception as e:
        return [f"error: {e}"]


_KEEP: list = []


def _runtime_dir() -> str | None:
    """Where this process takes the CUDA DLLs from when it is the GPU runtime pack (dictado-7e1)."""
    try:
        from .gpu_runtime import dll_root
        p = dll_root()
        return str(p) if p else None
    except Exception as e:
        return f"error: {e}"


def selftest(wav: str, out: str | None) -> int:
    """Proves a (frozen) build can load CUDA + VAD + model and transcribe."""
    import json
    import os as _os
    winutil.add_cuda_dll_dirs()
    from .audio import read_wav
    from .config import TextCfg, WhisperCfg
    from .engine import Engine
    res = {"ok": False}
    try:
        e = Engine(WhisperCfg(), TextCfg())
        _KEEP.append(e)  # never destroyed: see Engine._retired
        t0 = time.monotonic()
        e.load()
        res["load_s"] = round(time.monotonic() - t0, 2)
        audio = read_wav(Path(wav))
        e.transcribe(audio)
        r = e.transcribe(audio)
        res.update(ok=e.device in ("cuda", "mlx") and bool(r.text), device=e.device, fallback=e.fallback_reason,
                   ms=r.ms, text=r.text, lang=r.lang, frozen=bool(getattr(sys, "frozen", False)),
                   exe=sys.executable, pid=_os.getpid(), nvidia_dlls=_loaded_nvidia_dlls(),
                   gpu_runtime=_runtime_dir())
    except Exception as ex:  # report, don't crash silently in a windowed exe
        res["error"] = f"{type(ex).__name__}: {ex}"
    data = json.dumps(res, ensure_ascii=False)
    if out:
        Path(out).write_text(data, encoding="utf-8")
    elif sys.stdout:
        print(data)
    return 0 if res["ok"] else 1


MANUAL = "_manual"  # meeting_langs.json key: language of the last meeting started by hand


def _calendar_feed(cfg, data, ctl, log):
    """t0u.35: the secret iCal link, if set: names meetings. Downloads in the background
    (at most every 10 min), never blocks a call."""
    from .calendar_ics import CalendarFeed
    from .gcal import GoogleCalendar
    if cfg.meetings.calendar_url:
        feed = CalendarFeed(cfg.meetings.calendar_url, data)
        if not feed.url:
            log.warning("calendar link in config.toml isn't a calendar link; meetings keep their default name")
            return None
    else:  # dictado-k19: signed in to Google Calendar instead of the iCal link
        feed = GoogleCalendar(data)
        if not feed.connected:
            return None
    ctl.calendar = feed

    def loop():
        while True:
            try:
                feed.refresh()
            except Exception:
                log.exception("calendar refresh failed")
            time.sleep(60)
    threading.Thread(target=loop, name="ecoscribe-calendar", daemon=True).start()
    log.info("calendar on")
    return feed


def _start_gpu_runtime(cfg, data, status_path, ui, engine, log):
    """dictado-7e1: the installed app fetches the CUDA libraries once (gpu_runtime.py), in the background,
    while dictation runs on the CPU. status.json "gpu_runtime" says how far it is; the pill says when it
    starts, fails (once) and is done. No NVIDIA driver, or one too old for CUDA 12: nothing to fetch."""
    from . import gpu, gpu_runtime, status
    m = gpu_runtime.manifest()
    if cfg.whisper.device == "cpu" or not gpu_runtime.needed(m):
        status.write(status_path, gpu_runtime=None)  # nothing to fetch: no word left from an earlier run
        return None
    base = {"version": m["version"]}
    if gpu_runtime.dll_root(data, m):
        status.write(status_path, gpu_runtime={"state": "ready", **base})
        return None
    driver = gpu.driver_cuda()
    if not driver or driver < m.get("min_driver", gpu_runtime.MIN_DRIVER):
        log.info("GPU runtime not fetched: NVIDIA driver runs CUDA %s, needs %s", driver, m.get("min_driver"))
        status.write(status_path, gpu_runtime={"state": "no_gpu" if not driver else "old_driver", **base})
        return None
    told: set = set()

    def on_state(state, **info):
        status.write(status_path, gpu_runtime={"state": state, **base, **info})
        if state == "downloading" and state not in told:
            told.add(state)
            ui.flash(f"Getting Ecoscribe's GPU part ({int(m['size']) // 10**6} MB, once). "
                     "Dictation works on the CPU meanwhile.", 8.0)
        elif state == "failed" and state not in told:
            told.add(state)
            ui.flash(f"Couldn't get the GPU part: {info.get('error')}. Dictating on the CPU; "
                     f"trying again in {max(1, int(info.get('retry_s', 60)) // 60)} min.", 10.0)
        elif state == "ready":
            winutil.add_cuda_dll_dirs()
            if hasattr(engine, "renew"):
                engine.renew()  # the worker on the CPU makes way: the next dictation runs on the GPU
            elif getattr(engine, "device", None) == "cpu":
                log.info("GPU runtime ready: the in-process engine uses it from the next start")
            if told:
                ui.flash("GPU part installed: dictation runs on the GPU now.", 6.0)
    return gpu_runtime.Fetcher(data, m, on_state, legacy=gpu_runtime.legacy_dir()).start()


def _start_cpu_model(cfg, ui, log):
    """dictado-7t38: without an NVIDIA GPU, dictation runs on the small model on the CPU. Fetch it at start with a
    word on the pill, instead of silently inside the first dictation (which then looked like it hung)."""
    from . import models
    if not models.no_gpu(cfg.whisper) or models.is_ready(models.CPU_MODEL):
        return None
    fetch = models.fetch_cpu_model()

    def tell():
        ui.flash(f"Getting the speech model for this computer ({models.SIZES[models.CPU_MODEL] // 10**6} MB, once). "
                 "Dictation waits for it.", 8.0)
        fetch.join()
        if err := models.cpu_fetch()["error"]:
            ui.flash(f"Couldn't get the speech model ({err}). Check the connection; the next dictation tries again.", 10.0)
        else:
            log.info("CPU speech model ready")
            ui.flash("Speech model ready: dictation works now.", 6.0)
    t = threading.Thread(target=tell, name="ecoscribe-cpu-model-pill", daemon=True)
    t.start()
    return t


def _cpu_model_wait(ui):
    """App.model_wait on a PC without an NVIDIA GPU: a dictation that comes before the model waits for it, the pill
    showing how far, then goes on (dictado-7t38). Fetches it when nothing is (setup skipped, an earlier try failed)."""
    from . import models

    def wait():
        if models.is_ready(models.CPU_MODEL):
            return
        fetch = models.fetch_cpu_model()
        while fetch.is_alive():
            st = models.cpu_fetch()
            ui.flash(f"Getting the speech model for this computer: {st['done'] // 10**6} of "
                     f"{(st['total'] or models.SIZES[models.CPU_MODEL]) // 10**6} MB. Your dictation is typed when it's here.", 4.0)
            fetch.join(2.0)
        if err := models.cpu_fetch()["error"]:
            ui.flash(f"Couldn't get the speech model ({err}). Check the connection.", 10.0)
    return wait


def _thread(fn) -> None:
    threading.Thread(target=fn, name="ecoscribe-never", daemon=True).start()


def never_action(ctl, watch, flash, shown: dict, start=_thread):
    """dictado-p49p.5: the open meeting chip's Never for <App>, clicked on the UI thread. `shown` is the meeting the
    chip showed (its folder and app, kept by the poll). Off the UI thread: that recording is thrown away (only if it
    still records), the app joins the never-record list and the rest of the call records nothing; a short notice."""
    from . import meetui

    def on_never(_view=None):
        d, app = shown.get("dir"), shown.get("app")
        if not app:
            return

        def work():
            if d:
                ctl.discard_meeting(d)
            watch.never(app)
            flash(f"{meetui.app_name(app)} won't be recorded again", 4.0)
        start(work)
    return on_never


def _start_meetings(cfg, data, ui, root, log, app=None, config_path=None):
    """Controller (one worker at a time), detector thread, prompt box, 1 s poll on the tk thread."""
    from . import ipc, meetui
    from .meetings import Controller
    from .meetwatch import MeetWatch
    if sys.platform == "darwin":
        from .platform.macos.shell import PromptWindow
    elif sys.platform.startswith("linux"):
        from .platform.linux.shell import PromptWindow
    else:
        from .platform.windows.shell import PromptWindow
    try:
        ctl = Controller(data, cfg)
    except Exception:
        log.exception("meetings controller failed; meetings are off")
        return None, None
    feed = _calendar_feed(cfg, data, ctl, log)

    def ui_prompt(kind, app=None, lang=None):
        if kind == "start" and feed is not None:  # a call: fetch the calendar now, for its name
            threading.Thread(target=feed.refresh, kwargs={"force": True}, name="ecoscribe-calendar", daemon=True).start()
        ui.prompt(kind, app, lang)
    from .config import add_never_app
    cfg_path = Path(config_path) if config_path else paths.config_path()
    watch = MeetWatch(ctl, cfg, ui_prompt=ui_prompt, data_dir=data,
                      save_never=lambda a: add_never_app(cfg_path, a))  # the config this app runs with (dictado-p49p.5)
    ctl.name_now = watch.meet_name  # no calendar event: the Meet tab's name (dictado-4ar)

    def on_answer(prompt, choice, lang):
        if choice == "abrir":
            ipc.open_ui("reuniones/" + Path(prompt.app).name)
        elif choice == "mic":  # "Didn't hear you, twice": the mic picker and its test
            ipc.open_ui("ajustes")
        elif choice == "claude":  # "Command mode is off": Settings at the With Claude card
            ipc.open_ui("ajustes/claude")
        elif choice == "todos":  # dictado-xuu: the week's to-dos, on Home
            ipc.open_ui("inicio/todos")
        elif choice == "cambiar_idioma":  # dictado-9z99: the call is in another language: switch, and remember it
            m = ctl.state().get("meeting")
            if m and m["dir"] == prompt.app and prompt.lang and ctl.set_lang(prompt.lang):
                watch.remember(m.get("app"), prompt.lang)
        elif choice == "nunca":  # dictado-p49p.5: Never for <App> on the start box
            watch.answer(choice, lang, app=prompt.app)
        else:
            watch.answer(choice, lang)
    ui.prompts = PromptWindow(root, on_answer)
    shown: dict = {"dir": None, "app": None}  # the meeting the pill's chip shows (dictado-p49p.5)
    if ui.overlay is not None and hasattr(ui.overlay, "on_never"):  # Linux; the Mac chip: dictado-p49p.7
        ui.overlay.on_never = never_action(ctl, watch, ui.flash, shown)
    if cfg.meetings.mode != "off":
        watch.start()
    from . import commands
    commands.Watcher(data, commands.handler_for(ctl, watch, MANUAL, app=app)).start()  # the window's buttons
    from . import meet_sources
    tracker = meetui.Tracker()
    lang_offer = meetui.LangOffer()  # dictado-9z99
    from .summary import Sweeper
    sweeper = Sweeper(cfg, ctl.root, ipc.spawn)
    from . import meaning
    meaning_sweeper = meaning.Sweeper(cfg, ctl.root, ipc.spawn)
    from . import keep
    keeper = keep.Sweeper(data, cfg_path, ctl.root)  # dictado-8db4: the keep times; reads the settings file itself
    from . import todos
    collector = todos.Collector(cfg, ctl.root, data / todos.DIR)

    def poll():
        try:
            ctl.poll()
            st = ctl.state()
            busy = {x["dir"] for x in (st["meeting"], st["job"], st["next_meeting"]) if x} | set(st["queue"])
            for d in sweeper.tick(busy):
                log.info("summary ready %s", Path(d).name)
                ui.prompt("summary", str(d), None)  # dictado-nl5: Open goes to the meeting, summary on top
            meaning_sweeper.tick(busy | ({str(sweeper.dir)} if sweeper.proc is not None else set()))
            ctl.sweep(keeper, [sweeper.dir] if sweeper.proc is not None else (), meaning_sweeper.reading)
            week = collector.tick()
            if week:  # dictado-xuu: Sunday evening, once
                ui.prompt("todos", todos.count_line(week), None)
            line = meetui.last_live_line(st["meeting"]["dir"]) if st["meeting"] else None
            view = meetui.meeting_view(st, time.time(), line,
                                       mic_off=bool(st["meeting"]) and meet_sources.mic_off(st["meeting"]["dir"]))
            m = st["meeting"] or {}
            shown.update(dir=m.get("dir"), app=m.get("app"))
            ui.set_meeting(st, view)
            for kind, d in tracker.update(st):
                ui.prompt(kind, d, None)
            offer = lang_offer.update(st)
            if offer:
                ui.prompt("lang?", offer[0], offer[1])
        except Exception:
            log.exception("meetings poll failed")
        root.after(1000, poll)
    root.after(1000, poll)
    log.info("meetings on: mode=%s", cfg.meetings.mode)
    return ctl, watch


def main(argv=None) -> int:
    private.start()  # first: every file from here on is the user's alone
    argv_in = argv
    try:  # dictado-c9u: the Dictado folders become the Ecoscribe ones, before anything opens a file there
        renamed = paths.migrate_all()
    except Exception as e:
        renamed = [("dictado folders", "", f"error: {e}")]
    raw = sys.argv[1:] if argv is None else argv
    if raw[:1] == ["--hook"]:  # the hooks' own small process (t0u.37): nothing else loads
        if sys.platform.startswith("linux"):  # the keyboard grab (ecoscribe/platform/linux/keyhook.py)
            from .platform.linux.keyhook import hook_process_main
        else:
            from .platform.windows.hook import hook_process_main
        winutil.hard_exit(hook_process_main(raw[1:]))
    args = parse(sys.argv[1:] if argv is None else argv)
    if getattr(sys, "frozen", False):  # the installed app (dev runs keep their folder: -m needs it)
        settle_cwd(args)
    if args.transcribe:  # worker process: no mutex, no hook/tray/tk
        from .transcribe import main as transcribe_main
        winutil.hard_exit(transcribe_main(args.transcribe))
    if args.audio_check:  # after an install: a build that can't reach the system's sound never counts as installed
        from .audio import system_audio_check
        winutil.hard_exit(system_audio_check())
    if args.signature_check:
        from .update_sig import self_check
        winutil.hard_exit(self_check())
    if args.supervise:  # the watchdog: restarts the background app after a crash (t0u.37)
        from .supervise import main as supervise_main
        winutil.hard_exit(supervise_main())
    if args.mcp:  # the Claude app's child process: stdio only, no mutex, no UI
        from .mcp_server import main as mcp_main
        winutil.hard_exit(mcp_main(args.config))
    if args.meaning_index:  # worker process (dictado-2i1): the embedding model on the CPU, no UI
        from .meaning import main as meaning_main
        winutil.hard_exit(meaning_main(args.config))
    if args.engine_worker:  # on-demand dictation model, serves the background app over pipes
        from .engine_proc import worker_main
        winutil.hard_exit(worker_main(args.config))
    if args.meeting:
        from .meeting import main as meeting_main
        winutil.hard_exit(meeting_main(args.meeting))
    if args.speakers:
        from .diarize import main as speakers_main
        winutil.hard_exit(speakers_main(args.speakers))
    if args.summarize:  # worker process (dictado-crf): one Claude call, no UI
        from .summary import main as summary_main
        winutil.hard_exit(summary_main(args.summarize, args.config))
    if args.selftest:
        winutil.hard_exit(selftest(args.selftest, args.out))
    if args.ui:
        winutil.set_dpi_aware()
        from .window import main as window_main
        winutil.hard_exit(window_main(args.page))  # dictado-jaty: never wait on a leftover thread once it closed
    winutil.set_dpi_aware()
    data = paths.data_dir()
    log_path = Path(args.log) if args.log else data / ("ecoscribe-test.log" if args.test else "ecoscribe.log")
    winutil.setup_logging(log_path, logging.DEBUG if args.test else logging.INFO)
    log = logging.getLogger("ecoscribe")
    for noisy in ("faster_whisper", "httpx", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    from . import ipc, status
    for old, new, what in renamed:
        if what != "none":
            log.info("rename: %s -> %s: %s", old, new, what)
    if getattr(sys, "frozen", False) and not args.test:
        _migrate_from_script(log)
        _migrate_run_key(log)
        try:
            from . import claude_link
            for f in claude_link.relink_old(claude_link.config_files(), claude_link.server_entry()):
                log.info("Claude app link renamed dictado -> ecoscribe in %s", f)
        except Exception:
            log.exception("could not rename the Claude app link")
    mutex = "Local\\EcoscribeTest" if args.test else "Local\\EcoscribeSingleInstance"
    action = decide_launch(winutil.single_instance(mutex), args.restarted, args.test)
    if action == "wait":
        for _ in range(150):  # old copy is cleaning up; it released the mutex just before spawning us
            time.sleep(0.1)
            if winutil.single_instance(mutex):
                action = "run"
                break
    if action != "run":
        if action == "open_ui":
            log.info("already running: opening the window")
            ipc.open_ui(args.page)
        else:
            log.info("already running, exiting")
        return 0
    status_path = data / ("status-test.json" if args.test else "status.json")
    if sys.platform != "win32":  # logout, Activity Monitor > Quit, systemd: a quit, not a crash (the watchdog leaves)
        import signal

        def _on_term(*_):
            status.write(status_path, state="stopped")
            log.info("SIGTERM: quitting")
            winutil.hard_exit(0)
        signal.signal(signal.SIGTERM, _on_term)
    status.write(status_path, state="loading", error=None, version=__version__, test=args.test)
    (data / ("ecoscribe-test.pid" if args.test else "ecoscribe.pid")).write_text(str(os.getpid()))
    log.info("ecoscribe %s starting pid=%d test=%s", __version__, os.getpid(), args.test)
    # dictado-cgj9: off the efficiency cores in both dictation modes, before any thread starts. On demand, this
    # windowless process was left to Windows' power throttling and its main thread stalled for seconds while a
    # speakers job loaded the CPU; the in-process engine needs it for the model too (dictado-n2gd).
    log.info("full_speed=%s", "yes" if winutil.full_speed() else "no")
    try:  # t0u.37: a native crash leaves every thread's Python stack in crashes/live/fault-<pid>.log
        from . import crash
        crash.enable(data, os.getpid())
        if not args.test:
            crash.record(data, __version__, "starts")  # dictado-dhr: the health counts' denominator
    except Exception:
        log.exception("crash logging not enabled")
    winutil.add_cuda_dll_dirs()

    from . import config as config_mod
    from .app import App
    from .audio import FileSource, Recorder
    from .deliver import deliver
    from .engine import Engine
    from .micgate import MicGate
    from .ui import Ui
    if sys.platform == "darwin":  # one AppKit main loop owns the menu bar item and the panels (uat.5)
        from .platform.macos.keyhook import HookThread
        from .platform.macos.shell import Overlay, Root, Sounds, Tray
    elif sys.platform.startswith("linux"):  # Qt on XWayland: the tray, the pill on top (ecoscribe/platform/linux/shell.py)
        from .platform.linux.keyhook import HookThread
        from .platform.linux.shell import Overlay, Root, Sounds, Tray
    else:
        import tkinter as tk

        from .platform.windows.hook import HookThread
        from .platform.windows.shell import Overlay, Tray
        from .ui import Sounds

    try:
        cfg = config_mod.load(Path(args.config) if args.config else paths.config_path())
    except Exception:
        log.exception("bad config, using defaults")
        cfg = config_mod.Config()
    if not args.test and sys.platform != "win32":  # what is there already gets the same file modes
        from . import sessions
        private.tighten_later(data, sessions.root_dir(cfg.transcribe.root),
                              None if args.config else paths.config_path())
    from . import meetui
    meetui.use_langs(cfg)  # the meeting languages (dictado-f9wr)
    if cfg.ui.debug_log:  # Settings > Troubleshooting > Detailed logging (t0u.37)
        logging.getLogger().setLevel(logging.DEBUG)
        log.info("detailed logging on")

    root = Root() if sys.platform == "darwin" or sys.platform.startswith("linux") else tk.Tk()
    root.withdraw()
    hint = hotkeys.cancel_hint(cfg.hotkey.key)
    if sys.platform == "darwin":  # the Mac pill says how to finish and cancel (ecoscribe/platform/macos/shell.py)
        from .platform.macos.shell import cancel_hint as mac_hint
        hint = mac_hint(cfg.hotkey)
    overlay = Overlay(root, hint=hint) if cfg.ui.overlay else None
    if overlay and hasattr(overlay, "remember_at"):  # the pill stays where it was dragged (dictado-06i; Mac: dictado-8dy)
        overlay.remember_at(data / "pill.json")
    sounds = Sounds(data / "sounds", enabled=cfg.ui.sounds and not args.no_sounds)
    ui = Ui(root, overlay, sounds)

    if args.test_audio:
        recorder, gate = FileSource(args.test_audio), None
    else:
        recorder = Recorder(cfg.audio, on_warning=lambda m: (log.warning(m), ui.flash(m)))
        gate = MicGate(cfg.audio.device, cfg.audio.unmute_volume, enabled=cfg.audio.unmute_while_recording)
    recorder.open()
    if overlay:
        overlay.level_fn = recorder.level

    if cfg.whisper.on_demand:  # the model lives in a worker started at the tap, gone after idle
        from .engine_proc import EngineProxy, spawn_worker
        def on_device(device, fallback):  # the status and the user learn where dictation really runs (dictado-kux)
            from . import gpu
            status.write(status_path, device=device, fallback=fallback,
                         model=models.cpu_model(cfg.whisper.languages) if fallback else dictation_model(cfg.whisper)[0])
            if fallback:
                log.warning("dictating on %s: %s", device, fallback)
                ui.flash(gpu.notice(fallback, gpu.driver_cuda()), 10.0)
        engine = EngineProxy(cfg.whisper, cfg.text, on_device=on_device,
                             spawn=lambda: spawn_worker(args.config))  # the worker reads the same config
    else:  # the model runs in this process, already at full speed since start (dictado-n2gd, dictado-cgj9)
        engine = Engine(cfg.whisper, cfg.text)
    from .spool import Spool
    from . import deliver as _deliver
    app = App(cfg, recorder, engine, deliver, ui, gate=gate, history_path=data / ("history-test.jsonl" if args.test else "history.jsonl"),
              spool=Spool(data / ("spool-test" if args.test else "spool")),
              undo=getattr(_deliver, "undo_paste", None), window_now=getattr(_deliver, "foreground_window", None),
              copy_selection=getattr(_deliver, "copy_selection", None))
    if overlay:  # dictado-eeta: the pill shows the language picked for this dictation (key + L)
        overlay.lang_fn = lambda: app.next_lang
    app.ready = False
    if not args.test:
        try:
            from . import models
            if models.no_gpu(cfg.whisper):
                app.model_wait = _cpu_model_wait(ui)
        except Exception:
            log.exception("CPU speech model check failed")
    app.start()

    meet_ctl, watch = _start_meetings(cfg, data, ui, root, log, app=app, config_path=args.config) \
        if not args.test else (None, None)
    if not args.test:
        try:
            _start_gpu_runtime(cfg, data, status_path, ui, engine, log)
        except Exception:
            log.exception("GPU runtime check failed; dictation runs on the CPU")
        try:
            _start_cpu_model(cfg, ui, log)
        except Exception:
            log.exception("CPU speech model check failed")

    pending_install: list = []  # dictado-nmo: (installer, asset, relaunch) to start as the app ends

    from . import selfupdate
    from .meetings import read_state as read_meetings
    updater = selfupdate.SelfUpdater(
        data, __version__, auto=lambda: cfg.ui.auto_update,
        meetings=lambda: meet_ctl.state() if meet_ctl else read_meetings(data),
        app_busy=lambda: app.state != "idle" or app._pending > 0,
        install=lambda p, a, relaunch: root.after(0, lambda: install_now(p, a, relaunch)),
        on_ready=lambda v: ipc.show_ui("inicio"))  # dictado-9zeo.1: the pop-up, over the page if already open

    def quit_app():
        log.info("quit requested")
        if not pending_install and not args.test:  # before the meeting stops: a call saving now means no install
            try:
                r = updater.at_quit()
                if r:
                    pending_install.append((*r, False))
            except Exception:
                log.exception("self-update: at quit")
        status.write(status_path, state="stopped")  # the watchdog reads this: a quit, not a crash
        if watch:
            watch.stop()  # first: no call detected now starts a meeting
        if meet_ctl:  # dictado-7n9r: no worker outlives the app; its session reruns at the next start
            try:
                meet_ctl.shutdown()
            except Exception:
                log.exception("meetings: shutdown at quit")
        app.shutdown()
        getattr(engine, "close", lambda: None)()
        recorder.close()
        if ui.tray:
            ui.tray.stop()
        root.after(0, root.destroy)

    if not (args.no_tray or os.environ.get("ECOSCRIBE_NO_TRAY")):  # env: survives a watchdog restart (checks)
        meet_kw = {}
        if meet_ctl:
            from . import meetui

            def toggle_meeting():
                if meet_ctl.state()["meeting"]:
                    meet_ctl.stop_meeting()
                else:
                    meet_ctl.start_meeting(watch.lang_for(MANUAL), app=watch.call_app_now())
            def start_in(lang):
                watch.remember(MANUAL, lang)
                meet_ctl.start_meeting(lang, app=watch.call_app_now())
            meet_kw = dict(meeting_label=lambda: meetui.tray_meeting_label(meet_ctl.state()),
                           on_meeting=toggle_meeting, open_meetings=lambda: ipc.open_ui("reuniones"),
                           meeting_state=meet_ctl.state, last_lang=lambda: watch.lang_for(MANUAL), start_meeting=start_in)
        from .languages import name as lang_name
        from .window import save_dictation_languages

        def set_dict_lang(code):
            """Tray > Dictation language: save, then the same restart as a Settings save."""
            try:
                save_dictation_languages(Path(args.config) if args.config else paths.config_path(), code)
            except Exception:
                log.exception("dictation language %s not saved", code)
                return
            log.info("dictation language -> %s from the tray", code)
            ipc.signal_reload(ipc.RELOAD_EVENT + ("-test" if args.test else ""))
        ui.tray = Tray(lambda: app, log_path, quit_app, open_window=lambda: ipc.open_ui(),
                       dict_langs=[("", "Auto")] + [(c, lang_name(c)) for c in cfg.whisper.languages]
                       if len(cfg.whisper.languages) > 1 else None,
                       dict_lang=lambda: app.next_lang or "", set_dict_lang=lambda c: app.set_next_language(c),
                       **meet_kw)

    def install_now(path, asset, relaunch):
        """dictado-nmo, on the main thread: still nothing busy? Then quit; the installer starts as we end."""
        updater.start_install(path, asset, relaunch, pending_install, quit_app)

    def restart():
        """Settings were saved: come back with the new config (a clean re-exec)."""
        from .restart import do_restart
        log.info("reload requested: restarting")
        status.write(status_path, state="restarting")
        argv = again_args(sys.argv[1:] if argv_in is None else argv_in)
        do_restart(
            spawn=lambda: ipc.spawn(argv + ["--restarted"]),
            cleanup_steps=[("app", app.shutdown), ("engine", getattr(engine, "close", lambda: None)), ("hook", hook.stop),
                           ("gate", lambda: gate and gate.restore()), ("mic", recorder.close),
                           ("tray", lambda: ui.tray and ui.tray.stop())],
            release=winutil.release_instance,
            exit_fn=winutil.hard_exit,
            on_spawn_fail=lambda: (status.write(status_path, state="ready" if app.ready else "loading"),
                                   ui.flash("Couldn't restart: settings apply the next time Ecoscribe starts")))

    from .hotkeys import ComboMatcher, combo_vks
    # macOS: the event tap stays in-process (macOS times out a slow tap instead of lagging the keyboard)
    use_proc = cfg.limits.hook_process and sys.platform != "darwin"  # test instances too: run_e2e exercises the real path
    hook_cls, hook_kw = HookThread, {}
    if use_proc and sys.platform.startswith("linux"):  # the keyboard grab in its own process (dictado-dbae.3)
        from .platform.linux.keyhook import HookClient, spawn_hook_process
        hook_cls, hook_kw = HookClient, {"spawn": spawn_hook_process}
    elif use_proc:
        from .platform.windows.hook import HookClient, spawn_hook_process
        hook_cls, hook_kw = HookClient, {"spawn": spawn_hook_process}
    hook_kw["numpad_enter"] = cfg.hotkey.numpad_enter  # the numpad's Enter as a second dictation key (5ph; Mac: 1k7)
    from .hotkeys import normalize_command  # Command mode's keys (dictado-a1d; the Mac: dictado-waw)
    try:
        hook_kw["command_key"] = normalize_command(cfg.text.command_key, cfg.hotkey.key)
    except ValueError as e:  # a hand-edited config.toml: the default keys, and say why in the log
        log.warning("command_key %r not used (%s): dictation key + E", cfg.text.command_key, e)
    hook = hook_cls(app.on_action, cfg.hotkey.vk, cfg.hotkey.max_tap_s, **hook_kw,
                      combo=ComboMatcher(cfg.hotkey.key) if combo_vks(cfg.hotkey.key) else None,
                      accept_injected=args.test, reinstall_s=cfg.limits.hook_reinstall_s,
                      swallow_cancel=lambda: app.state == "recording",
                      hold=cfg.hotkey.hold_to_talk and not combo_vks(cfg.hotkey.key), hold_s=cfg.hotkey.hold_s)
    hook.start()
    if sys.platform == "darwin":  # say which permission is missing instead of a dead hotkey (pre-mortem #3)
        def _permissions():
            hook.ready.wait(5)
            from .platform.macos import permissions

            def changed(st, before):  # first check, then each grant while running (dictado-6qp)
                status.write(status_path, permissions=st, key_tap=bool(hook.ok))
                missing = permissions.missing(st=st)
                if before is None:
                    if missing:
                        log.warning("missing macOS permissions: %s (key tap ok=%s)", ", ".join(missing), hook.ok)
                        ui.flash("Ecoscribe needs " + " + ".join(missing) + ": see Settings", )
                    return
                got = [permissions.PANES[k][0] for k, on in st.items() if on and not before.get(k)]
                log.info("macOS permission granted: %s (still missing: %s)", ", ".join(got) or "-",
                         ", ".join(missing) or "none")
                if not hook.ok and st.get("accessibility") and st.get("input"):
                    # a key tap starts only at launch: come back with one, so the first-run setup's "Try your first
                    # dictation" works right after the switches go on (dictado-zpz Mac run)
                    log.info("dictation permissions on without a key tap: restarting to install it")
                    root.after(0, restart)
            permissions.watch(changed)
        threading.Thread(target=_permissions, name="ecoscribe-permissions", daemon=True).start()

    if sys.platform.startswith("linux"):  # the paste keyboard and the KWin bridge ready before the first paste (dbae.5)
        def _paste_ready():
            from .platform.linux import keys as paste_keys, kwin
            paste_keys.warm()
            kwin.bridge(wait_s=0)
            from .platform.linux import atspi
            marker = paths.data_dir() / "run" / "atspi-enabled"  # dictado-dbae.16: who switched accessibility on
            if getattr(cfg.text, "read_inside_windows", False):  # Settings switch: AT-SPI on
                import atexit
                atspi.start(wait_s=0, marker=marker)
                atexit.register(atspi.stop)  # accessibility back to how it was at a quit
            else:
                atspi.release(marker)  # switched off in Settings: the restart skipped the exit steps
        threading.Thread(target=_paste_ready, name="ecoscribe-paste-ready", daemon=True).start()

    if sys.platform.startswith("linux"):  # say why the key is dead instead of a silent hotkey (dictado-dbae.3)
        def _keyboard():
            hook.ready.wait(10)
            status.write(status_path, key_tap=bool(hook.ok), key_reason=getattr(hook, "reason", ""))
            if not hook.ok:
                log.warning("dictation key not available: %s", getattr(hook, "reason", ""))
                ui.flash("Ecoscribe can't read the keyboard: see Settings", 8.0)
        threading.Thread(target=_keyboard, name="ecoscribe-keyboard-check", daemon=True).start()

    # only now: restart() needs the hook to exist
    watcher = ipc.ReloadWatcher(lambda: root.after(0, restart),
                                ipc.RELOAD_EVENT + ("-test" if args.test else ""))
    watcher.start()
    if not args.test and not (data / "welcome_done").exists():
        ipc.open_ui("bienvenida")
    elif not args.test:
        open_after_update(args, ipc.open_ui)

    def load_model():
        if cfg.whisper.on_demand:
            app.ready = True
            status.write(status_path, state="ready", error=None, device=engine.device, fallback=None,
                         model=dictation_model(cfg.whisper)[0], on_demand=True, mic=recorder.device_name,
                         fell_back=recorder.fell_back, languages=cfg.whisper.languages, hotkey=cfg.hotkey.key)
            log.info("ready on_demand model=%s idle_exit_s=%.0f mic=%s", dictation_model(cfg.whisper)[0],
                     cfg.whisper.idle_exit_s, recorder.device_name)
            after_ready()
            return
        t0 = time.monotonic()
        ui.flash("Loading the model…")
        try:
            engine.load()
        except Exception:
            log.exception("model load failed")
            status.write(status_path, state="error", error="model load failed")
            ui.flash("Error loading the model, see the log")
            return
        app.ready = True
        status.write(status_path, state="ready", error=None, device=engine.device, fallback=engine.fallback_reason,
                     model=dictation_model(cfg.whisper)[0] if engine.device == cfg.whisper.device else models.cpu_model(cfg.whisper.languages),
                     mic=recorder.device_name, fell_back=recorder.fell_back, languages=cfg.whisper.languages,
                     hotkey=cfg.hotkey.key)
        log.info("ready model=%s device=%s load_s=%.1f mic=%s fell_back=%s",
                 dictation_model(cfg.whisper)[0] if engine.device == cfg.whisper.device else models.cpu_model(cfg.whisper.languages), engine.device,
                 time.monotonic() - t0, recorder.device_name, recorder.fell_back)
        if engine.fallback_reason:
            ui.flash("No GPU: slow mode")
        else:
            after_ready()

    def recover_spool():  # t0u.37: a dictation a crash cut off goes to History
        threading.Thread(target=app.recover, name="ecoscribe-recover", daemon=True).start()

    def after_ready():
        if args.after_crash:  # t0u.37: never a silent restart
            log.warning("restarted after a crash: %s", args.after_crash)
            ui.flash("Ecoscribe crashed and restarted. Report saved.", 8.0)
        else:
            ui.flash(f"Ecoscribe ready: {hotkeys.how(cfg.hotkey.key)}")
        recover_spool()

    threading.Thread(target=load_model, name="ecoscribe-load", daemon=True).start()
    if not args.test:  # dictado-cjk: a newer version? once a day, in the background; Home shows it
        from . import updates
        try:
            selfupdate.after_start(data, __version__)  # dictado-nmo: did the last install work?
        except Exception:
            log.exception("self-update: after start")
        updates.start(data, cfg.ui.update_check, updater=updater if selfupdate.SUPPORTED else None)
        if selfupdate.SUPPORTED and cfg.ui.update_check:  # dictado-9zeo.1: Install now is read within a second
            selfupdate.PressWatcher(data, updater).start()
    if not args.test and (sys.platform != "win32" or getattr(sys, "frozen", False)
                          or os.environ.get("ECOSCRIBE_SUPERVISE")):
        from . import supervise

        def keep_watchdog():  # started now, and again if it ever goes missing
            threading.Thread(target=supervise.ensure, args=(log,), daemon=True).start()
            root.after(60_000, keep_watchdog)
        root.after(2000, keep_watchdog)
    try:  # t0u.37: a frozen main thread leaves every thread's stack in crashes/live/
        from .crash import FreezeWatch
        freeze = FreezeWatch(data, os.getpid(), version=None if args.test else __version__).start()

        def beat():
            freeze.beat()
            root.after(500, beat)
        root.after(500, beat)
    except Exception:
        log.exception("freeze watch not started")
    try:
        root.mainloop()
    finally:
        hook.stop()
        if gate:
            gate.restore()
        for path, asset, relaunch in pending_install[:1]:  # last of all: the installer stops what's left
            started = False
            try:
                started = selfupdate.run_installer(data, path, asset, relaunch)
            except Exception:
                log.exception("self-update: installer not started")
            if not started and relaunch:  # quit only to install: don't leave the user without Ecoscribe
                try:
                    winutil.release_instance()
                    ipc.spawn(again_args(sys.argv[1:] if argv_in is None else argv_in) + ["--restarted"])
                except Exception:
                    log.exception("self-update: Ecoscribe not started again")
        log.info("ecoscribe stopped")
    winutil.hard_exit(0)


if __name__ == "__main__":
    sys.exit(main())
