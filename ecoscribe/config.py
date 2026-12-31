"""Config: dataclass defaults, optionally overridden by a TOML file."""
from __future__ import annotations

import logging
import sys
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

log = logging.getLogger(__name__)

# Right Alt is deliberately absent: on the user's Swedish layout it is AltGr (@ { [ ]).
KEYS = {"rctrl": 0xA3, "scrolllock": 0x91, "pause": 0x13}
KEYS.update({f"f{n}": 0x7C + (n - 13) for n in range(13, 25)})
MAC = sys.platform == "darwin"
if MAC:  # Mac virtual keycodes. No Right Ctrl on a MacBook: Right Command (uat, D2). Right Option is the
    # Swedish layout's @ [ ] { } key, the AltGr of the Mac: not allowed, same rule as Windows.
    KEYS = {"rcmd": 54, "rctrl": 62, "fn": 63, "f13": 105, "f14": 107, "f15": 113, "f16": 106,
            "f17": 64, "f18": 79, "f19": 80}


@dataclass
class HotkeyCfg:
    key: str = "rcmd" if MAC else "rctrl"
    max_tap_s: float = 1.0
    # t0u.28: hold the key to talk, let go to stop (a tap still toggles). Lone keys only.
    hold_to_talk: bool = False
    hold_s: float = 0.5  # held this long with nothing else pressed = hold-to-talk
    numpad_enter: bool = False  # the numpad's Enter is a second dictation key (it no longer types Enter)

    @property
    def vk(self) -> int:
        """The lone key's vk; 0 for a combo (hotkeys.ComboMatcher handles those)."""
        return KEYS.get(self.key, 0)


@dataclass
class AudioCfg:
    device: str = ""  # part of the mic's name; "" = the system's default mic
    host: str = "Core Audio" if MAC else "PipeWire" if sys.platform.startswith("linux") else "MME"  # Linux: dbae.9
    samplerate: int = 16000
    preroll_s: float = 0.4
    # Closed while idle: no permanent "app is using your microphone" icon. Costs the
    # pre-roll (which only holds silence anyway while the mic is muted) and ~25 ms.
    keep_open: bool = False
    # Both mics were found muted at volume 0; open the mic only while recording.
    unmute_while_recording: bool = sys.platform == "win32"  # the muted-at-0 mics were a Windows thing
    unmute_volume: float = 0.8


@dataclass
class WhisperCfg:
    model: str = "large-v3-turbo"
    device: str = "mlx" if MAC else "cuda"  # mlx = Apple GPU (Metal), spike/report-mac.md
    compute_type: str = "float16"
    beam_size: int = 5
    extra_languages: list = field(default_factory=list)  # dictado-ehs: added beyond English + Swedish
    languages: list = field(default_factory=lambda: ["en"])  # English by default; add "es" to allow Spanish
    # Swedish dictation (t0u.24) runs on its own model: turbo got 8.4 % WER on Swedish, large-v3 3.4 %
    # (spike 2026-10-05); int8_float16 = same WER, ~2.3 GB instead of 3.5. Only for languages == ["sv"].
    sv_model: str = "Systran/faster-whisper-large-v3"
    sv_compute_type: str = "int8_float16"
    # true: the model lives in a worker started at the tap and stopped after idle_exit_s
    # (frees GPU memory and RAM between dictations). false: loaded at startup, kept (1.1).
    on_demand: bool = True  # 1.2 default: no model resident all day
    idle_exit_s: float = 600.0


@dataclass
class TextCfg:
    append_space: bool = True
    strip_fillers: bool = True
    vocabulary: list = field(default_factory=list)  # names/terms Whisper should spell your way (prompt)
    voice_commands: bool = False  # "new line", "new paragraph", a closing "send it" (presses Enter)
    # dictado-67v: the user's own phrases per command and language, over the built-in ones (text.VOICE_COMMANDS):
    # {"line": {"en": ["new line", "next line"]}}; a language left out keeps its built-in phrases
    voice_phrases: dict = field(default_factory=dict)
    # dictado-gee5: the languages whose phrases count, e.g. ["en", "es"]; empty = every language (as before)
    voice_langs: list = field(default_factory=list)
    # names on the window you dictate into go in that dictation's prompt (t0u.27: names right
    # 77 % -> 87 % on real speech, no time cost; read locally through UI Automation)
    screen_names: bool = True
    # Linux: read inside windows through AT-SPI (the no-text-box check, names in the front window); turns the
    # desktop's accessibility on, which slows some apps, so off unless the user switches it on (dictado-dbae.16)
    read_inside_windows: bool = False
    replacements: dict = field(default_factory=dict)  # dictado-b7u: heard -> written, anywhere ("poll request" -> "pull request")
    snippets: dict = field(default_factory=dict)  # t0u.29: spoken trigger -> saved text ("my email" -> ...)
    # dictado-h0m (app_styles.py): a style per kind of app (terminal, chat, email, other), picked at the paste:
    # capital at the start, full stop at the end, voice commands. Off: every app as today.
    per_app_styles: bool = False
    app_styles: dict = field(default_factory=dict)  # {"chat": {"full_stop": false}, ...}; missing = app_styles.DEFAULTS
    # dictado-ehc (corrections.py): "scratch that" drops the sentence before it; a dictation with "no wait"
    # and the like goes to Claude (the user's Claude Code login), so off by default
    self_corrections: bool = False
    correction_model: str = "haiku"
    correction_timeout_s: float = 5.0  # Haiku through Claude Code answered in 2.4-3.2 s; slower = the text as heard
    # dictado-ua2 (command_mode.py): dictation key + E with text selected, say what to change; the selection
    # goes to Claude, so off by default
    command_mode: bool = False
    # dictado-a1d: its keys. A letter or digit = the dictation key + it ("e": Right Ctrl + E); a combo
    # like "ctrl+shift+e" = its own shortcut, which also works when the dictation key is a combo
    command_key: str = "e"
    command_model: str = "haiku"
    command_timeout_s: float = 20.0  # an edit the user asked for can wait longer than a dictation
    # dictado-jq7p: the user's own writing style (a .md or .txt file), read on every edit and sent with it;
    # with a style set the edit uses command_style_model, which follows a style better than Haiku
    command_style_file: str = ""
    command_style_model: str = "sonnet"


@dataclass
class UiCfg:
    overlay: bool = True
    live_text: bool = True  # dictado-live: the pill shows what it has heard so far while you dictate
    insights: bool = False  # dictado-3je: the Insights tab (what your dictations say about how you talk)
    export_dir: str = ""  # dictado-yq9: where Download puts transcripts; empty = the Downloads folder
    typing_wpm: int = 40  # dictado-d8e: your typing speed, what Insights' time saved is measured against
    speech_feedback: bool = False  # dictado-9jc.3: the pill notes fillers and hedges after a message to a person
    sounds: bool = True
    debug_log: bool = False  # t0u.37: Settings > Troubleshooting > Detailed logging (DEBUG level)
    update_check: bool = True  # dictado-cjk: once a day, ask GitHub if a newer release is out (updates.py)
    auto_update: bool = False  # dictado-nmo, 9zeo.1: Download by itself; a pop-up then asks Install now or Later
    theme: str = "system"  # dictado-u9h: the window's look: "system" (follows the OS), "light" or "dark"


@dataclass
class LimitsCfg:
    max_record_s: float = 600.0
    min_audio_s: float = 0.3
    hook_reinstall_s: float = 30.0
    hook_process: bool = True  # t0u.37: keyboard/mouse hooks in their own process (a frozen app can't stall the PC)


def _default_routes() -> dict:
    # sv on large-v3, not KB-Whisper: on real Swedish podcast speech, played back and through
    # loopback, large-v3 had 3.5% WER vs KB 5.8 to 8.8% (spike/sv_real, 2026-10-05). KB stays
    # available as a route ("KBLab/kb-whisper-large") for dialect-heavy audio.
    return {"sv": "Systran/faster-whisper-large-v3", "en": "large-v3-turbo", "es": "large-v3-turbo",
            "*": "Systran/faster-whisper-large-v3"}


@dataclass
class TranscribeCfg:
    """Meeting / file transcription. `routes` maps a language code to a model ("*" = any other).
    A [transcribe] routes table in config.toml REPLACES the whole default table (load() sets
    each key as a whole value), so an override must include "*"; routing falls back to the
    default "*" model if it does not."""
    routes: dict = field(default_factory=_default_routes)
    detector_model: str = "large-v3-turbo"
    compute_type: str = "int8_float16"  # spike 2026-10-02: same WER as float16, about half the VRAM
    beam_size: int = 5
    root: str = ""  # empty: %LOCALAPPDATA%\ecoscribe\transcripts
    # Where the big transcription models live (HF cache in <models_root>\hf, mirrors next to it,
    # one drive so the mirror can hard-link). Empty: %LOCALAPPDATA%\ecoscribe\models.
    models_root: str = ""
    # Your own command, started with the session folder once a transcript is done (after_hook.py)
    after_transcribe: list = field(default_factory=list)


@dataclass
class MeetingsCfg:
    """Call detection (detect.py + meetwatch.py). mode: "prompt" asks near the pill,
    "auto" starts recording by itself, "off" never looks."""
    mode: str = "prompt"
    grace_s: float = 10  # mic released this long = the call ended (mute toggles, quick rejoins); 20 felt too long (dictado-mtc)
    silence_stop_s: float = 180  # backup when the end is missed: both tracks silent this long
    default_lang: str = "en"  # English by default, like dictation (dictado-607); a saved config keeps its own
    # dictado-f9wr: the languages to pick from for a meeting or a file; empty = never saved, follows the dictation
    # languages (languages.meeting_langs). Never read by dictation, so one here can't move it off the fast model.
    languages: list = field(default_factory=list)
    speakers: bool = True  # tell remote voices apart after a call (needs the speaker add-on)
    voice_memory: bool = True  # t0u.32: name a voice once, recognised in later calls (local voices.json)
    my_name: str = ""  # the user's own lines show this instead of "Me" (window, exports); empty = "Me"
    calendar_url: str = ""  # t0u.35: secret iCal link; names meetings from the event happening now
    auto_tags: bool = False  # dictado-ng5i.1: auto tags are opt-in; off until the user turns them on
    not_calls: list = field(default_factory=list)  # dictado-34y0: browser title words that mark a page as not a call
    not_call_apps: list = field(default_factory=list)  # dictado-p49p.2: call apps never recorded (signal, whatsapp...)
    no_voice_apps: list = field(default_factory=list)  # dictado-8db4: apps whose calls save and recognise no voice
    # dictado-8db4: how many days a finished meeting keeps its audio, and its transcript; 0 = forever. Nothing is
    # deleted on these alone: keep.py also needs the yes given on the list in Settings for exactly these days
    keep_audio_days: int = 0
    keep_transcripts_days: int = 0


@dataclass
class PersonalCfg:
    """dictado-qlj: which recorded sessions count as personal. Automatic steps over meetings (summaries)
    only ever touch these; asking about any session by hand still works. A session's own meta
    "personal": true/false wins over the rules below."""
    apps: list = field(default_factory=lambda: ["signal", "whatsapp", "telegram", "discord"])
    languages: list = field(default_factory=list)  # e.g. ["el"]: a call in this language is personal (a language class)
    title_prefix: str = "p-"  # a title that starts with this marks a call personal by hand


@dataclass
class ClaudeCfg:
    """claude_cli.py: the user's own Claude Code login, for summaries (and later self-corrections, command mode)."""
    command: list = field(default_factory=list)  # empty: wsl.exe + login shell on Windows, a login shell on macOS


@dataclass
class SummariesCfg:
    """dictado-crf: a short summary next to every personal call (personal.py), each item checked against the call."""
    enabled: bool = False  # off by default: needs Claude Code logged in, and the call text goes to Claude
    model: str = "sonnet"  # accuracy over speed for summaries
    timeout_s: float = 300
    max_age_days: int = 14  # older calls are only summarized by hand (--summarize DIR)


@dataclass
class SearchCfg:
    """dictado-2i1 (meaning.py): the Claude app's search by meaning. "auto" switches it on after the first
    word search that found no call (the model, about 0.55 GB, downloads then); "on" / "off" force it."""
    meaning: str = "auto"


@dataclass
class Config:
    hotkey: HotkeyCfg = field(default_factory=HotkeyCfg)
    audio: AudioCfg = field(default_factory=AudioCfg)
    whisper: WhisperCfg = field(default_factory=WhisperCfg)
    text: TextCfg = field(default_factory=TextCfg)
    ui: UiCfg = field(default_factory=UiCfg)
    limits: LimitsCfg = field(default_factory=LimitsCfg)
    transcribe: TranscribeCfg = field(default_factory=TranscribeCfg)
    meetings: MeetingsCfg = field(default_factory=MeetingsCfg)
    personal: PersonalCfg = field(default_factory=PersonalCfg)
    claude: ClaudeCfg = field(default_factory=ClaudeCfg)
    summaries: SummariesCfg = field(default_factory=SummariesCfg)
    search: SearchCfg = field(default_factory=SearchCfg)


def load(path: Path | None) -> Config:
    cfg = Config()
    if path is None or not Path(path).exists():
        return cfg
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    for section, values in data.items():
        target = getattr(cfg, section, None)
        if target is None or not isinstance(values, dict):
            log.warning("config: unknown section [%s] ignored", section)
            continue
        names = {f.name for f in fields(target)}
        for key, value in values.items():
            if key not in names:
                log.warning("config: unknown key %s.%s ignored", section, key)
                continue
            setattr(target, key, value)
    if cfg.meetings.grace_s == 20:  # the old default, written into every saved config: now 10 (dictado-mtc)
        cfg.meetings.grace_s = 10
    if isinstance(cfg.meetings.not_call_apps, list):  # an older 'msteams' reads as Settings' 'teams' (dictado-p49p.7)
        cfg.meetings.not_call_apps = app_list(cfg.meetings.not_call_apps)
    raw = cfg.meetings.no_voice_apps
    cfg.meetings.no_voice_apps = app_list(raw if isinstance(raw, list) else [raw] if isinstance(raw, str) else [])
    cfg.meetings.keep_audio_days = keep_days(cfg.meetings.keep_audio_days)
    cfg.meetings.keep_transcripts_days = keep_days(cfg.meetings.keep_transcripts_days)
    from . import hotkeys  # lone keys (KEYS) or combos like "ctrl+l"
    cfg.hotkey.key = hotkeys.normalize(cfg.hotkey.key)  # raises ValueError with the reason
    return cfg


KEEP_MOST_DAYS = 36500  # a hundred years; more than this is a typo


def keep_days(value) -> int:
    """A keep time in whole days (dictado-8db4); anything that isn't one (text, true, a decimal, a negative or a huge
    number) reads as 0, forever: a slip in the settings file must never delete anything."""
    return value if type(value) is int and 0 < value <= KEEP_MOST_DAYS else 0


def word_list(raw, lower: bool = False, most: int = 40, longest: int = 60) -> list[str]:
    """A Never record list (dictado-p49p.3): trimmed, no blanks or repeats, capped. ValueError on a value that isn't
    a list. Settings' Save and the Never for <App> button (dictado-p49p.5) both write it in this form."""
    if not isinstance(raw, list):
        raise ValueError("list")
    out: list[str] = []
    for x in raw:
        w = " ".join(str(x or "").split())[:longest]
        w = w.lower() if lower else w
        if w and w.lower() not in (o.lower() for o in out):
            out.append(w)
    return out[:most]


# dictado-p49p.7: one name per app on the never-record list. The readers name Teams 'msteams' (Mac, Windows),
# 'ms-teams' (Windows' new Teams) or 'teams' (Linux); Settings lists 'teams'.
APP_ALIASES = {"msteams": "teams", "ms-teams": "teams", "microsoftteams": "teams"}


def standard_app(name) -> str:
    """An app's one name on the never-record list: lower case, single spaces, an alias as its standard name."""
    n = " ".join(str(name or "").split()).lower()
    for alias, std in APP_ALIASES.items():
        if n == alias or n.startswith(alias):
            return std
    return n


def app_list(raw) -> list[str]:
    """[meetings] not_call_apps in the form Settings, the Never for <App> button and config.load all keep: a
    word_list of standard names (ValueError on a value that isn't a list)."""
    return word_list([standard_app(x) for x in raw] if isinstance(raw, list) else raw, lower=True)


def add_never_app(path: Path, app: str) -> list[str] | None:
    """dictado-p49p.5: put one app on [meetings] not_call_apps in the config file at `path` (the list Settings >
    Meetings > Never record shows), lower case and once; an app the list already matches (as the detector matches
    it) or a blank adds nothing. Returns the list as saved, or None when the file couldn't be read or written
    (logged, never raised: a button press must not crash the app)."""
    from . import detect, tomlw
    try:
        cfg = load(path)
        apps = app_list(list(cfg.meetings.not_call_apps))
        name = standard_app(app)
        if name and not detect.is_never(name, apps):
            apps = app_list(apps + [name])
        if apps != cfg.meetings.not_call_apps:
            cfg.meetings.not_call_apps = apps
            tomlw.save(cfg, Path(path))
        return apps
    except Exception:
        log.exception("never-record list not saved")
        return None
