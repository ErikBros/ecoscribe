"""Small desktop helpers on Linux: open a file or folder, show a file in the file manager, the system's dark mode,
the watchdog's give-up notice, the webview backend. Everything goes through the freedesktop standards (xdg-open,
FileManager1, the settings portal), so it works on KDE and GNOME alike."""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ... import private

log = logging.getLogger(__name__)

WEBVIEW_GUI = "qt"  # pywebview on QtWebEngine (PySide6), Chromium like WebView2 (decision 0007)
DEFAULT_MIC_LABEL = "System default"


def system_env(env=None, frozen: bool | None = None) -> dict:
    """The environment for a system program (dictado-1iks): the frozen app's LD_LIBRARY_PATH points at its own _internal, and
    a KDE program started with it (kde-open behind xdg-open, kreadconfig6, kdialog) fails on the bundled libstdc++
    and Qt. PyInstaller keeps the user's own value in LD_LIBRARY_PATH_ORIG."""
    e = dict(os.environ if env is None else env)
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    orig = e.pop("LD_LIBRARY_PATH_ORIG", None)
    if orig is not None:
        e["LD_LIBRARY_PATH"] = orig
    elif frozen:
        e.pop("LD_LIBRARY_PATH", None)
    return e


def startfile(path: str) -> None:
    """os.startfile on Windows: the default app for a file, the file manager for a folder."""
    subprocess.Popen(["xdg-open", str(path)], start_new_session=True, env=system_env(), umask=private.child_umask(),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reveal(path: str, run=subprocess.run, popen=None) -> None:
    """The file manager on the file's folder with the file selected (dictado-yq9): org.freedesktop.FileManager1
    (Dolphin, Nautilus), else the folder with xdg-open."""
    uri = Path(path).resolve().as_uri()
    try:
        r = run(["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                 "--object-path", "/org/freedesktop/FileManager1",
                 "--method", "org.freedesktop.FileManager1.ShowItems", f"['{_gvariant_str(uri)}']", ""],
                capture_output=True, env=system_env(), text=True, timeout=5)
        if r.returncode == 0:
            return
        log.info("FileManager1 not there (%s): opening the folder", (r.stderr or "").strip()[-200:])
    except Exception:
        log.info("FileManager1 call failed: opening the folder", exc_info=True)
    folder = str(Path(path).parent if Path(path).is_file() or not Path(path).exists() else path)
    (popen or subprocess.Popen)(["xdg-open", folder], start_new_session=True, env=system_env(),
                                umask=private.child_umask(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _gvariant_str(s: str) -> str:
    """A string safe inside GVariant text single quotes (a file URI is percent-encoded already)."""
    return s.replace("\\", "\\\\").replace("'", "\\'")


def gave_up_notice(text: str, path: str, title: str = "Ecoscribe", which=shutil.which, run=subprocess.run) -> None:
    """dictado-4w7f.8: the watchdog stopped restarting Ecoscribe. The file manager on the report for Claude, then one
    warning box until OK: kdialog (KDE), zenity (GNOME), else a desktop notification. The text goes in as an
    argument. Errors are logged, never raised."""
    try:
        reveal(path)
    except Exception:
        log.exception("report folder not opened")
    for cmd in (["kdialog", "--title", title, "--sorry", text], ["zenity", "--warning", "--title", title, "--text", text],
                ["notify-send", "-u", "critical", "-a", title, title, text]):
        if not which(cmd[0]):
            continue
        try:
            r = run(cmd, capture_output=True, env=system_env(), text=True)
            if r.returncode == 0:
                return
            log.error("give-up message: %s exit %s: %s", cmd[0], r.returncode, (r.stderr or "")[-300:])
        except Exception:
            log.exception("give-up message: %s failed", cmd[0])
    log.error("give-up message not shown: no kdialog, zenity or notify-send worked")


def app_identity(argv=sys.argv) -> None:
    """Name the window's Qt app before pywebview makes it: Wayland's app id and X11's WM_CLASS become "ecoscribe", so
    the task bar shows Ecoscribe with the icon from ecoscribe.desktop instead of "__main__.py"."""
    if argv:
        argv[0] = "ecoscribe"
    try:
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.setApplicationName("Ecoscribe")
        QGuiApplication.setDesktopFileName("ecoscribe")
    except Exception:
        log.debug("Qt app name not set", exc_info=True)


def input_names() -> list[str]:
    """Names Settings offers as mics: PipeWire's sources as the system settings name them (dictado-dbae.9)."""
    from .audio import input_names as names
    return names()


_SCHEME = re.compile(r"uint32\s+(\d)")


def system_dark(run=subprocess.run) -> bool:
    """dictado-u9h: the desktop prefers dark. The settings portal's org.freedesktop.appearance color-scheme
    (1 = prefer dark), else KDE's colour scheme name, else GTK's theme name."""
    try:
        out = run(["gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
                   "--object-path", "/org/freedesktop/portal/desktop",
                   "--method", "org.freedesktop.portal.Settings.ReadOne", "org.freedesktop.appearance", "color-scheme"],
                  capture_output=True, env=system_env(), text=True, timeout=2)
        m = _SCHEME.search(out.stdout or "")
        if out.returncode == 0 and m:
            return m.group(1) == "1"
    except Exception:
        pass
    try:
        out = run(["kreadconfig6", "--group", "General", "--key", "ColorScheme"], capture_output=True, env=system_env(), text=True, timeout=2)
        if out.returncode == 0 and out.stdout.strip():
            return "dark" in out.stdout.lower()
    except Exception:
        pass
    return "dark" in os.environ.get("GTK_THEME", "").lower()


RULE = "ecoscribe-title-bar"  # our one KWin window rule (kwinrulesrc group)
SCHEMES = {True: "BreezeDark", False: "BreezeLight"}


def _scheme_installed(name: str) -> bool:
    dirs = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share"),
            *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    return any((Path(d) / "color-schemes" / f"{name}.colors").is_file() for d in dirs if d)


def dark_title_bar(title: str, dark: bool, run=subprocess.run, system=None, installed=_scheme_installed) -> bool:
    """dictado-dbae.17: KWin draws the window's title bar in the desktop's colours. When Settings > Appearance picks
    the other look, a KWin window rule for Ecoscribe's window (class "ecoscribe", ordinary windows only) forces Breeze
    Dark or Breeze Light on it; when the pick matches the desktop the rule goes, so the title bar follows the desktop
    again. True when the title bar now follows `dark`. Off KDE (no kwriteconfig6) nothing happens."""
    if not shutil.which("kwriteconfig6"):
        return False
    follows = (system_dark() if system is None else system) == dark
    scheme = SCHEMES[bool(dark)]
    if not follows and not installed(scheme):
        return False
    rules = _rule_list(run)
    try:
        if follows:
            if RULE not in rules:
                return True
            for key in ("Description", "wmclass", "wmclassmatch", "types", "decocolor", "decocolorrule"):
                _kwrite(run, RULE, key, None)
            rules.remove(RULE)
        else:
            for key, value in (("Description", "Ecoscribe: the title bar follows its Light or Dark setting"),
                               ("wmclass", "ecoscribe"), ("wmclassmatch", "1"), ("types", "1"),
                               ("decocolor", scheme), ("decocolorrule", "2")):  # 1: exact class; 2: force
                _kwrite(run, RULE, key, value)
            if RULE not in rules:
                rules.append(RULE)
        _kwrite(run, "General", "rules", ",".join(rules) if rules else None)
        _kwrite(run, "General", "count", str(len(rules)))
        run(["dbus-send", "--session", "--type=method_call", "--dest=org.kde.KWin", "/KWin", "org.kde.KWin.reconfigure"],
            capture_output=True, env=system_env(), timeout=3)
        return True
    except Exception:
        log.debug("title bar rule not written", exc_info=True)
        return False


def _rule_list(run) -> list[str]:
    try:
        out = run(["kreadconfig6", "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
                  capture_output=True, env=system_env(), text=True, timeout=3).stdout
    except Exception:
        return []
    return [r for r in (out or "").strip().split(",") if r]


def _kwrite(run, group: str, key: str, value: str | None) -> None:
    cmd = ["kwriteconfig6", "--file", "kwinrulesrc", "--group", group, "--key", key]
    run(cmd + (["--delete"] if value is None else [value]), capture_output=True, env=system_env(), timeout=3, check=True)
