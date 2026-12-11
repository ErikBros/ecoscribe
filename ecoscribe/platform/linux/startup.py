"""Start at login on Linux: an XDG autostart file, ~/.config/autostart/ecoscribe.desktop (KDE, GNOME and the
others read it; no root, nothing in a read-only system image)."""
from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

NAME = "ecoscribe"
OLD_NAME = "dictado"  # the Dictado name never shipped on Linux; kept so the shared code reads the same


def _dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart"


def _file(name: str = NAME) -> Path:
    return _dir() / f"{name}.desktop"


def app_command(executable: str | None = None, frozen: bool | None = None) -> str | None:
    """The binary autostart should run; None when not running as the installed app. An install under
    app/<version>/ starts through the `current` link next to it, so an update never leaves a dead entry."""
    if not (getattr(sys, "frozen", False) if frozen is None else frozen):
        return None
    exe = Path(executable or sys.executable)
    current = exe.parent.parent / "current"
    if current.is_symlink() or current.is_dir():
        return str(current / exe.name)
    return str(exe)


def get(name: str = NAME) -> str | None:
    """The command in the autostart file, or None (no file, or Hidden=true: switched off in the system settings)."""
    try:
        lines = _file(name).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    vals = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    if vals.get("Hidden", "").strip().lower() == "true":
        return None
    cmd = vals.get("Exec", "").strip()
    if not cmd:
        return None
    try:
        return shlex.split(cmd)[0]
    except ValueError:
        return None


def is_enabled(name: str = NAME) -> bool:
    return get(name) is not None


def _exec_quote(arg: str) -> str:
    """Quoted for a .desktop Exec line (the spec's double quotes, with ", `, $ and \\ escaped)."""
    if not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    return '"' + "".join("\\" + c if c in '"`$\\' else c for c in arg) + '"'


def enable(command: str, name: str = NAME) -> None:
    f = _file(name)
    f.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Ecoscribe",
        "Comment=Dictation and meeting notes, on this computer",
        f"Exec={_exec_quote(command)}",
        "Icon=ecoscribe",
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
        "X-KDE-autostart-phase=2",
        "",
    ])
    tmp = f.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, f)


def disable(name: str = NAME) -> None:
    _file(name).unlink(missing_ok=True)
