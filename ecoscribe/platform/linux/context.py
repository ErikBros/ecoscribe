"""What Ecoscribe reads about the window you dictate into, on Linux (context.py's half, dictado-dbae.5).

The app and the title come from KWin (kwin.py), read at the paste, never stored. Names on screen use the titles of
the windows open now (a chat's or a mail's title carries the person's name); reading inside windows (AT-SPI) slows
the whole desktop, so it waits for a Settings switch of its own. The "no text box" check says unknown: the text is
pasted as before that check existed.
"""
from __future__ import annotations

from . import kwin


def foreground_title() -> str:
    w = kwin.active_window()
    return str(w.get("title") or "") if w else ""


def foreground_app() -> str:
    """A locale-independent name for the app in front: the .desktop name's last part (konsole, firefox, slack)."""
    return kwin.app_name(kwin.active_window())


def app_key(desktop_name: str) -> str:
    return kwin.app_name({"app": desktop_name})


def window_texts(max_windows: int = 30) -> list[str]:
    """The front window's title first, then the other windows' titles (names on screen, nothing kept)."""
    front = foreground_title()
    rest = [str(w.get("title") or "") for w in kwin.window_list()[:max_windows]]
    return [t for t in [front, *rest] if t]


def classify_focus(role: str | None, editable: bool | None, has_text: bool) -> str:
    """"text", "other" or "unknown" from an AT-SPI focus (role name, editable state, Text interface)."""
    if editable or has_text or role in ("entry", "text", "terminal", "paragraph", "document text", "password text"):
        return "text"
    if role in ("push button", "check box", "radio button", "list", "list item", "table", "tree", "menu item",
                "page tab", "desktop frame", "icon"):
        return "other"
    return "unknown"


def focus_kind() -> str:
    return "unknown"
