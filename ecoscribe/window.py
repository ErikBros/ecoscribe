"""The Ecoscribe window (its own process: Ecoscribe.exe --ui).

pywebview + WebView2 renders ecoscribe/web/. The Api below is what the page calls
(window.pywebview.api.*). It talks to the background app only through files
(config.toml, status.json, history.jsonl) and the reload event, so a crash here
can never affect dictation. Non-method attributes are _private on purpose:
pywebview exposes every public attribute of the API object to JavaScript.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from . import __version__, autotags, commands, config, databox, diarize, hotkeys, export, ipc, keep, meetings, paths, private, search, sessions, status, tomlw
from .languages import (ALL as ALL_LANGS, BASE as BASE_LANGS, available, fit_meeting_lang, meeting_langs, meeting_options,
                        saved_meeting_langs, valid_extra, valid_meeting_lang, valid_meeting_list)
from .routing import LANG_NAMES

log = logging.getLogger(__name__)
HOTKEYS = [("rctrl", "Right Ctrl (recommended)"), ("scrolllock", "Scroll Lock"), ("pause", "Pause")] + \
          [(f"f{n}", f"F{n}") for n in range(13, 25)]
if sys.platform == "darwin":  # a MacBook has no Right Ctrl (decision D2: Right Command)
    HOTKEYS = [("rcmd", "Right Command (recommended)"), ("fn", "Fn / Globe"),
               ("rctrl", "Right Control (external keyboard)")] + [(f"f{n}", f"F{n}") for n in range(13, 20)]
MEET_MODES = [("prompt", "Ask"), ("auto", "Start by itself"), ("off", "Don't detect")]
# Settings > Meetings > Never record (dictado-p49p.3): the call apps to pick, by the name detect.py knows (a test keeps
# them in detect.CALL_APPS; detect itself isn't imported here, it loads the OS readers)
CALL_APP_LABELS = {"discord": "Discord", "facetime": "FaceTime", "signal": "Signal", "slack": "Slack", "teams": "Teams",
                   "telegram": "Telegram", "webex": "Webex", "whatsapp": "WhatsApp", "zoom": "Zoom"}
# seconds the call app is off the mic before its meeting stops; no 20: config.load reads a saved 20 as 10 (dictado-mtc)
MEET_ENDS = [(5, "5 seconds"), (10, "10 seconds"), (15, "15 seconds"), (30, "30 seconds"), (60, "1 minute"), (120, "2 minutes")]


def _voice_command_list(custom=None) -> list[dict]:
    """Settings > Voice commands > See all commands (t0u.38): from the table the matcher uses, with the
    user's own phrases over the built-in ones (dictado-67v: `phrases` to edit, `builtin` to reset to)."""
    from .text import VOICE_COMMANDS, phrase_table
    table, builtin = phrase_table(custom), phrase_table()
    return [{"key": key, "what": what, **{lang: ", ".join(f'"{p}"' for p in ps) for lang, ps in table[key].items() if ps},
             "phrases": table[key], "builtin": builtin[key]}
            for key, what, _ in VOICE_COMMANDS]


def _app_style_rows(saved) -> list[dict]:
    """Settings > Style per app (dictado-h0m): one row per kind of app, the saved table over the defaults."""
    from .app_styles import EXAMPLES, KINDS, table
    t = table(saved)
    return [{"kind": k, "label": label, "apps": EXAMPLES[k], **t[k]} for k, label in KINDS]


def _correction_list() -> list[dict]:
    """Settings > Fix it when you correct yourself > See all phrases (dictado-bd6): the tables the rules use."""
    from .corrections import SCRATCH, TRIGGERS
    return [{"what": what, **{lang: ", ".join(f'"{p}"' for p in ps) for lang, ps in table.items()}}
            for what, table in (("Drops the sentence before it", SCRATCH), ("Claude applies the correction", TRIGGERS))]


# Kept for older callers: the built-in dictation languages (dictado-ehs; added ones come from the config).
LANGUAGES = [("en", "English"), ("sv", "Swedish")]


def parse_languages(value, extra=()) -> list[str]:
    """'sv,en' -> ['en', 'sv']: any mix of the available languages (English, Swedish and the
    added ones, dictado-ehs), in that order."""
    from .languages import available
    avail = available(extra)
    got = {x.strip() for x in str(value).split(",") if x.strip()}
    if not got or got - set(avail):
        raise ValueError("languages")
    return [c for c in avail if c in got]


def save_dictation_languages(config_path: Path, value) -> list[str]:
    """The tray's "Dictation language >": save it; the caller then signals the reload."""
    c = config.load(Path(config_path))
    c.whisper.languages = parse_languages(value, c.whisper.extra_languages)
    tomlw.save(c, Path(config_path))
    return c.whisper.languages


def pretty_mic(name: str) -> str:
    """'Microphone (Anker PowerConf C20' -> 'Anker PowerConf C20' (MME cuts names at 31 chars)."""
    m = re.match(r"^[^(]*\((.+?)\)?$", name or "")
    return m.group(1).strip() if m else (name or "")


from .winutil import pid_alive as _pid_alive  # noqa: E402  (platform/*/procs.py; tests patch _pid_alive)

if sys.platform == "darwin":  # ecoscribe/platform/macos/desktop.py
    from .platform.macos.desktop import DEFAULT_MIC_LABEL, WEBVIEW_GUI
    from .platform.macos.desktop import input_names as _mme_input_names
    from .platform.macos.desktop import reveal as _reveal
    from .platform.macos.desktop import dark_title_bar as _dark_title_bar
    from .platform.macos.desktop import startfile as _startfile
    from .platform.macos.desktop import system_dark as _system_dark
elif sys.platform.startswith("linux"):  # ecoscribe/platform/linux/desktop.py
    from .platform.linux.desktop import DEFAULT_MIC_LABEL, WEBVIEW_GUI
    from .platform.linux.desktop import input_names as _mme_input_names
    from .platform.linux.desktop import reveal as _reveal
    from .platform.linux.desktop import dark_title_bar as _dark_title_bar
    from .platform.linux.desktop import startfile as _startfile
    from .platform.linux.desktop import system_dark as _system_dark
    from .platform.linux.desktop import app_identity as _app_identity
else:  # ecoscribe/platform/windows/desktop.py
    from .platform.windows.desktop import DEFAULT_MIC_LABEL, WEBVIEW_GUI
    from .platform.windows.desktop import input_names as _mme_input_names
    from .platform.windows.desktop import reveal as _reveal
    from .platform.windows.desktop import dark_title_bar as _dark_title_bar
    from .platform.windows.desktop import startfile as _startfile
    from .platform.windows.desktop import system_dark as _system_dark

SYSTEM_NAME = "macOS" if sys.platform == "darwin" else "Linux" if sys.platform.startswith("linux") else "Windows"
THEMES = [("system", f"Match {SYSTEM_NAME}"), ("light", "Light"), ("dark", "Dark")]


def theme_is_dark(theme: str) -> bool:
    """dictado-u9h: Settings > Appearance; "system" follows the OS (read once, at the window's start)."""
    if theme in ("light", "dark"):
        return theme == "dark"
    try:
        return bool(_system_dark())
    except Exception:
        return False


def _gpu() -> str:
    """The NVIDIA card and driver, and the newest CUDA the driver runs (Ecoscribe needs 12): debug info."""
    from . import gpu
    if sys.platform not in ("win32", "linux"):
        return "n/a"
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    cuda = gpu.driver_cuda()
    return f"{out or 'no NVIDIA card found'}; driver runs CUDA {gpu._version(cuda) if cuda else 'none'}"


def _platform() -> str:
    import platform
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]} ({platform.machine()})"
    if sys.platform.startswith("linux"):
        try:
            name = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
        except OSError:
            name = "Linux"
        desk = os.environ.get("XDG_CURRENT_DESKTOP", "")
        return f"{name}, {desk or 'desktop unknown'} on {os.environ.get('XDG_SESSION_TYPE', '?')} ({platform.release()})"
    return f"Windows {platform.release()} ({platform.version()})"


def _copy(text: str) -> None:
    from .deliver import set_clipboard_text
    set_clipboard_text(text, private=False)


def _copy_files(paths: list) -> None:
    from .deliver import set_clipboard_files
    set_clipboard_files([str(p) for p in paths])


SHARE_DIR = "share"  # dictado-pnuy: the file Share in Slack puts on the clipboard (the last one only)
SLACK_APP, SLACK_WEB = "slack://open", "https://app.slack.com/client"


REPLACE_BACKUP = "transcript.before-replace.json"  # dictado-9lo: the transcript before the Replace list, for Undo
STALE_INSTALL_S = 5 * 60  # dictado-9zeo.1: Setup started this long ago, the app is gone and nothing came back: it failed
BUSY = "It's still being written: try again when it has finished."
# dictado-gb25: a meeting or file left at one of these while the app isn't running is paused, not live
MID_WAY = frozenset({"recording", "stopping", "finalizing", "running", "downloading"})
AUTOTAGS_OFF = "Auto tags are off. Turn them on in Settings > Meetings."  # dictado-ng5i.1: a page opened before

GCAL_DAY = "https://calendar.google.com/calendar/r/day"  # dictado-qxr: /yyyy/m/d, the day view
MAILTO_MAX = 1800  # longer mailto: links get cut by Windows and some mail programs: copy the transcript instead


def _open_url(url: str) -> None:
    """Hand a link to the system: mailto: opens a draft in the user's mail program, https: the browser."""
    if sys.platform == "darwin":
        import subprocess
        subprocess.Popen(["open", url])
    elif sys.platform.startswith("linux"):
        _startfile(url)  # xdg-open
    else:
        os.startfile(url)  # noqa: S606  (the shell's handler for mailto:)


GUIDES = ("README", "windows", "mac", "dictation", "meetings", "claude", "insights", "settings", "troubleshooting")



_word_list = config.word_list  # Never record's lists (dictado-p49p.3); the pill's Never button writes the same form
_app_list = config.app_list  # its apps, one name each (msteams is teams, dictado-p49p.7)



class Api:
    def __init__(self, data_dir: Path | None = None, config_path: Path | None = None, startup_mod=None,
                 signal_reload=None, list_mic_names=None, copy=None, send_command=None, downloads=None,
                 page: str | None = None, open_url=None, copy_files=None):
        from . import startup as _startup
        self._page = page
        self._data_dir = Path(data_dir) if data_dir else paths.data_dir()
        self._config_path = Path(config_path) if config_path else paths.config_path()
        self._startup = startup_mod or _startup
        self._signal = signal_reload or ipc.signal_reload
        self._list_mic_names = list_mic_names or _mme_input_names
        self._copy = copy or _copy
        self._copy_files = copy_files or _copy_files
        self._commands = send_command or commands.send
        self._downloads = Path(downloads) if downloads else paths.downloads_dir()
        self._mic = None  # (recorder, gate) during the mic check
        self._open_url = open_url or _open_url
        import threading
        self._mic_lock = threading.Lock()

    def initial_page(self) -> str | None:
        """The page to open on. Not a ?page= query: WebView2 on Windows takes index.html?page=x for a
        missing file ("File not found"), which is how the first-run window used to open."""
        return self._page

    def take_page(self) -> str | None:
        """A page another process asked this open window to show (ipc.open_ui), once."""
        p = self._data_dir / ipc.PAGE_FILE
        try:
            page = p.read_text(encoding="utf-8").strip()
            p.unlink()
        except OSError:
            return None
        return page or None

    def remember_page(self, page) -> bool:
        """dictado-uwga: the page this window shows (`reuniones/<meeting>` with a meeting open), kept in WINDOW_PAGE so
        the Linux install.sh reopens the window on it. One plain line it can pass as `--page`, else refused."""
        if not isinstance(page, str) or not re.fullmatch(r"[a-z][\w./-]{0,199}", page):
            return False
        f = self._data_dir / WINDOW_PAGE
        tmp = f.with_name(f.name + ".tmp")
        try:
            tmp.write_text(page + "\n", encoding="utf-8")
            tmp.replace(f)
        except OSError:
            return False
        return True

    # ---------------- status ----------------
    def get_status(self) -> dict:
        s = status.read(self._data_dir / "status.json") or {}
        alive = _pid_alive(s.get("pid"))
        if not alive:
            s = {"state": "stopped"}
        s["alive"] = alive
        s["version"] = __version__
        return s

    def _app_running(self) -> bool:
        """dictado-gb25: is the background app there to carry on a meeting? Home's check: status.json's pid alive
        and its state not `stopped` (stopped with a live pid: the app is quitting). No status.json at all means the
        app never ran with this folder (it writes one on every start and never removes it): nothing to call stale."""
        s = status.read(self._data_dir / "status.json")
        if s is None:
            return True
        return _pid_alive(s.get("pid")) and s.get("state") != "stopped"

    def start_app(self) -> dict:
        if self.get_status()["alive"]:
            return {"ok": True}
        ipc.spawn([])
        return {"ok": True}

    def restart_app(self) -> dict:
        return {"ok": bool(self._signal())}

    # ---------------- settings ----------------
    def _load(self) -> config.Config:
        try:
            return config.load(self._config_path)
        except Exception:
            log.exception("bad config, showing defaults")
            return config.Config()

    def get_settings(self) -> dict:
        c = self._load()
        try:
            labels = self._list_mic_names()
        except Exception:
            log.exception("could not list mics")
            labels = []
        mics = [{"value": "", "label": DEFAULT_MIC_LABEL}] + [{"value": n, "label": pretty_mic(n)} for n in labels]
        cur = c.audio.device
        if cur and cur not in [m["value"] for m in mics]:
            match = next((m for m in mics[1:] if cur.lower() in m["value"].lower()), None)
            if match:
                match["value"] = cur  # keep the saved substring so nothing changes on save
            else:
                mics.append({"value": cur, "label": f"{cur} (not connected)"})
        return {
            "values": {
                "hotkey": c.hotkey.key, "hotkey_label": hotkeys.label(c.hotkey.key), "mic": cur, "languages": ",".join(c.whisper.languages),
                "sounds": c.ui.sounds, "overlay": c.ui.overlay, "live_text": c.ui.live_text, "insights": c.ui.insights, "speech_feedback": c.ui.speech_feedback, "unmute": c.audio.unmute_while_recording,
                "startup": self._startup.is_enabled(),
                "meet_mode": c.meetings.mode, "meet_end": str(int(c.meetings.grace_s)), "meet_lang": c.meetings.default_lang,
                "meet_langs": meeting_langs(c),  # dictado-f9wr
                "on_demand": c.whisper.on_demand,
                "speakers": c.meetings.speakers, "vocabulary": "\n".join(c.text.vocabulary),
                "voice_commands": c.text.voice_commands, "voice_phrases": c.text.voice_phrases,  # dictado-67v
                "voice_langs": list(c.text.voice_langs),  # dictado-gee5
                "self_corrections": c.text.self_corrections, "command_mode": c.text.command_mode,  # dictado-bd6
                "command_key": c.text.command_key, "command_key_label": self._command_label(c),  # dictado-a1d
                "command_style_file": c.text.command_style_file,  # dictado-jq7p
                "screen_names": c.text.screen_names, "read_inside_windows": c.text.read_inside_windows,  # dbae.16
                "hold_to_talk": c.hotkey.hold_to_talk, "numpad_enter": c.hotkey.numpad_enter, "voice_memory": c.meetings.voice_memory,
                "auto_tags": c.meetings.auto_tags,  # dictado-ng5i.1
                "no_voice_apps": list(c.meetings.no_voice_apps),  # dictado-8db4, and the keep times in days
                **{key: str(getattr(c.meetings, key)) for key in keep.KINDS.values()},
                "not_call_apps": list(c.meetings.not_call_apps), "not_calls": list(c.meetings.not_calls),  # p49p.3
                "calendar_url": c.meetings.calendar_url, "my_name": c.meetings.my_name, "debug_log": c.ui.debug_log,
                "update_check": c.ui.update_check, "auto_update": c.ui.auto_update, "theme": c.ui.theme,
                "export_dir": str(self._export_dir()), "export_default": not c.ui.export_dir,
                "extra_languages": list(c.whisper.extra_languages),
                "snippets": [{"trigger": k, "text": v} for k, v in c.text.snippets.items()],
                "replacements": [{"heard": k, "write": v} for k, v in c.text.replacements.items()],
                "per_app_styles": c.text.per_app_styles,
                "app_styles": _app_style_rows(c.text.app_styles),
            },
            "keep_pending": self._keep_pending(c),  # dictado-8db4: days in the file that nobody said yes to
            "speakers_addon": diarize.addon_exe().is_file(),
            "auto_update_supported": sys.platform in ("win32", "darwin"),  # dictado-nmo: Inno Setup / the .dmg
            "voice_command_list": _voice_command_list(c.text.voice_phrases),
            "correction_list": _correction_list(),
            "options": {
                "hotkeys": [{"value": v, "label": l} for v, l in HOTKEYS],
                "mics": mics,
                "languages": [{"value": v, "label": ALL_LANGS[v]} for v in available(c.whisper.extra_languages)],
                "all_languages": sorted(({"value": v, "label": l} for v, l in ALL_LANGS.items()
                                         if v not in available(c.whisper.extra_languages)), key=lambda o: o["label"]),
                "base_languages": list(BASE_LANGS),
                "meet_modes": [{"value": v, "label": l} for v, l in MEET_MODES],
                "call_apps": [{"value": v, "label": l} for v, l in sorted(CALL_APP_LABELS.items(), key=lambda x: x[1])
                              if v != "facetime" or sys.platform == "darwin"],  # FaceTime: the Mac only
                "themes": [{"value": v, "label": l} for v, l in THEMES],
                "meet_ends": [{"value": str(v), "label": l} for v, l in MEET_ENDS]
                + ([] if int(c.meetings.grace_s) in dict(MEET_ENDS)  # a value typed into config.toml stays selectable
                   else [{"value": str(int(c.meetings.grace_s)), "label": f"{int(c.meetings.grace_s)} seconds"}]),
                "meet_langs": [{"value": v, "label": l} for v, l in meeting_options(meeting_langs(c))],  # dictado-f9wr
                "keep_times": {key: self._keep_choices(getattr(c.meetings, key)) for key in keep.KINDS.values()},
            },
            "can_startup": self._startup.app_command() is not None,
        }

    # ---------------- keep times (dictado-8db4, keep.py): the window shows the list and stores the yes, never deletes ----
    @staticmethod
    def _keep_choices(days: int) -> list[dict]:
        """The picker's choices, and a number typed into config.toml so it stays selectable."""
        more = [] if days in dict(keep.CHOICES) else [(days, "1 day" if days == 1 else f"{days} days")]
        return [{"value": str(v), "label": label} for v, label in sorted(keep.CHOICES + more)]

    def _keep_pending(self, c) -> list[str]:
        """The keep times that are set but delete nothing, for want of a yes. A leftover yes for other days goes too."""
        keep.settle(self._data_dir, self._config_path, wait_s=0.2)
        ok = keep.agreed(self._data_dir, c, sessions.root_dir(c.transcribe.root))
        return [k for k, key in keep.KINDS.items() if getattr(c.meetings, key) and k not in ok]

    @staticmethod
    def _keep_value(value, now: int) -> int:
        """A picker's value; ValueError on anything the picker doesn't have."""
        days = int(str(value))
        if days != now and days not in dict(keep.CHOICES):
            raise ValueError("keep time")
        return days

    def _keep_new(self, c, values: dict) -> dict:
        return {k: self._keep_value(values[key], getattr(c.meetings, key)) for k, key in keep.KINDS.items() if key in values}

    def _keep_list(self, c, new: dict) -> dict:
        """What these keep times ({kind: days}) would delete now, only the kinds that need a yes. `yes` is what the page
        sends back with the red button: exactly these days, for this recordings folder."""
        root = sessions.root_dir(c.transcribe.root)
        asked = keep.asks(self._data_dir, c, root, new, same=True)
        # a meeting that goes whole isn't on the audio list, also when the transcripts' time was agreed to before
        whole = new.get("transcripts", keep.agreed(self._data_dir, c, root).get("transcripts", 0))
        rows = keep.due(root, new["audio"] if "audio" in asked else 0, whole, self._in_use())
        return {"asks": asked, "days": {k: new[k] for k in asked},
                **{k: [r for r in rows if r["kind"] == k] if k in asked else [] for k in keep.KINDS},
                "yes": {**{k: new[k] for k in asked}, "folder": keep.folder_id(root)}}

    def keep_preview(self, audio_days, transcripts_days) -> dict:
        c = self._load()
        try:
            new = self._keep_new(c, {keep.KINDS["audio"]: audio_days, keep.KINDS["transcripts"]: transcripts_days})
        except ValueError as e:
            return {"ok": False, "error": f"invalid value: {e}"}
        return {"ok": True, **self._keep_list(c, new)}

    def get_theme(self) -> dict:
        """dictado-u9h: the Appearance choice, read when the window opens."""
        return {"theme": self._load().ui.theme}

    def window_theme(self, dark: bool) -> dict:
        """dictado-u9h: the page went dark or light; the title bar follows (Windows 11; macOS: dictado-zkh)."""
        try:
            return {"ok": bool(_dark_title_bar(ipc.UI_TITLE, bool(dark)))}
        except Exception:
            log.debug("title bar colour not set", exc_info=True)
            return {"ok": False}

    def check_hotkey(self, value: str) -> dict:
        """The Settings recorder asks before saving: is this shortcut allowed, and how to show it."""
        try:
            k = hotkeys.normalize(value)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "value": k, "label": hotkeys.label(k)}

    @staticmethod
    def _command_label(c) -> str:
        """Command mode's keys as words; the default ones when the saved value no longer fits the dictation key."""
        try:
            return hotkeys.command_label(hotkeys.normalize_command(c.text.command_key, c.hotkey.key), c.hotkey.key)
        except ValueError:
            return hotkeys.command_label("e", c.hotkey.key) if "+" not in c.hotkey.key else ""

    def check_command_key(self, value: str, hotkey: str | None = None) -> dict:
        """dictado-a1d: the Settings picker for Command mode asks before saving (hotkey: the dictation key in the form)."""
        try:
            dict_key = hotkeys.normalize(hotkey) if hotkey else self._load().hotkey.key
            k = hotkeys.normalize_command(value, dict_key)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "value": k, "label": hotkeys.command_label(k, dict_key)}

    def save_settings(self, values: dict, from_settings: bool = False) -> dict:
        """`from_settings`: the Settings page's own Save, which shows the meeting languages; setup's saves don't.
        A new or shorter keep time (dictado-8db4) is refused, with its list and nothing saved, until `values` carries
        `keep_ok`: the `yes` of that list, for exactly these days."""
        c = self._load()
        root, keep_new, keep_yes = sessions.root_dir(c.transcribe.root), {}, []
        # dictado-f9wr: the meeting list stops following the dictation languages at the first Settings save, and
        # before any save that would drop a built-in language put in extra_languages by hand (valid_extra)
        if not saved_meeting_langs(c) and (from_settings or (
                "extra_languages" in values and set(c.whisper.extra_languages) & set(BASE_LANGS))):
            c.meetings.languages = meeting_langs(c)
        was_auto_tags = c.meetings.auto_tags is True
        try:
            if "hotkey" in values:
                try:
                    c.hotkey.key = hotkeys.normalize(values["hotkey"])
                except ValueError as e:
                    return {"ok": False, "error": str(e)}
            if "command_style_file" in values:  # dictado-jq7p
                c.text.command_style_file = str(values["command_style_file"] or "").strip()
            if "command_key" in values:  # dictado-a1d, checked against the (new) dictation key
                try:
                    c.text.command_key = hotkeys.normalize_command(values["command_key"], c.hotkey.key)
                except ValueError as e:
                    return {"ok": False, "error": str(e)}
            if "mic" in values:
                c.audio.device = str(values["mic"])
            if "vocabulary" in values:  # one word or name per line; blanks and repeats dropped
                seen, words = set(), []
                for line in str(values["vocabulary"]).splitlines():
                    w = " ".join(line.split())[:60]
                    if w and w.lower() not in seen:
                        seen.add(w.lower())
                        words.append(w)
                c.text.vocabulary = words[:100]
            if "snippets" in values:  # [{trigger, text}]; trigger lower-cased, blanks and repeats dropped
                table = {}
                for row in values["snippets"] or []:
                    k = " ".join(str(row.get("trigger", "")).lower().split())[:60]
                    if k and k not in table and str(row.get("text", "")).strip():
                        table[k] = str(row["text"])[:2000]
                c.text.snippets = dict(list(table.items())[:50])
            if "replacements" in values:  # [{heard, write}] (dictado-b7u); heard lower-cased, blanks and repeats dropped
                table = {}
                for row in values["replacements"] or []:
                    k = " ".join(str(row.get("heard", "")).lower().split())[:60]
                    v = " ".join(str(row.get("write", "")).split())[:200]
                    if k and v and k not in table:
                        table[k] = v
                c.text.replacements = dict(list(table.items())[:200])
            if "voice_phrases" in values:  # dictado-67v: {command: {lang: [phrases]}}, only what differs is kept
                from .text import clean_custom
                try:
                    c.text.voice_phrases = clean_custom(values["voice_phrases"])
                except ValueError as e:
                    return {"ok": False, "error": str(e)}
            if "voice_langs" in values:  # dictado-gee5: known codes only, in order, no repeats; [] = every language
                from .languages import ALL
                got = values["voice_langs"] if isinstance(values["voice_langs"], list) else []
                c.text.voice_langs = list(dict.fromkeys(str(x) for x in got if str(x) in ALL))
            if "app_styles" in values:  # dictado-h0m: [{kind, capital, full_stop, commands}]
                from .app_styles import clean_table
                c.text.app_styles = clean_table(values["app_styles"])
            if "extra_languages" in values:  # dictado-ehs: Add a language / remove one
                c.whisper.extra_languages = valid_extra(values["extra_languages"])
                avail = available(c.whisper.extra_languages)
                c.whisper.languages = [x for x in c.whisper.languages if x in avail] or ["en"]
                if not saved_meeting_langs(c) and (not valid_meeting_lang(c.meetings.default_lang) or any(
                        x not in avail for x in c.meetings.default_lang.split(",") if x != "auto")):
                    c.meetings.default_lang = c.whisper.languages[0]  # one of theirs, not a fixed Swedish
            if "languages" in values:
                c.whisper.languages = parse_languages(values["languages"], c.whisper.extra_languages)
            if "theme" in values:  # dictado-u9h
                if values["theme"] not in dict(THEMES):
                    raise ValueError("theme")
                c.ui.theme = values["theme"]
            if "meet_mode" in values:
                if values["meet_mode"] not in dict(MEET_MODES):
                    raise ValueError("meet_mode")
                c.meetings.mode = values["meet_mode"]
            if "meet_end" in values:
                end = int(str(values["meet_end"]))  # ValueError on junk
                if end != int(c.meetings.grace_s) and end not in dict(MEET_ENDS):
                    raise ValueError("meet_end")
                c.meetings.grace_s = end
            if "calendar_url" in values:
                from .calendar_ics import valid_url
                url = str(values["calendar_url"] or "").strip()
                if url and not valid_url(url):
                    return {"ok": False, "error": "That isn't a calendar link: paste the secret address in iCal format "
                                                  "(it starts with https://)."}
                c.meetings.calendar_url = url
            if "not_call_apps" in values:  # dictado-p49p.3: Never record, apps
                c.meetings.not_call_apps = _app_list(values["not_call_apps"])
            if "no_voice_apps" in values:  # dictado-8db4: Remember voices, not in these apps
                c.meetings.no_voice_apps = _app_list(values["no_voice_apps"])
            keep_new = self._keep_new(c, values)
            if "not_calls" in values:  # dictado-p49p.3: Never record, words in a browser window's title
                c.meetings.not_calls = _word_list(values["not_calls"])
            if "my_name" in values:
                c.meetings.my_name = " ".join(str(values["my_name"] or "").split())[:40]
            if "meet_lang" in values:
                if not valid_meeting_lang(values["meet_lang"]):
                    raise ValueError("meet_lang")
                c.meetings.default_lang = values["meet_lang"]
            if "meet_langs" in values:  # dictado-f9wr: Meeting languages; the default stays one of them
                c.meetings.languages = valid_meeting_list(values["meet_langs"])
                c.meetings.default_lang = fit_meeting_lang(c.meetings.default_lang, c.meetings.languages)
            for key, (section, name) in {"sounds": ("ui", "sounds"), "overlay": ("ui", "overlay"), "live_text": ("ui", "live_text"), "insights": ("ui", "insights"), "speech_feedback": ("ui", "speech_feedback"),
                                         "unmute": ("audio", "unmute_while_recording"),
                                         "on_demand": ("whisper", "on_demand"),
                                         "speakers": ("meetings", "speakers"),
                                         "voice_commands": ("text", "voice_commands"), "per_app_styles": ("text", "per_app_styles"),
                                         "self_corrections": ("text", "self_corrections"), "command_mode": ("text", "command_mode"),
                                         "screen_names": ("text", "screen_names"),
                                         "read_inside_windows": ("text", "read_inside_windows"),  # Linux (dbae.16)
                                         "hold_to_talk": ("hotkey", "hold_to_talk"), "numpad_enter": ("hotkey", "numpad_enter"),
                                         "voice_memory": ("meetings", "voice_memory"),
                                         "auto_tags": ("meetings", "auto_tags"),
                                         "debug_log": ("ui", "debug_log"), "update_check": ("ui", "update_check"),
                                         "auto_update": ("ui", "auto_update")}.items():
                if key in values:
                    setattr(getattr(c, section), name, bool(values[key]))
        except ValueError as e:
            return {"ok": False, "error": f"invalid value: {e}"}
        if keep_new:  # last: a save refused for another reason stores no yes
            said = values.get("keep_ok") if isinstance(values.get("keep_ok"), dict) else {}
            need = keep.asks(self._data_dir, c, root, keep_new, same=bool(said))
            keep_yes = [k for k in need if said.get(k) == keep_new[k] and said.get("folder") == keep.folder_id(root)]
            if keep_yes != need:
                return {"ok": False, "needs_keep_ok": True, "keep": self._keep_list(c, keep_new)}
            keep_yes += keep.agreed(self._data_dir, c, root)  # a longer time than one already agreed to
            for k, days in keep_new.items():
                setattr(c.meetings, keep.KINDS[k], days)
            try:
                with keep.locked(self._data_dir):
                    tomlw.save(c, self._config_path)
                    keep.write_yes(self._data_dir, c, root, [k for k in keep_yes if k in keep_new])
            except (OSError, TimeoutError):
                log.exception("keep times not saved")
                return {"ok": False, "error": "Couldn't save it. Try again in a moment."}
        else:
            tomlw.save(c, self._config_path)
        if c.meetings.auto_tags and not was_auto_tags:  # dictado-ng5i.1: switched on, the rules tag past meetings now
            try:
                self._autotag_catch_up(sessions.list_sessions(self._root()))
            except Exception:  # noqa: BLE001  the setting is saved; the next list load catches up
                log.exception("auto tags: catch-up after switching on failed")
        if "startup" in values:
            cmd = self._startup.app_command()
            if values["startup"] and cmd:
                self._startup.enable(cmd)
            elif not values["startup"]:
                self._startup.disable()
        # the window applies these by itself, or the ones that use them read the file: no restart (dictado-u9h, ng5i.1, 8db4)
        if set(values) <= {"theme", "auto_tags", "no_voice_apps", "keep_ok", *keep.KINDS.values()}:
            return {"ok": True, "restarting": False}
        restarting = bool(self._signal())
        return {"ok": True, "restarting": restarting}

    # ---------------- mic check ----------------
    def mic_test_start(self, device: str | None = None) -> dict:
        # pywebview calls each API method on its own thread: serialize, never leak a gate
        with self._mic_lock:
            self._mic_stop_locked()
            from .audio import Recorder
            from .micgate import MicGate
            c = self._load()
            if device is not None:
                c.audio.device = device
            gate = MicGate(c.audio.device, c.audio.unmute_volume, enabled=c.audio.unmute_while_recording)
            rec = Recorder(c.audio)
            try:
                gate.open()
                rec.open()
                rec.begin()
            except Exception as e:
                log.exception("mic test could not start")
                for undo in (rec.abort, rec.close, gate.restore):
                    try:
                        undo()
                    except Exception:
                        pass
                return {"device": "", "fell_back": False, "error": str(e)}
            self._mic = (rec, gate)
            return {"device": rec.device_name, "fell_back": rec.fell_back}

    def mic_test_level(self) -> float:
        m = self._mic
        return m[0].level() if m else 0.0

    def mic_test_stop(self) -> dict:
        with self._mic_lock:
            self._mic_stop_locked()
        return {"ok": True}

    def _mic_stop_locked(self) -> None:
        if self._mic:
            rec, gate = self._mic
            self._mic = None
            try:
                rec.abort()
                rec.close()
            finally:
                gate.restore()

    # ---------------- history ----------------
    def _history_rows(self, failed: bool = False) -> list[dict]:
        """The dictations with text; failed=True: also the ones the engine gave no text for (dictado-las5)."""
        rows = []
        try:
            with open(self._data_dir / "history.jsonl", encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and (r.get("text") or (failed and r.get("failed"))):
                        rows.append(r)
        except FileNotFoundError:
            pass
        return rows

    def history_stamp(self) -> str:
        """Changes when a dictation is added, edited or removed: History redraws by itself (dictado-sgkj)."""
        try:
            st = (self._data_dir / "history.jsonl").stat()
        except OSError:
            return ""
        return f"{st.st_mtime_ns}:{st.st_size}"

    def get_history(self, limit: int = 200, query: str = "") -> dict:
        listed = self._history_rows(failed=True)
        rows = [r for r in listed if r.get("text")]
        today = time.strftime("%Y-%m-%d")
        words = lambda r: len(re.findall(r"\w+", r["text"]))  # noqa: E731
        stats = {"total": len(rows), "total_words": sum(map(words, rows)),
                 "today_words": sum(words(r) for r in rows if str(r.get("ts", "")).startswith(today))}
        q = query.strip().lower()
        kept = {f.stem for f in (self._data_dir / "recent").glob("*.wav")}  # Retry only where the audio still is
        items = [r for r in reversed(listed) if (not q or q in (r.get("text") or "").lower())
                 and (r.get("text") or r.get("id") in kept)][:limit]  # no text and no audio: nothing left to show
        items = [{**r, "audio": r.get("id") in kept} for r in items]
        return {"items": items, "stats": stats}

    # ---------------- insights (dictado-3je) ----------------
    def get_insights(self, days: int | None = None) -> dict:
        from . import coach, insights
        days = int(days) if days else None
        c = self._load()
        out = insights.compute(self._history_rows(), list(c.text.vocabulary), days, typing_wpm=c.ui.typing_wpm)
        out["meetings"] = coach.meetings_summary(self._recorded_meetings(), days=days)
        return out

    def _recorded_meetings(self) -> list[dict]:
        """dictado-9jc.5: recorded meetings with their Me / Others segments (imports have no Me)."""
        out = []
        for m in sessions.list_sessions(self._root()):
            if m.get("source") != "meeting":
                continue
            try:
                segs = json.loads((Path(m["dir"]) / "transcript.json").read_text(encoding="utf-8"))["segments"]
            except (OSError, ValueError, KeyError):
                continue
            out.append({"created": m.get("created"), "title": m.get("title"), "lang": m.get("lang"), "segments": segs})
        return out

    def add_word(self, word: str) -> dict:
        """Insights > Words to add: one name into Your words (restarts the background app like Save)."""
        w = " ".join(str(word or "").split())[:60]
        if not w:
            return {"ok": False, "error": "empty"}
        c = self._load()
        if w.lower() not in {v.lower() for v in c.text.vocabulary}:
            c.text.vocabulary.append(w)
            tomlw.save(c, self._config_path)
            self._signal()
        return {"ok": True, "vocabulary": list(c.text.vocabulary)}

    def set_typing_wpm(self, wpm) -> dict:
        """Insights > your typing speed (dictado-d8e): only the window reads it, so no restart."""
        try:
            n = max(10, min(200, int(wpm)))
        except (TypeError, ValueError):
            return {"ok": False, "error": "A number of words a minute, like 60."}
        c = self._load()
        c.ui.typing_wpm = n
        tomlw.save(c, self._config_path)
        return {"ok": True, "typing_wpm": n}

    def insights_for_claude(self) -> dict:
        from . import insights
        text = insights.week_for_claude(self._history_rows())
        self._copy(text)
        return {"ok": True, "chars": len(text)}

    def copy_text(self, text: str) -> dict:
        self._copy(text)
        return {"ok": True}

    def delete_dictation(self, rid: str = "", ts: str = "") -> dict:
        """History > Delete (dictado-vfo): the background app owns history.jsonl, so it deletes; when
        it isn't running nothing else writes the file and the window does it."""
        from . import commands, histfile
        out = self._send("delete_dictation", {"id": rid, "ts": ts})
        if not out.get("ok") and out.get("error") in (commands.NOT_RUNNING, "Dictation isn't running"):
            return {"ok": True, "gone": histfile.delete(self._data_dir / "history.jsonl", rid or None, ts or None)}
        return out

    def edit_dictation(self, rid: str = "", ts: str = "", text: str = "") -> dict:
        """History > Edit (dictado-1ph): saves the new text (the background app owns history.jsonl, like
        Delete) and says what the change could teach: a name for Your words, or a Replace rule."""
        from . import commands, histfile, learn
        text = str(text or "").strip()
        if not text:
            return {"ok": False, "error": "The text is empty: use Delete to remove the dictation."}
        old = next((r for r in self._history_rows()
                    if (rid and r.get("id") == rid) or (not rid and not r.get("id") and r.get("ts") == ts)), None)
        if old is None:
            return {"ok": False, "error": "That dictation isn't in the history any more."}
        out = self._send("edit_dictation", {"id": rid, "ts": ts, "text": text})
        if not out.get("ok") and out.get("error") in (commands.NOT_RUNNING, "Dictation isn't running"):
            out = {"ok": histfile.edit(self._data_dir / "history.jsonl", rid or None, ts or None, text)}
        if not out.get("ok"):
            return {"ok": False, "error": out.get("error") or "Couldn't save it."}
        c = self._load()
        return {"ok": True, "text": text, "learn": learn.suggest(old.get("text", ""), text, c.text.vocabulary, c.text.replacements)}

    def learn_word(self, kind: str, write: str, heard: str = "") -> dict:
        """History > Edit > Keep (dictado-1ph): a name into Your words, or a Replace rule from what was heard."""
        if kind == "word":
            return self.add_word(write)
        heard, write = " ".join(str(heard or "").lower().split())[:60], " ".join(str(write or "").split())[:200]  # like Settings
        if kind != "replace" or not heard or not write:
            return {"ok": False, "error": "nothing to learn"}
        c = self._load()
        c.text.replacements[heard] = write
        tomlw.save(c, self._config_path)
        self._signal()
        return {"ok": True}

    def clear_history(self) -> dict:
        p = self._data_dir / "history.jsonl"
        if p.exists():
            p.replace(self._data_dir / f"history-{time.strftime('%Y%m%d-%H%M%S')}.bak")
        from .command_mode import RECENT
        (self._data_dir / RECENT).unlink(missing_ok=True)  # the last command-mode edits go with it (dictado-kgjf)
        return {"ok": True}

    # ---------------- reuniones ----------------
    def _root(self) -> Path:
        return sessions.root_dir(self._load().transcribe.root)

    def _session(self, name: str) -> Path:
        d = self._root() / Path(str(name)).name  # a bare folder name: never a path out of the root
        if not (d / sessions.META).is_file():
            raise FileNotFoundError(name)
        return d

    def _me(self) -> str:
        return self._load().meetings.my_name

    @staticmethod
    def _row(m: dict, me: str = "", running: bool = True) -> dict:
        """`running` False (the app isn't running): a meeting or file left mid-way gets `paused` (dictado-gb25)."""
        d = Path(m["dir"])
        prog = {}
        try:
            prog = json.loads((d / "progress.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        row = {"name": d.name, "title": m.get("title", ""), "lang": m.get("lang"),
                "lang_name": LANG_NAMES.get(m.get("lang_used") or m.get("lang"), m.get("lang") or ""),
                "duration_s": m.get("duration_s") or m.get("recorded_s"), "status": m.get("status"),
                "source": m.get("source"), "created": m.get("created"), "error": m.get("error"),
                "pct": prog.get("pct"), "slow": m.get("slow", False),
                "waits": m.get("waits"),  # dictado-e3mn: "gpu" while a heavy program holds the graphics card
                "speakers": m.get("speakers"), "speaker_names": {**({"Me": me} if me else {}), **(m.get("speaker_names") or {})},
                "recognised": [(m.get("speaker_names") or {}).get(x, x) for x in m.get("speakers_recognised") or []],
                "people": list((m.get("calendar") or {}).get("attendees") or []), "app": m.get("app"),  # dictado-6oe.4
                "summary": m.get("summary"),  # dictado-nl5: running / done / failed, or None
                "tags": sessions.tags_of(m)}  # dictado-4vms
        if not running and m.get("status") in MID_WAY:
            row["paused"] = True
        return row

    def _page_row(self, m: dict) -> dict:
        """A meeting's own page also says (dictado-8db4) whether there is audio, from the files on disk; when a keep time
        removed it; and why its voices aren't remembered: "all", "app", "meeting" or None."""
        from . import voices
        d = Path(m["dir"])
        row = self._row(m, self._me(), self._app_running())
        row["audio"] = bool(keep.audio_files(d)) or os.path.islink(d / "audio")
        gone = m.get("audio_removed")
        row["audio_removed"] = gone if isinstance(gone, str) and not row["audio"] and m.get("status") == "done" else None
        row["voices_off"] = voices.off_because(self._load().meetings, m)
        return row

    def set_session_voices(self, name: str, on: bool) -> dict:
        """The meeting page's "Remember voices from this meeting" (dictado-8db4). The main switch and the app's list win
        over it, so it can't be pressed while one of them is off."""
        from . import voices
        d = self._session(name)
        if voices.off_because(self._load().meetings, sessions.read_meta(d)) in ("all", "app"):
            return {"ok": False, "error": "It's off in Settings › Meetings."}
        m = sessions.write_meta(d, voice_memory=bool(on))
        return {"ok": True, "voices_off": voices.off_because(self._load().meetings, m)}

    def list_sessions(self, query: str = "", tag: str = "") -> dict:
        """The search box finds a title, a tag or anything said in the call, accents and case ignored (dictado-8h8).
        `tag` keeps the meetings with that tag (case ignored); `tags` is every tag in use with its count (dictado-4vms)."""
        q = str(query or "").strip()
        me = self._me()
        metas = sessions.list_sessions(self._root())
        self._autotag_catch_up(metas)
        tags = sessions.tag_counts(metas)
        if str(tag or "").strip():
            metas = [m for m in metas if sessions.has_tag(m, tag)]
        state = self.meetings_state()
        running = state["app"] == "running"
        rows = [self._row(m, me, running) for m in metas]
        if q:
            said = set()
            try:
                idx = search.open_index(self._root())
                try:
                    said = idx.session_ids(q)
                finally:
                    idx.close()
            except Exception:
                log.exception("meeting search failed; titles only")
            fq = search.fold(q)
            rows = [r for r in rows if fq in search.fold(r["title"]) or r["name"] in said
                    or any(fq in search.fold(t) for t in r["tags"])]
        return {"items": rows, "state": state, "tags": tags}

    def set_tags(self, name: str, tags: list) -> dict:
        """The meeting's own tags, replaced (dictado-4vms). A tag another meeting has in another case keeps
        that spelling, so one label never splits in two. dictado-fnnr: a tag an auto-tag rule gave it that the
        user takes off stays off; a tag just added to a calendar meeting comes with `offer`, to tag the series,
        only while auto tags are on (dictado-ng5i.1)."""
        d = self._session(name)
        metas = sessions.list_sessions(self._root())
        known = [t for m in metas if Path(m["dir"]).name != d.name for t in sessions.tags_of(m)]
        old = sessions.read_meta(d)
        state = autotags.load(self._data_dir)
        clean = sessions.normalize_tags(tags, known)
        gone = autotags.removals(old, sessions.tags_of(old), clean, state["rules"])
        changes = {"tags": clean}
        if gone or "tags_removed" in old:
            changes["tags_removed"] = gone
        m = sessions.write_meta(d, **changes)
        m["dir"] = str(d)
        self._autotag_cache = None  # a tag's spelling may be new
        before = {t.casefold() for t in sessions.tags_of(old)}
        added = [t for t in clean if t.casefold() not in before]
        offer = autotags.offer(m, added[-1], state, metas) if added and autotags.enabled(self._config_path) else None
        return {"ok": True, "tags": clean, "offer": offer}

    # ---------------- auto tags (dictado-fnnr) ----------------
    _autotag_cache = None  # (when, own domains, tags in use): get_session runs every second

    def _autotag_context(self, metas=None) -> tuple[set, list]:
        now = time.monotonic()
        c = self._autotag_cache
        if metas is None and c and now - c[0] < 60:
            return c[1], c[2]
        if metas is None:
            metas = sessions.list_sessions(self._root())
        own = autotags.own_domains(metas, autotags.owner_email(self._data_dir))
        known = [t["name"] for t in sessions.tag_counts(metas)]
        self._autotag_cache = (now, own, known)
        return own, known

    def _autotag_catch_up(self, metas) -> None:
        """The list loads: a meeting a rule matches but that lacks its tag gets it (a rule made while it was
        recording, a calendar found later), only while auto tags are on (dictado-ng5i.1). Never fails the list."""
        try:
            rules = autotags.load(self._data_dir)["rules"]
            if rules and autotags.enabled(self._config_path) and autotags.apply_all(metas, rules):
                self._autotag_cache = None
            if self._autotag_cache is None or time.monotonic() - self._autotag_cache[0] >= 60:
                self._autotag_context(metas)
        except Exception:
            log.exception("auto tags: catch-up failed")

    def _autotag_suggestion(self, m: dict) -> dict | None:
        """The meeting page's dashed suggested tag, only while auto tags are on (dictado-ng5i.1)."""
        if not (m.get("calendar") or {}).get("emails") or not autotags.enabled(self._config_path):
            return None
        try:
            own, known = self._autotag_context()
            return autotags.suggestion(m, own, autotags.load(self._data_dir), known)
        except Exception:
            log.exception("auto tags: no suggestion")
            return None

    def _autotag_apply(self, d: Path) -> dict:
        metas = sessions.list_sessions(self._root())
        n = autotags.apply_all(metas, autotags.load(self._data_dir)["rules"])
        self._autotag_cache = None
        return {"ok": True, "tags": sessions.tags_of(sessions.read_meta(d)), "count": n}

    def autotag_title(self, name: str, tag: str) -> dict:
        """Yes to the offer: every meeting of this calendar event gets `tag`, now and from now on."""
        if not autotags.enabled(self._config_path):
            return {"ok": False, "error": AUTOTAGS_OFF}
        d = self._session(name)
        title = (sessions.read_meta(d).get("calendar") or {}).get("title")
        if not autotags.title_key(title) or not sessions.clean_tag(tag):
            return {"ok": False, "error": "This meeting has no calendar event to follow."}
        autotags.add_rule(self._data_dir, "title", title, tag)
        return self._autotag_apply(d)

    def autotag_domain(self, name: str, domain: str, tag: str) -> dict:
        """The suggestion clicked: this meeting and every meeting with a guest from `domain` get `tag`."""
        if not autotags.enabled(self._config_path):
            return {"ok": False, "error": AUTOTAGS_OFF}
        d = self._session(name)
        tag = sessions.clean_tag(tag)
        if not tag or "." not in autotags.registrable(domain):
            return {"ok": False, "error": "Couldn't make that rule."}
        m = sessions.read_meta(d)  # the user asked for it here: a hand removal no longer counts
        gone = [t for t in m.get("tags_removed") or [] if isinstance(t, str) and t.casefold() != tag.casefold()]
        if gone != (m.get("tags_removed") or []):
            sessions.write_meta(d, tags_removed=gone)
        autotags.add_rule(self._data_dir, "domain", domain, tag)
        out = self._autotag_apply(d)
        if sessions.has_tag(m, tag):
            pass
        elif any(t.casefold() == tag.casefold() for t in out["tags"]):
            out["count"] = max(0, out["count"] - 1)  # the others: this one is where the user clicked
        else:  # still recording (left for later) or no such guest any more: tagged here by hand
            out["tags"] = self.set_tags(name, out["tags"] + [tag])["tags"]
        return out

    def dismiss_autotag(self, kind: str, match: str, tag: str = "") -> dict:
        """No to a title offer (for that tag), or × on a domain suggestion: not offered again."""
        if kind not in autotags.KINDS:
            return {"ok": False}
        autotags.dismiss(self._data_dir, kind, match, tag)
        return {"ok": True}

    def autotag_rules(self) -> dict:
        """Settings > Meetings > Auto tags. `on`: the switch (dictado-ng5i.1); while off the rules are paused."""
        return {"rules": [{k: r.get(k, "") for k in ("kind", "match", "label", "tag")}
                          for r in autotags.load(self._data_dir)["rules"]],
                "on": autotags.enabled(self._config_path)}

    def remove_autotag_rule(self, kind: str, match: str, tag: str) -> dict:
        """The tags the rule already added stay on the meetings."""
        autotags.remove_rule(self._data_dir, kind, match, tag)
        return {"ok": True, **self.autotag_rules()}

    def get_session(self, name: str) -> dict:
        d = self._session(name)
        m = sessions.read_meta(d)
        m["dir"] = str(d)
        segs, live_only = [], False
        try:
            segs = json.loads((d / "transcript.json").read_text(encoding="utf-8"))["segments"]
        except (OSError, ValueError, KeyError):
            segs = self._live_lines(d)  # a save put off (dictado-gzc3): the live text until the transcript
            live_only = bool(segs)
        summ = None
        try:  # dictado-nl5: the checked summary, shown above the transcript
            from .summary import JSON
            summ = json.loads((d / JSON).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return {"session": self._page_row(m), "segments": export.turns(segs),  # read in turns, like the .md
                "notes": export.read_notes(d), "summary": summ, "autotag": self._autotag_suggestion(m),
                "exports": [p.name for p in d.glob("transcript.*") if p.suffix in (".txt", ".md", ".srt")],
                "live_only": live_only}

    @staticmethod
    def _live_lines(d: Path) -> list[dict]:
        out = []
        try:
            with open(d / "live.jsonl", encoding="utf-8") as f:
                for raw in f:
                    try:
                        line = json.loads(raw)
                        out.append({"t0": float(line["t0"]), "t1": float(line["t1"]), "text": str(line.get("text", ""))})
                    except (ValueError, KeyError, TypeError):
                        break  # a line still being written
        except OSError:
            pass
        return out

    def week_todos(self, back: int = 0) -> dict:
        """Home > the week's own to-dos from call summaries, by person (dictado-xuu). back=1: last week."""
        from . import todos
        cfg = self._load()
        start = todos.monday(date.today()) - timedelta(days=7 * max(0, int(back or 0)))
        w = todos.week(self._root(), cfg, start, self._data_dir / todos.DIR)
        w.update(enabled=cfg.summaries.enabled, back=max(0, int(back or 0)))
        return w

    def todo_done(self, key: str, done: bool = True) -> dict:
        """A to-do's tick on Home, kept in <data>/todos/done.json."""
        from . import todos
        if not str(key or "").strip():
            return {"ok": False, "error": "Which to-do?"}
        todos.set_done(self._data_dir / todos.DIR, str(key), bool(done))
        return {"ok": True}

    def get_live(self, name: str, since: int = 0) -> dict:
        """live.jsonl lines after the first `since`: a 2-hour meeting is never re-sent whole."""
        d = self._session(name)
        lines = []
        try:
            with open(d / "live.jsonl", encoding="utf-8") as f:
                for i, raw in enumerate(f):
                    if i < since:
                        continue
                    try:
                        lines.append(json.loads(raw))
                    except ValueError:
                        break  # the worker is writing this line right now
        except FileNotFoundError:
            pass
        m = sessions.read_meta(d)
        m["dir"] = str(d)
        return {"lines": lines, "next": int(since) + len(lines), "session": self._page_row(m),
                "notes": export.read_notes(d), "autotag": self._autotag_suggestion(m)}

    # ---------------- Google Calendar (dictado-k19) ----------------
    _gcal_http = None  # tests swap in a fake Google

    def _gcal(self):
        from . import gcal
        return gcal.GoogleCalendar(self._data_dir, **({"http": self._gcal_http} if self._gcal_http else {}))

    def google_calendar(self) -> dict:
        g = self._gcal()
        return {"connected": g.connected, "client": g.client() is not None}

    def connect_google(self) -> dict:
        """Settings > Meetings > Connect Google Calendar: the browser asks the user once, then the
        background app restarts to read the calendar."""
        g = self._gcal()
        out = g.connect(self._open_url)
        if not out["ok"]:
            return {"ok": False, "error": {
                "no_client": "This copy of Ecoscribe has no Google sign-in set up yet.",
                "timeout": "No answer from Google in 3 minutes. Try again.",
                "denied": "Google didn't give access. If your work account blocks it, ask its admin to allow Ecoscribe.",
            }.get(out["error"], "Couldn't connect to Google. Try again.")}
        g.refresh(force=True)
        ev = g.lookup()
        self._signal()
        return {"ok": True, "today": len(g.today()), "now": ev.title if ev else None}

    def disconnect_google(self) -> dict:
        self._gcal().disconnect()
        self._signal()
        return {"ok": True}

    def _google_event(self, name: str, meta: dict) -> dict | None:
        """A meeting recorded without its invite: ask Google for the event at its start, keep it."""
        from datetime import datetime

        from .calendar_ics import meta_info
        g = self._gcal()
        if not g.connected or not meta.get("created"):
            return None
        try:
            ev = g.event_at(datetime.fromisoformat(str(meta["created"])).astimezone(), meta.get("app"))
        except Exception as e:
            log.warning("Google Calendar lookup for an older meeting failed (%s)", type(e).__name__)
            return None
        if ev is None:
            return None
        info = meta_info(ev)
        sessions.write_meta(self._session(name), calendar=info)
        autotags.apply_one(self._session(name), self._data_dir, self._config_path)  # dictado-fnnr, ng5i.1
        return info

    def claude_app(self) -> dict:
        from . import claude_link
        return {"connected": claude_link.is_connected(claude_link.config_files()),
                "frozen": bool(getattr(sys, "frozen", False))}

    def connect_claude_app(self) -> dict:
        """Settings > Meetings > Claude app: add Ecoscribe's read-only MCP server to Claude desktop."""
        from . import claude_link
        if not getattr(sys, "frozen", False):
            return {"ok": False, "error": "Only from the installed Ecoscribe"}
        try:
            done = claude_link.connect(claude_link.config_files(), claude_link.server_entry())
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"Couldn't update Claude's settings: {e}"}
        return {"ok": True, "files": [str(f) for f in done]}

    _calendar_fetch = None  # tests swap in a fake download

    def test_calendar(self, url: str, now: str | None = None) -> dict:
        """Settings > Meetings > Calendar > Test: download the link now, say what it found."""
        from datetime import datetime

        from . import calendar_ics as cal
        if not cal.valid_url(url):
            return {"ok": False, "error": "Paste the secret address in iCal format first."}
        kw = {"fetch": self._calendar_fetch} if self._calendar_fetch else {}
        feed = cal.CalendarFeed(url, self._data_dir, **kw)
        if not feed.refresh(force=True):
            return {"ok": False, "error": "Couldn't read a calendar from that link. Check you copied the secret "
                                          "address in iCal format, and that you're online."}
        when = datetime.fromisoformat(now) if now else None
        ev = feed.lookup(when)
        return {"ok": True, "today": len(feed.today(when)), "now": ev.title if ev else None}

    def save_notes(self, name: str, text: str) -> dict:
        """Notes typed in the session view (t0u.30); empty removes the file."""
        d = self._session(name)
        text = str(text or "")[:50000]
        p = d / export.NOTES
        if text.strip():
            tmp = p.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, p)
        elif p.exists():
            p.unlink()
        return {"ok": True}

    def meetings_state(self) -> dict:
        """meetings.json for the Meetings page. dictado-gb25: while the app isn't running nothing is live, so its
        meeting and job are left out (`app: stopped`); `left` says one of them was mid-way, to carry on at start."""
        st = meetings.read_state(self._data_dir)
        out = {"meeting": None, "job": None, "queue": [Path(q).name for q in st.get("queue", [])]}
        if not self._app_running():
            return {**out, "app": "stopped", "left": bool(st.get("meeting") or st.get("job"))}
        out["app"] = "running"
        if st.get("meeting"):
            out["meeting"] = {**st["meeting"], "name": Path(st["meeting"]["dir"]).name}
        if st.get("job"):
            out["job"] = {**st["job"], "name": Path(st["job"]["dir"]).name}
        return out

    def _live_meeting(self, name: str = "") -> dict | None:
        m = meetings.read_state(self._data_dir).get("meeting")
        if not m or m.get("status") != "recording" or (name and Path(m["dir"]).name != name):
            return None
        return m

    def meeting_sources(self, name: str = "") -> dict:
        """The recording meeting's sources (dictado-s1a): each device, its level and silence, and the
        devices the call app uses; {"ok": False} when it isn't recording."""
        from . import meet_sources, meetui
        m = self._live_meeting(name)
        if m is None:
            return {"ok": False}
        app = m.get("app") or ""
        return meet_sources.view(Path(m["dir"]), meetui.APP_NAMES.get(app, app.capitalize()))

    def use_meeting_source(self, kind: str, device: str) -> dict:
        """The meeting page's button: record `device` as the mic or the computer audio from now on."""
        from . import meet_sources
        m = self._live_meeting()
        if m is None or kind not in ("mic", "system") or not device:
            return {"ok": False, "error": "No meeting is recording."}
        meet_sources.ask(Path(m["dir"]), kind, device)
        return {"ok": True}

    def start_meeting(self, lang: str = "") -> dict:
        return self._send("start_meeting", {"lang": lang} if lang else {})

    def set_meeting_lang(self, lang: str) -> dict:
        return self._send("set_meeting_lang", {"lang": lang})

    def stop_meeting(self) -> dict:
        return self._send("stop_meeting")

    def save_later(self) -> dict:
        """The Saving card's Finish later (dictado-gzc3): the save runs again once the PC is idle."""
        return self._send("save_later")

    def import_files(self, paths: list, lang: str = "auto") -> dict:
        paths = [str(p) for p in (paths or []) if str(p).strip()]
        if not paths:
            return {"ok": False, "error": "No files"}
        return self._send("import_files", {"paths": paths, "lang": lang or "auto"})

    def pick_files(self) -> dict:
        import webview
        kinds = ("Audio and video (*.mp3;*.m4a;*.wav;*.ogg;*.opus;*.flac;*.mp4;*.webm;*.mkv;*.mov)", "All files (*.*)")
        got = webview.windows[0].create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=kinds)
        return {"paths": list(got or [])}

    def pick_style_file(self) -> dict:
        """dictado-jq7p: the writing style file for command mode (saved with the other settings)."""
        import webview
        kinds = ("Text (*.md;*.txt)", "All files (*.*)")
        got = webview.windows[0].create_file_dialog(webview.FileDialog.OPEN, file_types=kinds)
        path = (list(got) if isinstance(got, (list, tuple)) else [got] if got else [None])[0]
        return {"path": str(path) if path else ""}

    def open_style_file(self, path: str) -> dict:
        p = Path(str(path or "")).expanduser()
        if not p.is_file():
            return {"ok": False, "error": "The file isn't there any more"}
        _startfile(str(p))
        return {"ok": True}

    def rename_session(self, name: str, title: str) -> dict:
        title = str(title or "").strip()
        if not title:
            return {"ok": False, "error": "The title can't be empty"}
        sessions.rename(self._session(name), title)
        return {"ok": True}

    def _in_use(self) -> set[str]:
        """The meetings the background app works on or has waiting, by folder name."""
        st = meetings.read_state(self._data_dir)
        return {Path(x["dir"]).name for x in (st.get(k) for k in ("meeting", "job", "next_meeting")) if x} | {
            Path(q).name for k in ("queue", "later") for q in st.get(k) or []}

    def _busy(self, d: Path, speakers: bool = False) -> bool:
        """Recording, transcribing or queued (or, with speakers, the speakers pass that rewrites transcript.json)."""
        m = sessions.read_meta(d)
        return (d.name in self._in_use() or m.get("status") in meetings.ACTIVE
                or (speakers and m.get("speakers") in ("pending", "running")))

    def delete_session(self, name: str) -> dict:
        d = self._session(name)
        if self._busy(d):
            return {"ok": False, "error": "It's running: stop it before deleting it"}
        sessions.delete(d)
        return {"ok": True}

    # ---------- the Replace list on a saved transcript (dictado-9lo) ----------
    def _replace_plan(self, name: str):
        """(folder, transcript.json, the replaced segments, {heard: places}, the Replace list)."""
        from .text import replace_counted
        d = self._session(name)
        table = dict(self._load().text.replacements)
        try:
            tr = json.loads((d / "transcript.json").read_text(encoding="utf-8"))
            segs = tr["segments"]
        except (OSError, ValueError, KeyError):
            return d, None, [], {}, table
        texts, counts = replace_counted([s.get("text", "") for s in segs], table)
        return d, tr, [{**s, "text": t} for s, t in zip(segs, texts)], counts, table

    @staticmethod
    def _digest(p: Path) -> str:
        import hashlib
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def _can_undo_replace(self, d: Path) -> bool:
        """Only right after: the backup is there and transcript.json is still what Apply wrote."""
        after = (sessions.read_meta(d).get("replaced") or {}).get("after")
        try:
            return bool(after) and (d / REPLACE_BACKUP).is_file() and self._digest(d / "transcript.json") == after
        except OSError:
            return False

    def replace_preview(self, name: str) -> dict:
        """How many places the current Replace list would change in this transcript, per pair."""
        d, tr, _, counts, table = self._replace_plan(name)
        if self._busy(d, speakers=True):
            return {"ok": False, "error": BUSY}
        pairs = sorted(({"heard": k, "write": table.get(k, ""), "n": n} for k, n in counts.items()), key=lambda x: -x["n"])
        return {"ok": True, "places": sum(counts.values()), "pairs": pairs, "empty": not table,
                "undo": self._can_undo_replace(d)}

    def apply_replacements(self, name: str) -> dict:
        """Apply the Replace list to the saved transcript: transcript.json and its exports; the audio is
        never touched. The transcript before it is kept as transcript.before-replace.json for one Undo."""
        d, tr, segs, counts, table = self._replace_plan(name)
        if self._busy(d, speakers=True):
            return {"ok": False, "error": BUSY}
        if not table:
            return {"ok": False, "error": "Your Replace list is empty: add pairs in Settings › Words."}
        places = sum(counts.values())
        if tr is None or not places:
            return {"ok": True, "places": 0}
        import shutil
        tmp = d / (REPLACE_BACKUP + ".tmp")
        shutil.copyfile(d / "transcript.json", tmp)  # the exact file, not a re-dump
        sessions.replace_retry(tmp, d / REPLACE_BACKUP)
        sessions._write_json(d / "transcript.json", {**tr, "segments": segs})
        sessions.write_meta(d, replaced={"places": places, "after": self._digest(d / "transcript.json")})
        export.write_all(d, self._me())
        return {"ok": True, "places": places}

    def undo_replacements(self, name: str) -> dict:
        """Put back the transcript from before Apply, while nothing else has changed it since."""
        d = self._session(name)
        if self._busy(d, speakers=True):
            return {"ok": False, "error": BUSY}
        if not (d / REPLACE_BACKUP).is_file():
            return {"ok": False, "error": "There's nothing to undo."}
        if not self._can_undo_replace(d):
            return {"ok": False, "error": "The transcript changed after the Replace list was applied, so it can't be undone."}
        sessions.replace_retry(d / REPLACE_BACKUP, d / "transcript.json")
        sessions.write_meta(d, replaced=None)
        export.write_all(d, self._me())
        return {"ok": True}

    def open_folder(self, name: str) -> dict:
        _startfile(str(self._session(name)))
        return {"ok": True}

    def rename_speaker(self, name: str, label: str, new: str) -> dict:
        """Name a speaker of one session ("Speaker 2" -> "Mamá"); empty = back to the label."""
        d = self._session(name)
        try:
            segs = json.loads((d / "transcript.json").read_text(encoding="utf-8"))["segments"]
        except (OSError, ValueError, KeyError):
            segs = []
        label = str(label)
        if label not in {s.get("speaker") for s in segs} or label in ("", "None"):
            return {"ok": False, "error": "No such speaker in this session"}
        names = dict(sessions.read_meta(d).get("speaker_names") or {})
        new = " ".join(str(new or "").split())[:40]
        into = next((x for x in dict.fromkeys(s.get("speaker") for s in segs)
                     if x and x != label and new and new.lower() in (str(x).lower(), str(names.get(x, "")).lower())), None)
        if into:  # dictado-gk9: the same name as another speaker = one person: merge into that one
            for s in segs:
                if s.get("speaker") == label:
                    s["speaker"] = into
            tr = json.loads((d / "transcript.json").read_text(encoding="utf-8"))
            tr["segments"] = segs
            sessions._write_json(d / "transcript.json", tr)
            names.pop(label, None)
            sessions.write_meta(d, speaker_names=names)
            export.write_all(d, self._me())
            return {"ok": True, "names": names, "merged": into}
        if new and new != label:
            names[label] = new
        else:
            names.pop(label, None)
        sessions.write_meta(d, speaker_names=names)
        export.write_all(d, self._me())
        from . import voices
        if new and new != label and voices.on_for(self._load().meetings, sessions.read_meta(d)):  # dictado-8db4
            try:  # t0u.32: this voice is `new` from now on, in later calls too
                emb = json.loads((d / "voices.json").read_text(encoding="utf-8")).get(label)
                if emb:
                    voices.learn(self._data_dir / "voices.json", new, emb)
            except (OSError, ValueError):
                pass
        return {"ok": True, "names": names}

    def voices_info(self) -> dict:
        from . import voices
        n = voices.names(self._data_dir / "voices.json")
        return {"count": len(n), "names": n, "on": self._load().meetings.voice_memory}

    def forget_voices(self) -> dict:
        from . import voices
        voices.forget(self._data_dir / "voices.json")
        return {"ok": True}

    def copy_transcript(self, name: str, kind: str = "text") -> dict:
        s = self.get_session(name)
        meta = sessions.read_meta(self._session(name))
        text = databox.mark(export.for_claude(meta, s["segments"], s["notes"], self._me())) + "\n" if kind == "claude" \
            else export.summary_prompt(meta, s["segments"], s["notes"], self._me()) if kind == "summary" else export.to_txt(s["segments"])
        self._copy(text)
        return {"ok": True, "chars": len(text)}

    def email_participants(self, name: str, how: str = "") -> dict:
        """Meetings > Email to participants (dictado-fnw): a draft in the user's own mail program,
        To: the invite's guests, the transcript in the body when it fits, else copied to paste in.
        Ecoscribe sends nothing itself.
        dictado-qxr: a recorded call with no guest addresses and no calendar to ask (no iCal link, no
        Google sign-in): the note and transcript are copied and Google Calendar opens on the call's day,
        where the event's own Email guests button writes to them. how="draft" / "calendar" picks one."""
        from urllib.parse import quote
        s = self.get_session(name)
        meta = sessions.read_meta(self._session(name))
        info = meta.get("calendar") or {}
        if not info.get("emails") and meta.get("source") == "meeting" and how != "calendar":
            info = self._google_event(name, meta) or info
        to = [e for e in info.get("emails") or [] if "@" in e]
        title = info.get("title") or meta.get("title") or "our meeting"
        day = str(meta.get("created") or "")[:10]
        transcript = export.to_txt(s["segments"]).strip()
        note = ("Hi,\n\nHere's the transcript of our call. It was made automatically by Ecoscribe from a "
                "recording, so expect some mistakes.\n\n")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) and (how == "calendar" or (
                how != "draft" and not to and meta.get("source") == "meeting" and not self._has_calendar())):
            self._copy(note + transcript + "\n")
            y, m, dd = (int(x) for x in day.split("-"))
            self._open_url(f"{GCAL_DAY}/{y}/{m}/{dd}")
            return {"ok": True, "to": [], "via": "calendar", "day": day, "chars": len(transcript)}
        subject = f"Transcript: {title}" + (f" ({day})" if day else "")

        def url(body: str) -> str:
            return (f"mailto:{','.join(to)}?subject={quote(subject)}&body={quote(body)}")
        full = url(note + transcript + "\n")
        inline = len(full) <= MAILTO_MAX
        self._copy(transcript)
        self._open_url(full if inline else url(note + "(The transcript follows: paste it here.)\n"))
        return {"ok": True, "to": to, "inline": inline, "chars": len(transcript), "via": "draft"}

    def share_slack(self, name: str) -> dict:
        """Meetings > Share in Slack (dictado-pnuy): the transcript .md goes on the clipboard as a file and
        Slack opens; Ctrl+V in a chat attaches it. The file name is the whole message: the meeting, who
        spoke, how long. No summary and no notes (they stay the user's). Ecoscribe posts nothing itself."""
        d = self._session(name)
        meta = sessions.read_meta(d)
        try:
            segs = json.loads((d / "transcript.json").read_text(encoding="utf-8"))["segments"]
        except (OSError, ValueError, KeyError):
            segs = []
        if not segs:
            return {"ok": False, "error": "There's no transcript to share yet."}
        me = self._me()
        out = self._data_dir / SHARE_DIR
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("*.md"):  # only the last shared file is kept
            old.unlink(missing_ok=True)
        path = out / export.share_name(meta, segs, me)
        path.write_text(export.to_md(meta, segs, "", me), encoding="utf-8")
        try:
            self._copy_files([path])
        except Exception as e:
            log.exception("share in Slack: clipboard")
            return {"ok": False, "error": f"Couldn't copy the file ({e})."}
        try:
            self._open_url(SLACK_APP)
        except OSError:  # no Slack app: Slack in the browser
            self._open_url(SLACK_WEB)
        return {"ok": True, "file": path.name, "people": export.participants(meta, segs, me)}

    def _has_calendar(self) -> bool:
        """An iCal link or a Google sign-in: somewhere Ecoscribe can look up a call's guests."""
        if self._load().meetings.calendar_url:
            return True
        try:
            return self._gcal().connected
        except Exception:
            return False

    def save_export(self, name: str, fmt: str) -> dict:
        if fmt not in ("txt", "md", "srt"):
            return {"ok": False, "error": "formato"}
        d = self._session(name)
        src = d / f"transcript.{fmt}"
        if (d / "transcript.json").exists():
            export.write_all(d, self._me())  # fresh every time: a rename since the meeting must show in the file
        import shutil
        title = sessions.read_meta(d).get("title") or "transcript"
        out = self._export_dir()
        try:
            private.export_folder(out)  # one click, no dialog (the user, 2026-10-05)
        except OSError:
            return {"ok": False, "error": f"Can't write to {out}: pick another folder in Settings › Meetings."}
        base = f"{d.name[:16]}_{sessions.slug(title)}"
        dest, n = out / f"{base}.{fmt}", 2
        while dest.exists():
            dest, n = out / f"{base}-{n}.{fmt}", n + 1
        shutil.copyfile(src, dest)
        private.exported(dest)
        self._last_export = dest
        return {"ok": True, "path": str(dest), "name": dest.name, "folder": out.name or str(out)}

    def _export_dir(self) -> Path:
        """Where Download puts files: the folder picked in Settings, else Downloads."""
        picked = self._load().ui.export_dir
        return Path(picked).expanduser() if picked else self._downloads

    def show_export(self, path: str) -> dict:
        """The toast's Open folder: the folder, the file selected. Only the file just saved."""
        last = getattr(self, "_last_export", None)
        if last is None or Path(path) != last or not last.exists():
            return {"ok": False, "error": "That file is gone."}
        _reveal(str(last))
        return {"ok": True}

    def pick_export_dir(self) -> dict:
        """Settings > Meetings > Downloads go to > Change: a folder dialog, saved at once."""
        import webview
        got = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER, directory=str(self._export_dir()))
        if not got:
            return {"ok": False}
        return self.set_export_dir(got[0] if isinstance(got, (list, tuple)) else got)

    def set_export_dir(self, path: str) -> dict:
        """Empty = back to Downloads. Only the window reads it, so no restart."""
        path = str(path or "").strip()
        if path and not Path(path).expanduser().is_dir():
            return {"ok": False, "error": "That folder doesn't exist."}
        c = self._load()
        c.ui.export_dir = path
        tomlw.save(c, self._config_path)
        return {"ok": True, "export_dir": str(self._export_dir()), "export_default": not path}

    def _send(self, cmd: str, args: dict | None = None, **kw) -> dict:
        return self._commands(self._data_dir, cmd, args, **kw)

    def retry_dictation(self, rid: str, lang: str = "") -> dict:
        """History > Retry (dictado-a2r): the background app transcribes the kept audio again."""
        return self._send("retry", {"id": rid, "lang": lang or None}, wait_s=120.0)

    # ---------------- misc ----------------
    # ---------- troubleshooting (t0u.37) ----------
    def crashes(self) -> dict:
        """Home: crashes the user hasn't dismissed, newest first; gave_up when the watchdog stopped."""
        from . import crash
        out = []
        for d in crash.unseen(self._data_dir, "user")[:5]:
            rep = (d / "report.md").read_text(encoding="utf-8", errors="replace")
            m = re.search(r"- Exit: (.*)", rep)
            out.append({"name": d.name, "when": d.name[:15].replace("_", " "), "exit": m.group(1) if m else "",
                        "gave_up": "stopped restarting" in rep})
        st = status.read(self._data_dir / "status.json") or {}
        return {"items": out, "gave_up": st.get("state") == "crashed"}

    def copy_crash_report(self, name: str) -> dict:
        from . import crash, debug_privacy
        d = self._crash_dir(name)
        if d is None:
            return {"ok": False, "error": "Report not found"}
        self._copy(debug_privacy.scrub(crash.for_claude(d), self._data_dir, root=self._root()))
        crash.mark_seen(d, "user")
        return {"ok": True}

    def dismiss_crash(self, name: str) -> dict:
        from . import crash
        d = self._crash_dir(name)
        if d is not None:
            crash.mark_seen(d, "user")
        return {"ok": True}

    def _crash_dir(self, name: str):
        from . import crash
        d = crash.crashes_dir(self._data_dir) / Path(str(name)).name
        return d if (d / "report.md").exists() else None

    def debug_info(self) -> str:
        """Settings > Troubleshooting > Copy debug info for Claude: everything to start debugging, and nothing
        personal (dictado-4w7f.6): no user name or folder path, no meeting title, only the settings that differ from
        the defaults, lists as counts."""
        from . import __version__, crash, debug_privacy
        d = self._data_dir

        def tail(name, n):
            p = d / name
            try:
                lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
            except OSError:
                return f"(no {name})"
            return "\n".join(lines)
        reps = crash.reports(d)[:5]
        live = sorted((crash.crashes_dir(d) / "live").glob("freeze-*.log")) if (crash.crashes_dir(d) / "live").exists() else []
        parts = ["Ecoscribe debug info. Please find what's wrong. Data folder: the Ecoscribe folder", "",
                 f"Version: {__version__}", f"Platform: {_platform()}", f"GPU: {_gpu()}", f"Status: {json.dumps(status.read(d / 'status.json') or {}, ensure_ascii=False)}", "",
                 "Recent crashes: " + (", ".join(p.name for p in reps) or "none"),
                 "Freezes recorded: " + (", ".join(p.name for p in live[-5:]) or "none"), "",
                 crash.health_text(crash.health(d)).replace("# Ecoscribe health", "## Health"),
                 "## Settings that differ from the defaults (lists as counts)", "```",
                 debug_privacy.settings_text(self._config_path), "```", ""]
        logs = (("ecoscribe.log", 200), ("engine-worker.log", 40), ("engine-worker-fault.log", 60),
                ("gpu-failed.json", 5), ("supervisor.log", 30), ("detect.log", 20))
        if sys.platform != "win32":  # native libraries (MLX, PyObjC, CUDA) print their errors to stderr.log
            logs += (("stderr.log", 40),)
        for name, n in logs:
            parts += [f"## {name} (last {n} lines)", "```", tail(name, n), "```", ""]
        for p in live[-2:]:
            text = p.read_text(encoding="utf-8", errors="replace")
            if len(text) > 5000:  # whole lines, as in crash.for_claude
                text = text[:5000].rpartition("\n")[0]
            parts += [f"## {p.name}", "```", text, "```", ""]
        return debug_privacy.scrub("\n".join(parts), d, root=self._root())

    def copy_debug_info(self) -> dict:
        self._copy(self.debug_info())
        return {"ok": True}

    def open_logs_folder(self) -> dict:
        _startfile(str(self._data_dir))  # Explorer / Finder
        return {"ok": True}

    def open_log(self) -> dict:
        _startfile(str(self._data_dir / "ecoscribe.log"))
        return {"ok": True}

    # ---------- a newer version (dictado-cjk) ----------
    def update_notice(self) -> dict:
        """Home and the pop-up: {"version", "url"} when a newer release is out and not dismissed, plus where
        the self-update is (selfupdate.home_state) and whether a call records now (`in_call`); {} otherwise.
        Only reads what the app saved (updates.py, selfupdate.py): never waits on the network. The note that the
        last Quit couldn't install (`quit`) comes once."""
        from . import selfupdate, updates
        cfg = self._load()
        if not cfg.ui.update_check:
            return {}
        st = updates.load(self._data_dir)
        n = updates.notice(st, __version__)
        if not n:
            return {}
        out = {**n, **selfupdate.home_state(st, __version__, cfg.ui.auto_update)}
        if out.get("quit"):
            updates._update(self._data_dir, quit_skipped=None)
        if out.get("install"):
            out["in_call"] = selfupdate.in_call(meetings.read_state(self._data_dir))
        if out.get("install") == "installing" and not self.get_status()["alive"]:
            started = st.get("install_started")
            if not started:
                out["install"] = "ready"  # nobody to install it (the app was quit): never an Installing screen that waits forever
            elif time.time() - float((started if isinstance(started, dict) else {}).get("at") or 0) > STALE_INSTALL_S:
                out["install"] = "failed"  # Setup started minutes ago and nothing came back: it refused or failed
        return out

    def install_update_now(self, version: str = "") -> dict:
        """Install now, on Home or the pop-up (dictado-9zeo.1): the background app gets this version if it isn't
        here yet and installs it at once (selfupdate.PressWatcher reads the press within a second); the window
        shows the Installing screen. While a call records it doesn't: {"ok": False, "blocked": "call"}, and the
        button says Finish the call first until the call ends."""
        from . import selfupdate, updates
        if not selfupdate.SUPPORTED or not updates.parse(version):
            return {"ok": False}
        if selfupdate.in_call(meetings.read_state(self._data_dir)):
            return {"ok": False, "blocked": "call"}
        if not self.get_status()["alive"]:  # the background app installs it: it must be running
            return {"ok": False, "stopped": True}
        return {"ok": selfupdate.request_install(self._data_dir, version)}

    def update_later(self, version: str = "") -> dict:
        """The pop-up's Later: not asked again for this version; Home keeps Install now."""
        from . import selfupdate
        return {"ok": selfupdate.later(self._data_dir, version)}

    def open_update(self) -> dict:
        from . import updates
        n = updates.notice(updates.load(self._data_dir), __version__)
        if not n:
            return {"ok": False}
        self._open_url(n["url"])  # the release page: the .exe and the .dmg are both there
        return {"ok": True}

    def open_guide(self, page: str, section: str = "") -> dict:
        """A user guide in docs/ on GitHub, as of this version's release (dictado-2xpp). Only the guides
        by name; the section is a heading's anchor (letters, digits, dashes)."""
        from .updates import REPO
        if page not in GUIDES or not re.fullmatch(r"[a-z0-9-]*", section or ""):
            return {"ok": False}
        self._open_url(f"https://github.com/{REPO}/blob/v{__version__}/docs/{page}.md" + (f"#{section}" if section else ""))
        return {"ok": True}

    def dismiss_update(self, version: str = "") -> dict:
        from . import updates
        updates.dismiss(self._data_dir, version)
        return {"ok": True}

    def whats_new(self) -> dict:
        """Home: this version's new features, once after an update (dictado-owyk): {"version", "items", "url"} or {}."""
        from . import whatsnew
        from .updates import release_url
        try:
            n = whatsnew.pending(self._data_dir, __version__, updated=(self._data_dir / "welcome_done").exists())
        except Exception:  # noqa: BLE001  a card, never worth an error on Home
            log.exception("what's new failed")
            return {}
        return {**n, "url": release_url(f"v{__version__}")} if n else {}

    def dismiss_whats_new(self) -> dict:
        from . import whatsnew
        whatsnew.mark_seen(self._data_dir, __version__)
        return {"ok": True}

    def open_release_notes(self) -> dict:
        from .updates import release_url
        self._open_url(release_url(f"v{__version__}"))
        return {"ok": True}

    def get_welcome(self) -> dict:
        return {"done": (self._data_dir / "welcome_done").exists()}

    def finish_welcome(self) -> dict:
        (self._data_dir / "welcome_done").write_text(time.strftime("%Y-%m-%d"), encoding="utf-8")
        return {"ok": True}

    # ---------------- first-run setup (dictado-zpz) ----------------
    def setup_info(self, languages: str = "") -> dict:
        """The speech models for these languages (required / recommended, downloaded or not) and,
        on the Mac, the permissions dictation needs."""
        from . import models
        c = self._load()
        langs = [x.strip() for x in str(languages).split(",") if x.strip()] or c.whisper.languages
        cpu = models.no_gpu(c.whisper)
        rows = models.setup_models(c.whisper, langs, cpu=cpu) + models.cpu_choices(langs, cpu)
        for m in rows:
            m["ready"] = models.is_ready(m["name"])
        perms, fix_command = [], ""
        if sys.platform == "darwin":
            from .platform.macos import permissions
            st = permissions.status()
            perms = [{"key": k, "label": permissions.PANES[k][0], "granted": bool(st.get(k)),
                      "ask": not st.get(k) and permissions.can_ask(k)} for k in permissions.DICTATION]
        elif sys.platform.startswith("linux"):  # the dictation key and typing (dictado-dbae.15): only when one is missing
            from .platform.linux import access
            perms, fix_command = access.rows(), access.COMMAND
        return {"models": rows, "permissions": perms, "fix_command": fix_command}

    def open_permission(self, key: str) -> dict:
        if sys.platform == "darwin":
            from .platform.macos import permissions
            if key in permissions.PANES:
                return {"ok": True, "did": permissions.ask_or_open(key)}
        if sys.platform.startswith("linux"):  # one fix for both rows, behind the system's password prompt
            from .platform.linux import access
            if key in access.KEYS:
                return access.fix()
        return {"ok": False}

    def setup_models_start(self, names: list) -> dict:
        """Download `names` one after another in the background; poll setup_models_progress()."""
        import threading
        from . import models
        dl = getattr(self, "_dl", None)
        if dl and dl["running"]:
            return self.setup_models_progress()
        dl = self._dl = {"running": True, "error": None,
                         "models": {n: {"done": 0, "total": None, "ready": models.is_ready(n)} for n in names}}

        def run():
            try:
                for n in names:
                    row = dl["models"][n]
                    if row["ready"]:
                        continue

                    def progress(done, total, row=row):
                        row["done"], row["total"] = done, total
                    models.prepare(n, progress=progress)
                    row["ready"] = True
                    if n == models.CPU_SV_MODEL:
                        self._cpu_sv_changed()
            except Exception as e:
                log.exception("setup model download failed")
                dl["error"] = str(e) or type(e).__name__
            finally:
                dl["running"] = False
        threading.Thread(target=run, name="ecoscribe-setup-models", daemon=True).start()
        return self.setup_models_progress()

    def models_info(self) -> dict:
        """Settings > Speech models (dictado-z4q): both models, what each is for, on disk or not."""
        from . import models
        c = self._load()
        cpu = models.no_gpu(c.whisper)
        rows = models.setup_models(c.whisper, c.whisper.languages, cpu=cpu) + models.cpu_choices(c.whisper.languages, cpu)
        using = models.cpu_model(c.whisper.languages) if cpu else None
        for m in rows:
            m["ready"] = models.is_ready(m["name"])
            m["disk"] = models.disk_size(m["name"]) if m["ready"] else 0
            if using == models.CPU_SV_MODEL and m["name"] in (models.CPU_MODEL, models.CPU_SV_MODEL):
                m["required"] = m["name"] == using  # the row tagged In use is the one dictation loads (dictado-4w7f.5)
        return {"models": rows}

    def _cpu_sv_changed(self) -> None:
        """KB-Whisper small came or went: reload, so Swedish-only dictation on the processor switches at once."""
        from . import models
        c = self._load()
        if models.no_gpu(c.whisper) and list(c.whisper.languages) == ["sv"]:
            self._signal()

    def delete_model(self, name: str) -> dict:
        from . import models
        c = self._load()
        if name not in (c.whisper.model, c.whisper.sv_model, models.CPU_MODEL, models.CPU_SV_MODEL):
            return {"ok": False, "error": "unknown model"}
        try:
            ok = models.delete(name)
            if ok and name == models.CPU_SV_MODEL:
                self._cpu_sv_changed()
            return {"ok": ok}
        except OSError:
            log.exception("model delete failed")
            return {"ok": False, "error": "It's in use right now. Try again in a few minutes, when Ecoscribe has been idle."}

    def setup_models_progress(self) -> dict:
        dl = getattr(self, "_dl", None) or {"running": False, "error": None, "models": {}}
        return {"running": dl["running"], "error": dl["error"], "models": {k: dict(v) for k, v in dl["models"].items()}}


def _listen_for_focus(win) -> None:
    import threading
    lst = ipc.focus_listener()

    def run():
        while True:
            msg = lst.wait(None)
            if msg is None:
                return
            try:
                win.restore()
                win.show()
                if sys.platform == "darwin":
                    from AppKit import NSApplication
                    from PyObjCTools import AppHelper
                    AppHelper.callAfter(NSApplication.sharedApplication().activateIgnoringOtherApps_, True)  # main thread
                if msg.startswith(b"page:"):
                    win.evaluate_js(f"window.__ecoscribe.show({json.dumps(msg[5:].decode())})")
            except Exception:
                log.exception("focus request failed")
    threading.Thread(target=run, name="ecoscribe-ui-focus", daemon=True).start()
    win.events.closed += lst.close


def web_dir() -> Path:
    return Path(__file__).resolve().parent / "web"


# Tests only (dictado-0up): ECOSCRIBE_QUIET_WINDOW=<port> opens a test copy off-screen that never takes
# focus, next to the user's own window, with WebView2's debug port on localhost:<port> for Playwright.
QUIET_ENV = "ECOSCRIBE_QUIET_WINDOW"
OFF_SCREEN = -32000


WINDOW_PID = "window.pid"  # the process holding the one-window lock (dictado-jaty)
WINDOW_PAGE = "window_page.txt"  # the page the open window shows, for install.sh to reopen it on (dictado-uwga)
LINGER_S = 5.0  # a closed window's process is gone by then, or it is ended
STARTING_S = 15.0  # a holder younger than this may still be opening its window (a double-click on Open)


def _holder_pid() -> int | None:
    try:
        return int((paths.data_dir() / WINDOW_PID).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _end_stale() -> bool:
    """The lock's holder has no window: end it when it's a copy of this program (Windows; the Mac:
    dictado-jaty.1). Never one that took the lock less than STARTING_S ago: it may still be opening."""
    end = getattr(ipc, "end_stale_ui", None)
    pid = _holder_pid()
    try:
        age = time.time() - (paths.data_dir() / WINDOW_PID).stat().st_mtime
    except OSError:
        age = None
    if age is not None and age < STARTING_S:
        log.info("window lock held by pid %s for %.0f s: still opening, left alone", pid, age)
        return False
    ok = bool(end and end(pid))
    log.warning("window lock held by pid %s with no window: %s", pid, "ended it" if ok else "could not end it")
    return ok


def _claim(single_instance, focus, end_stale) -> bool:
    """dictado-jaty: True when this process opens the window. An open window only comes forward; a process
    that holds the lock with no window (it outlived its window) is ended, so Open never does nothing."""
    if single_instance(ipc.UI_MUTEX):
        return True
    if focus():
        return False
    return bool(end_stale()) and single_instance(ipc.UI_MUTEX)


def _end_after_close(delay: float = LINGER_S, dump=None, exit_=None) -> None:
    """dictado-jaty: once the window closes, the process is gone within `delay`. If something still holds it,
    every thread's stack goes to window.log (that is the cause) and the process ends anyway."""
    import threading

    def run():
        time.sleep(delay)
        log.error("window closed %.0f s ago and the process is still here: every thread's stack follows, then it ends",
                  delay)
        try:
            (dump or _dump_stacks)()
        except Exception:
            log.exception("stack dump failed")
        from . import winutil
        (exit_ or winutil.hard_exit)(0)
    threading.Thread(target=run, name="ecoscribe-ui-linger", daemon=True).start()


def _dump_stacks() -> None:
    import faulthandler
    for h in logging.getLogger().handlers:
        h.flush()
    with open(paths.data_dir() / "window.log", "a", encoding="utf-8") as f:
        faulthandler.dump_traceback(file=f, all_threads=True)


def main(page: str | None = None) -> int:
    from . import palette as P
    from . import winutil
    winutil.setup_logging(paths.data_dir() / "window.log")
    quiet = os.environ.get(QUIET_ENV)
    if not quiet:
        if not _claim(winutil.single_instance, ipc.focus_ui, _end_stale):
            log.info("window already open: brought it forward")
            return 0
        try:
            (paths.data_dir() / WINDOW_PID).write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass
    log.info("window opening pid=%d page=%s quiet=%s", os.getpid(), page, bool(quiet))
    import webview
    api = Api(page=page)
    url = (web_dir() / "index.html").as_uri()
    kw = {}
    if quiet:
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(quiet)
        kw = {"x": OFF_SCREEN, "y": OFF_SCREEN, "focus": False, "hidden": True}
    dark = theme_is_dark(api._load().ui.theme)  # the window's colour before the page paints (dictado-u9h)
    win = webview.create_window(ipc.UI_TITLE, url, js_api=api, width=980, height=720, min_size=(820, 560),
                                background_color=P.PAPER_DARK if dark else P.PAPER, text_select=True, **kw)

    def on_closed():
        log.info("window closed")
        _end_after_close()
        api.mic_test_stop()
    win.events.closed += on_closed

    def on_drop(e):  # pywebview fills pywebviewFullPath only for drops handled from Python
        paths = [f.get("pywebviewFullPath") for f in (e.get("dataTransfer") or {}).get("files", [])]
        win.evaluate_js(f"window.__ecoscribe.dropped({json.dumps([p for p in paths if p])})")

    def on_loaded():
        from webview.dom import DOMEventHandler
        win.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True, stop_propagation=True)
    win.events.loaded += on_loaded
    if sys.platform != "win32":  # no FindWindow: a second launch asks us over a socket to come forward
        _listen_for_focus(win)
    if sys.platform.startswith("linux"):  # the desktop shows "Ecoscribe" and its icon, not the script's name
        _app_identity()
    webview.start(gui=WEBVIEW_GUI, private_mode=False,
                  storage_path=str(paths.data_dir() / "webview"), debug=bool(os.environ.get("ECOSCRIBE_DEVTOOLS")))
    api.mic_test_stop()
    log.info("window process ending")
    return 0
