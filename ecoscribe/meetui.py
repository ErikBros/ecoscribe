"""What the pill, the tray and the meeting prompt show, as plain logic (ui.py draws it).

Dictation always wins the pill: dictating over a meeting shows Dictando, then the
pill goes back to "Taking notes 12:04" with the latest live line. The tray is red
while a meeting records. The prompt near the pill asks at a call start, at a long
silence ("Did the meeting end?") and says when a transcript is ready.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from . import sessions

PROMPT_S = 60.0
START_PROMPT_S = 10.0  # "Are you in a meeting?" counts down on its Not now button (t0u.21)
QUESTIONS = ("start", "end?")  # prompts that need an answer; done/failed are just notes
DONE_S = 15.0
APP_NAMES = {"msteams": "Teams", "ms-teams": "Teams", "teams": "Teams", "slack": "Slack", "zoom": "Zoom",
             "discord": "Discord", "signal": "Signal", "telegram": "Telegram", "webex": "Webex",
             "whatsapp": "WhatsApp", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox",
             "brave": "Brave", "opera": "Opera"}
# Meeting / file language choices: the meeting languages (dictado-f9wr), refilled from the config at start (use_langs).
LANGS: list[tuple[str, str]] = []


def set_langs(extra, dictation=None, meeting: str = "") -> list[tuple[str, str]]:
    """With `dictation`, only the user's own languages (dictado-607); without, every available one."""
    from .languages import available, meeting_options, user_langs
    LANGS[:] = meeting_options(available(extra) if dictation is None else user_langs(dictation, extra, meeting))
    return LANGS


def use_langs(cfg) -> list[tuple[str, str]]:
    """The one meeting list of this config (languages.meeting_langs)."""
    from .languages import meeting_langs, meeting_options
    LANGS[:] = meeting_options(meeting_langs(cfg))
    return LANGS


def lang_label(code: str | None) -> str:
    """A language as the prompt's chip says it, also one that isn't in the list."""
    from .languages import name
    return dict(LANGS).get(code or "") or name(code)


set_langs([])


def app_name(app: str | None) -> str:
    if not app:
        return "a call"
    for k, v in APP_NAMES.items():
        if app == k or app.startswith(k):
            return v
    return app.capitalize()


def _browser(app: str) -> bool:
    """A browser on any OS the detector knows: its calls are told apart by window titles, never by the app."""
    from . import detect
    return app in detect.BROWSERS or app in detect.ANY_BROWSER


def never_label(app: str | None) -> str | None:
    """dictado-p49p.5: "Never for Signal", the button that puts a call's app on the never-record list ([meetings]
    not_call_apps). None for an unknown app or a browser: blocking Chrome would block every browser meeting (the
    Settings title words cover those)."""
    if not app or _browser(app):
        return None
    return f"Never for {app_name(app)}"


def _elapsed(started: str | None, now: float) -> str:
    try:
        secs = max(0, int(now - datetime.fromisoformat(started).timestamp()))
    except (TypeError, ValueError):
        secs = 0
    h, rest = divmod(secs, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


NO_MIC, NO_MIC_LINE = "No mic", "Only the others are recorded. Trying your mic again."


def meeting_view(state: dict, now: float, line: str | None, width: int = 44, mic_off: bool = False) -> dict | None:
    """The meeting layer of the pill, or None when no meeting runs. mic_off: the meeting records without the
    user's mic, and the pill says so instead of the live line (dictado-swgc)."""
    m = (state or {}).get("meeting")
    if not m:
        return None
    if m.get("status") in ("stopping", "finalizing"):
        return {"label": "Saving…", "short": "Saving…", "line": "", "busy": True}
    line = (line or "").strip()
    if len(line) > width:
        line = "…" + line[-(width - 1):].lstrip()
    t = _elapsed(m.get("started"), now)
    view = {"label": f"Taking notes {t}", "short": t, "line": line, "busy": False}
    if mic_off:
        view.update(label=f"{NO_MIC} · {t}", line=NO_MIC_LINE, nomic=NO_MIC)
    if never := never_label(m.get("app")):  # dictado-p49p.5: the open chip's button, while a known app's call records
        view["never"] = never
    return view


HOVER_MARGIN = 8


def hovering(cursor, rect, margin: int = HOVER_MARGIN) -> bool:
    """Is the mouse over the pill? The meeting pill is a small chip (dot + timer) that opens to the
    live line while the mouse is on it (dictado-z4j). `rect` is the pill as drawn now: the open pill
    stays open while the mouse is anywhere on it, so it doesn't flicker at the chip's edge."""
    if not cursor or not rect:
        return False
    (x, y), (l, t, r, b) = cursor, rect
    return l - margin <= x <= r + margin and t - margin <= y <= b + margin


# The pill where the user put it (dictado-06i): dragging the meeting chip moves it, and the pill
# (chip and dictation pill alike) shows at that spot from then on. The spot is the pill's bottom
# centre on screen, kept in pill.json; a double-click on the chip puts it back at the bottom centre.
DRAG_START = 4  # px the mouse moves with the button down before a press is a drag
DOUBLE_S = 0.4  # two clicks this close are a double-click


def load_spot(path) -> tuple[int, int] | None:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return int(d["x"]), int(d["y"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_spot(path, spot: tuple[int, int] | None) -> None:
    """None: back to the bottom centre (the file says so, rather than being deleted)."""
    try:
        Path(path).write_text(json.dumps({"x": spot[0], "y": spot[1]} if spot else {}), encoding="utf-8")
    except OSError:
        pass


def fit_spot(spot, size, work) -> tuple[int, int]:
    """The bottom centre `spot` moved just enough that a pill of `size` sits wholly inside `work`
    (left, top, right, bottom): a pill dragged off the edge, or grown by its live line, stays on screen."""
    (x, y), (w, h), (l, t, r, b) = spot, size, work
    x = min(max(x, l + w // 2), r - (w - w // 2))
    y = min(max(y, t + h), b)
    return x, y


class Drag:
    """Mouse button and cursor, polled every tick, turned into what the pill does. step() answers
    ("move", spot) while the chip is dragged, ("drop", None) when it's let go, ("reset", None) on a
    double-click, else None. A press only counts when it starts on the chip."""

    def __init__(self):
        self.press = None  # (cursor, spot) at the press on the chip
        self.moving = False
        self._down = False
        self._click = -1.0  # when the last click (a press without a drag) ended

    @property
    def held(self) -> bool:
        return self.press is not None

    def cancel(self) -> None:
        """The press was a click on a button inside the pill (dictado-p49p.5): neither a drag nor half a double-click."""
        self.press, self.moving, self._click = None, False, -1.0

    def step(self, now: float, cursor, down: bool, over: bool, spot):
        pressed, released = down and not self._down, self._down and not down
        self._down = down
        if pressed:
            self.press, self.moving = ((cursor, spot), False) if over and cursor and spot else (None, False)
            return None
        if down and self.press:
            (cx, cy), (sx, sy) = self.press
            dx, dy = cursor[0] - cx, cursor[1] - cy
            if self.moving or max(abs(dx), abs(dy)) >= DRAG_START:
                self.moving = True
                return "move", (sx + dx, sy + dy)
            return None
        if released and self.press:
            self.press, moved = None, self.moving
            self.moving = False
            if moved:
                self._click = -1.0
                return "drop", None
            if self._click >= 0 and now - self._click <= DOUBLE_S:
                self._click = -1.0
                return "reset", None
            self._click = now
        return None


def pill_layer(dictation_mode: str, view: dict | None) -> str:
    """dictation | meeting | hidden. Dictation modes are Overlay.mode values."""
    if dictation_mode in ("recording", "busy"):
        return "dictation"
    return "meeting" if view else "hidden"


def tray_meeting_label(state: dict) -> str:
    m = (state or {}).get("meeting")
    if not m:
        return "Transcribe meeting now"
    return "Saving meeting…" if m.get("status") in ("stopping", "finalizing") else "Stop meeting"


def tray_recording(state: dict) -> bool:
    """True while a meeting records or saves: the tray shows Stop instead of the language submenu."""
    return bool((state or {}).get("meeting"))


def tray_lang_items(last_lang: str) -> list[tuple[str, str, bool]]:
    """(code, name, checked) for "Transcribe meeting now >": the last language used is ticked."""
    return [(c, n, c == last_lang) for c, n in LANGS]


def tray_state(dictation_state: str, state: dict) -> str:
    if dictation_state != "idle":
        return dictation_state
    m = (state or {}).get("meeting")
    if not m:
        return "idle"
    return "busy" if m.get("status") in ("stopping", "finalizing") else "recording"


def last_live_line(d, tail_bytes: int = 4096) -> str | None:
    """Text of the last complete line of live.jsonl, reading only the file's tail."""
    p = Path(d) / "live.jsonl"
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            chunk = f.read().decode("utf-8", "ignore")
    except OSError:
        return None
    for raw in reversed(chunk.splitlines()):
        try:
            return json.loads(raw).get("text")
        except ValueError:
            continue  # half-written or cut by the seek
    return None


class Tracker:
    """Notices sessions that leave the controller (meeting or job ended): done / failed. A speakers
    pass is not tracked: its session was already "ready" once, when its transcript ended (dictado-bvh)."""

    def __init__(self):
        self._seen: set[str] = set()

    def update(self, state: dict) -> list[tuple[str, str]]:
        now = set()
        if state.get("meeting"):
            now.add(state["meeting"]["dir"])
        if state.get("job") and state["job"].get("kind") != "speakers":
            now.add(state["job"]["dir"])
        out = []
        for d in sorted(self._seen - now):
            try:
                status = sessions.read_meta(d).get("status")
            except Exception:
                continue
            if status in ("done", "failed"):
                out.append((status, d))
        self._seen = now
        return out


class LangOffer:
    """dictado-9z99: the recording meeting's worker heard another of the user's languages (meta heard_lang):
    offer the switch once per meeting, and not when the meeting is already in that language."""

    def __init__(self):
        self._offered: set[str] = set()

    def update(self, state: dict) -> tuple[str, str] | None:
        """(meeting dir, language to offer) once; else None."""
        m = (state or {}).get("meeting")
        if not m or m.get("status", "recording") != "recording" or m["dir"] in self._offered:
            return None
        try:
            meta = sessions.read_meta(Path(m["dir"]))
        except Exception:
            return None
        heard = meta.get("heard_lang")
        if not heard or heard == meta.get("lang"):
            return None
        self._offered.add(m["dir"])
        return m["dir"], heard


def lang_label(code: str | None) -> str:
    from .languages import name
    return name(code) if code else ""


def placement(current, new) -> str:
    """How `new` meets the open prompt: show (nothing open, or a note), queue (a note behind a
    question: it must not hide a call prompt), displace (a question over a question)."""
    if current is None or current.kind not in QUESTIONS:
        return "show"
    return "displace" if new.kind in QUESTIONS else "queue"


def _which(d: str | None) -> str:
    """'Weekly planning · 23 min' for a done/failed note (app is the recording's folder there)."""
    try:
        m = sessions.read_meta(Path(d))
    except (OSError, TypeError, ValueError):
        return ""
    mins = round((m.get("duration_s") or 0) / 60)
    return " · ".join(x for x in (m.get("title") or "", f"{mins} min" if mins else "") if x)


def _meeting_lang(d: str | None) -> str | None:
    try:
        lang = sessions.read_meta(Path(d)).get("lang")
    except (OSError, TypeError, ValueError):
        return None
    return lang if lang and lang != "auto" and "," not in lang else None


class Prompt:
    """kind: start (a call began) | end? (long silence) | done | failed (a transcript ended) |
    summary (its summary is written) | todos (the week's to-dos are collected; app = how many) | nomic (dictation heard nothing twice) |
    cmdoff (the command-mode keys were pressed while it is off) |
    lang? (the call sounds like another of the user's languages; app = the meeting's folder, lang = that language)."""

    def __init__(self, kind: str, app: str | None, lang: str | None, opened_at: float):
        self.kind, self.app, self.lang, self.opened_at = kind, app, lang, opened_at
        if kind == "start":
            self.title, self.question = "Are you in a meeting? Take notes?", f"{app_name(app)} is using the mic. Language:"
            self.buttons = [("Take notes", "transcribir"), ("Not now", "ahora_no")]
            if never := never_label(app):  # dictado-p49p.5: a third button, the app on the never-record list
                self.buttons.append((never, "nunca"))
        elif kind == "end?":
            self.title, self.question = "Did the meeting end?", "Nothing has been heard for a while."
            self.buttons = [("Stop", "parar"), ("Keep going", "seguir")]
        elif kind == "nomic":  # two dictations in a row heard nothing (dictado-99x); app = the mic's name
            self.title, self.question = "Didn't hear you, twice", f"Nothing came through {app}. Wrong or muted mic?"
            self.buttons = [("Check the mic", "mic"), ("Close", "hide")]
        elif kind == "cmdoff":  # dictado-1b7: the keys say the user wants it; say where it is
            self.title = "Command mode is off"
            self.question = "Turn on Command mode in Settings to use it."
            self.buttons = [("Open Settings", "claude"), ("Close", "hide")]
        elif kind == "lang?":  # dictado-9z99
            now = _meeting_lang(app)
            self.title = f"Sounds like {lang_label(lang)}"
            self.question = (f"This call is set to {lang_label(now)}. " if now else "") + f"Switch the notes to {lang_label(lang)}?"
            self.buttons = [("Switch", "cambiar_idioma"), ("Keep", "hide")]
        elif kind == "done":
            self.title, self.question = "Transcript ready", _which(app)
            self.buttons = [("Open", "abrir"), ("Close", "hide")]
        elif kind == "summary":  # dictado-nl5: a personal call's summary is written (summary.Sweeper)
            self.title, self.question = "Summary ready", _which(app)
            self.buttons = [("Open", "abrir"), ("Close", "hide")]
        elif kind == "todos":  # dictado-xuu: Sunday evening, the week's own to-dos (todos.Collector)
            self.title, self.question = "Your to-dos for the week", app or ""
            self.buttons = [("Open", "todos"), ("Close", "hide")]
        else:
            self.title, self.question = "Transcription failed", _which(app)
            self.buttons = [("Open", "abrir"), ("Close", "hide")]

    @property
    def timeout_s(self) -> float:
        return START_PROMPT_S if self.kind == "start" else PROMPT_S if self.kind in ("end?", "lang?") else DONE_S

    @property
    def timeout_choice(self) -> str:
        """What no answer means: start = Not now, end? = Stop (the watcher stops it), the notes = Close."""
        return {"start": "ahora_no", "end?": "parar"}.get(self.kind, "hide")

    def countdown(self, now: float) -> int:
        """Whole seconds left before the box answers itself (every box shows it: the user wants to see it)."""
        return max(1, math.ceil(self.timeout_s - (now - self.opened_at)))

    def button_text(self, choice: str, now: float) -> str:
        """The label, with the countdown on the button the timeout presses: "Not now (7)", "Close (12)"."""
        label = dict((c, l) for l, c in self.buttons)[choice]
        return f"{label} ({self.countdown(now)})" if choice == self.timeout_choice else label

    def expired(self, now: float) -> str | None:
        """None while open; else what the timeout means (start: Not now; others: just hide)."""
        if now - self.opened_at < self.timeout_s:
            return None
        return "ahora_no" if self.kind == "start" else "hide"
