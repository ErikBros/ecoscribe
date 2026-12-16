"""Who uses the mic, browser window titles and running apps on Linux, for meeting detection (dictado-dbae.10;
the rules live in ecoscribe/detect.py).

The mic: PipeWire's capture streams (pactl list source-outputs), each with the process that opened it; a stream on
an output's monitor (a level meter, Ecoscribe's own system track) is not the mic. "Talking": the same app also has
a playback stream that isn't paused. Window titles come from KWin (kwin.py), the running apps from /proc.
Read-only: nothing here records, prompts or touches the desktop.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)
BROWSER_APPS = {"chrome", "chromium", "msedge", "firefox", "brave", "opera", "vivaldi", "zen", "librewolf"}
# Process names as Linux reports them -> the names detect.py knows.
ALIASES = {"google-chrome": "chrome", "chrome-sandbox": "chrome", "microsoft-edge": "msedge", "brave-browser": "brave",
           "firefox-esr": "firefox", "zen-bin": "zen", "teams-for-linux": "teams", "zoomwebviewhost": "zoom",
           "zoom.real": "zoom", "signal-desktop": "signal", "telegram-desktop": "telegram", "webcord": "discord",
           "vesktop": "discord", "whatsapp-for-linux": "whatsapp"}
OWN = {"ecoscribe", "pw-record"}  # our own system track is a monitor stream anyway; a stray recorder is not a call
_status = {"mic_api": "ok", "window_titles": "ok"}
_first_seen: dict[str, float] = {}


def app_name(binary: str) -> str:
    """'/opt/google/chrome/chrome' -> 'chrome'; 'Discord' -> 'discord'; 'firefox-bin' -> 'firefox'."""
    n = os.path.basename(str(binary or "")).strip().lower()
    for suffix in ("-bin", ".bin", ".exe"):
        if n.endswith(suffix):
            n = n[: -len(suffix)]
    return ALIASES.get(n, n)


def _pactl(what: str, run=subprocess.run) -> list[dict] | None:
    try:
        r = run(["pactl", "--format=json", "list", what], capture_output=True, text=True, timeout=3)
        return json.loads(r.stdout or "[]") if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def _stream_app(s: dict) -> str:
    p = s.get("properties") or {}
    return app_name(p.get("application.process.binary") or p.get("application.name") or "")


def read_consent(run=subprocess.run, clock=time.time) -> list:
    """detect.read_consent for Linux: one MicUse per app capturing a mic now (start = when we first saw it)."""
    from ...detect import MicUse
    outs, sources = _pactl("source-outputs", run), _pactl("sources", run)
    if outs is None:
        if _status["mic_api"] != "unavailable":
            log.warning("PipeWire's capture streams can't be read (pactl): no call can be detected")
        _status["mic_api"] = "unavailable"
        return []
    _status["mic_api"] = "ok"
    monitors = {s.get("index") for s in sources or [] if str(s.get("name", "")).endswith(".monitor")
                or (s.get("properties") or {}).get("device.class") == "monitor"}
    capturing = set()
    for s in outs:
        app = _stream_app(s)
        if not app or app in OWN or s.get("source") in monitors or s.get("corked"):
            continue
        capturing.add(app)
    playing = {_stream_app(s) for s in _pactl("sink-inputs", run) or [] if not s.get("corked")}
    now = clock()
    for gone in [a for a in _first_seen if a not in capturing]:
        del _first_seen[gone]
    return [MicUse(app=app, in_use=True, start=int(_first_seen.setdefault(app, now) * 1000), stop=0,
                   nonpackaged=False, talking=app in playing) for app in sorted(capturing)]


def running_apps(proc: str = "/proc") -> set[str]:
    apps = set()
    for d in Path(proc).iterdir():
        if d.name.isdigit():
            try:
                apps.add(app_name((d / "comm").read_text()))
            except OSError:
                continue
    return apps


def foreground_app() -> str:
    from . import kwin
    return app_name(kwin.app_name(kwin.active_window()))


def window_browser(w: dict) -> str | None:
    """The browser behind an installed web app's window (Chrome --app): its own .desktop name and class, not the
    browser's. The Flatpak names it com.google.Chrome.flextop.chrome-<site>-<profile>, a native Chrome
    chrome-<id>-<profile> with the class crx_<id>; Brave and Edge the same with their names (dictado-p49p.1)."""
    raw = (w.get("app") or "").strip().lower().removesuffix(".desktop")
    cls = (w.get("cls") or "").strip().lower()
    if ".flextop." in raw:
        raw = raw.split(".flextop.", 1)[1]
    elif cls.startswith("crx_") and not raw:
        return "chrome"
    for b in ("chrome", "chromium", "msedge", "brave", "vivaldi"):
        if raw.startswith(b + "-") and (raw.endswith("-default") or "-profile" in raw):
            return b
    return "chrome" if cls.startswith("crx_") else None


def window_titles() -> list[tuple[str, str]]:
    """(title, app) of the browsers' windows, from KWin (only they matter to the detector)."""
    from . import kwin
    b = kwin.bridge()
    if not b.ok:
        if _status["window_titles"] != "unavailable":
            log.warning("browser window titles unreadable (%s): a browser call counts only by its two-way audio",
                        b.reason or "no KWin")
        _status["window_titles"] = "unavailable"
        return []
    _status["window_titles"] = "ok"
    out = []
    for w in kwin.window_list():
        app = window_browser(w) or app_name(kwin.app_name(w))
        if app in BROWSER_APPS and w.get("title"):
            out.append((str(w["title"]), app))
    return out


def health() -> dict[str, str]:
    """What the last reads could see: mic_api ok|unavailable, window_titles ok|unavailable."""
    return dict(_status)
