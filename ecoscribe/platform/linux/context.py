"""What Ecoscribe reads about the window you dictate into, on Linux (context.py's half, dictado-dbae.5).

The app and the title come from KWin (kwin.py), read at the paste, never stored. Names on screen use the titles of
the windows open now (a chat's or a mail's title carries the person's name). With Settings "Read inside windows" on
(atspi.py, dictado-dbae.16) they also use the texts inside the front window, and the "no text box" check reads the
focused element's role; off (the default, accessibility slows some apps) that check says unknown and the text is
pasted as before it existed.
"""
from __future__ import annotations

from . import atspi, kwin


def foreground_title() -> str:
    w = kwin.active_window()
    return str(w.get("title") or "") if w else ""


def foreground_app() -> str:
    """A locale-independent name for the app in front: the .desktop name's last part (konsole, firefox, slack)."""
    return kwin.app_name(kwin.active_window())


def app_key(desktop_name: str) -> str:
    return kwin.app_name({"app": desktop_name})


def window_texts(max_windows: int = 30) -> list[str]:
    """The front window's title first, its texts inside when reading inside windows is on, then the other windows'
    titles (names on screen, nothing kept)."""
    front = foreground_title()
    inside = []
    r = atspi.reader()
    if r is not None and r.ok:
        b = kwin.bridge()
        w = b.active or {}
        try:
            inside = r.texts(int(w.get("pid") or 0), since=getattr(b, "active_at", None))
        except Exception:
            inside = []
    rest = [str(w.get("title") or "") for w in kwin.window_list()[:max_windows]]
    return [t for t in [front, *inside, *rest] if t]


def classify_focus(role: str | None, editable: bool | None, has_text: bool) -> str:
    """"text", "other" or "unknown" from an AT-SPI focus (role name, editable state, Text interface)."""
    if editable or has_text or role in ("entry", "text", "terminal", "paragraph", "document text", "password text"):
        return "text"
    if role in ("push button", "check box", "radio button", "list", "list item", "table", "tree", "menu item",
                "page tab", "desktop frame", "icon"):
        return "other"
    return "unknown"


def focus_kind() -> str:
    """"text", "other" or "unknown" for the element with the keyboard focus in the front window. Unknown unless reading
    inside windows is on, and unless that focus belongs to the front window: its app's pid is the window's, or (an
    app behind a sandbox's D-Bus proxy reports the proxy's pid) the focus moved after the window came to the front."""
    r = atspi.reader()
    if r is None or not r.ok:
        return "unknown"
    f = r.focused()
    if not f or not f["focused"]:
        return "unknown"
    b = kwin.bridge()
    w = b.active or {}
    if f["pid"] != int(w.get("pid") or -1) and f["at"] < getattr(b, "active_at", 0.0):
        return "unknown"
    return classify_focus(f["role"], f["editable"], False)
