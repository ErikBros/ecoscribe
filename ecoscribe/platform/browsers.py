"""Browsers never make a meeting's transcription wait (dictado-qha4, the owner's choice of 2026-12-08). Only a
full-screen app in front, or another non-browser process drawing hard on the graphics card, does. One list for
Windows and macOS: process names as each OS reports them, lower case, without .exe. The Mac's ioreg cuts names at
16 characters ("Google Chrome He"), so a name matches a whole entry or an entry followed by a space or a dot."""
from __future__ import annotations

BROWSERS = (
    "chrome", "google chrome",                 # Chrome and its helpers
    "msedge", "microsoft edge",                # Edge
    "msedgewebview2",                          # Edge WebView2: Ecoscribe's own window, and chat apps embed it
    "firefox",
    "safari", "com.apple.webkit",              # Safari's GPU process is com.apple.WebKit.GPU
    "brave", "brave browser",
    "arc", "browser helper",                   # Arc's helpers are called "Browser Helper"
    "opera",
)


def is_browser(name: str | None) -> bool:
    n = (name or "").strip().lower()
    if n.endswith(".exe"):
        n = n[:-4]
    return any(n == b or n.startswith(b + " ") or n.startswith(b + ".") for b in BROWSERS)


def is_ecoscribe(name: str | None) -> bool:
    """Ecoscribe's own programs never hold the graphics card against it: the app and the speaker add-on
    (EcoscribeSpeakers, cut to "EcoscribeSpeake" by Linux's /proc and to 16 characters by the Mac's ioreg). Before
    this, a speakers job counted its own add-on as another program and put itself off again and again (dictado-78f0)."""
    return (name or "").strip().lower().startswith("ecoscribe")
