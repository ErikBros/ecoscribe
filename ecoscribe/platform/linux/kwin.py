"""Which window is in front, and the window list, on KDE Plasma (dictado-dbae.4).

Wayland tells no app which window has focus. KWin does, to its own scripts: Ecoscribe loads a small KWin script
(per user, over D-Bus, nothing installed in the system) that sends the active window and the list of windows to
Ecoscribe's own D-Bus name whenever they change. Ecoscribe keeps the latest of each; reading them costs nothing at
paste time. Each window is a dict: id (KWin's uuid), app (the .desktop name, e.g. org.kde.konsole), cls (the
window class), pid, title, full (full screen), normal (an ordinary app window).

Nothing is kept on disk and nothing leaves the computer. On another desktop (GNOME, Sway) there is no KWin: the
bridge says unavailable and callers act as on a PC where the active app can't be read.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)
IFACE = "org.ecoscribe.Bridge"
PLUGIN = "ecoscribe-bridge"  # + the bridge's own D-Bus name: each process loads and unloads only its own script


def plugin_name(service: str) -> str:
    """The KWin script's name for one bridge (dictado-dbae.21): a second Ecoscribe process (a tool, a test) loading
    the same name used to unload the running app's script and cut off its window reports."""
    return f"{PLUGIN}-{service.rsplit('.', 1)[-1]}"

SCRIPT = r"""
const SVC = "%SERVICE%";
function info(w) {
    if (!w) return null;
    return {id: String(w.internalId), app: String(w.desktopFileName || ""), cls: String(w.resourceClass || ""),
            pid: w.pid || 0, title: String(w.caption || ""), full: !!w.fullScreen, normal: !!w.normalWindow};
}
function active() {
    callDBus(SVC, "/", "org.ecoscribe.Bridge", "Active", JSON.stringify(info(workspace.activeWindow)));
}
function list() {
    const out = [];
    for (const w of workspace.windowList()) {
        const i = info(w);
        if (i && (i.normal || i.full)) out.push(i);
    }
    callDBus(SVC, "/", "org.ecoscribe.Bridge", "Windows", JSON.stringify(out));
}
function watch(w) {
    w.captionChanged.connect(function () { list(); if (w === workspace.activeWindow) active(); });
    w.fullScreenChanged.connect(function () { list(); active(); });
}
workspace.windowActivated.connect(active);
workspace.windowAdded.connect(function (w) { watch(w); list(); });
workspace.windowRemoved.connect(function () { list(); });
for (const w of workspace.windowList()) watch(w);
active();
list();
"""


def window_id(uuid: str) -> int:
    """A stable int for a KWin window uuid (DeliveryResult.window, compared by "scratch that")."""
    import zlib
    return zlib.crc32(uuid.encode()) if uuid else 0


def app_name(w: dict | None) -> str:
    """'konsole' for org.kde.konsole, 'firefox', 'slack': the last part of the .desktop name, else the window class,
    lowercase (how app_styles and coach name apps)."""
    if not w:
        return ""
    name = (w.get("app") or w.get("cls") or "").strip().lower()
    if name.endswith(".desktop"):
        name = name[:-8]
    return name.rsplit(".", 1)[-1] if "." in name else name


class Bridge(threading.Thread):
    """The receiving end: owns a D-Bus name, loads the KWin script, keeps the latest active window and list."""

    def __init__(self, service: str | None = None, script_dir: Path | None = None):
        super().__init__(name="ecoscribe-kwin", daemon=True)
        self.service = service or f"org.ecoscribe.Bridge.p{os.getpid()}"
        self.plugin = plugin_name(self.service)
        self.script_dir = script_dir
        self.active: dict | None = None
        self.active_at = 0.0
        self.windows: list[dict] = []
        self.updated = 0.0
        self.ok = False
        self.reason = ""
        self.ready = threading.Event()
        self._conn = None  # receives the script's calls
        self._ctl = None  # talks to KWin: a reply awaited here would drop a call arriving meanwhile
        self._stop = False

    # --- what the script sends ---
    def on_call(self, member: str, body) -> None:
        try:
            data = json.loads(body[0]) if body else None
        except (ValueError, TypeError):
            return
        if member == "Active":
            new = data if isinstance(data, dict) else None
            if (new or {}).get("id") != (self.active or {}).get("id"):
                self.active_at = time.monotonic()  # when this window came to the front (atspi focus check)
            self.active = new
        elif member == "Windows" and isinstance(data, list):
            self.windows = [w for w in data if isinstance(w, dict)]
        else:
            return
        self.updated = time.monotonic()

    # --- D-Bus ---
    def _kwin(self, path: str, iface: str, method: str, sig: str = "", body=()):
        from jeepney import DBusAddress, new_method_call
        addr = DBusAddress(path, bus_name="org.kde.KWin", interface=iface)
        return self._ctl.send_and_get_reply(new_method_call(addr, method, sig, tuple(body)), timeout=5)

    def _load(self) -> None:
        from ..linux.sysutil import run_dir
        d = self.script_dir or run_dir()
        path = Path(d) / f"{self.plugin}.js"
        path.write_text(SCRIPT.replace("%SERVICE%", self.service), encoding="utf-8")
        scripting = "org.kde.kwin.Scripting"
        if self._kwin("/Scripting", scripting, "isScriptLoaded", "s", (self.plugin,)).body[0]:
            self._kwin("/Scripting", scripting, "unloadScript", "s", (self.plugin,))  # this name's earlier load
        sid = self._kwin("/Scripting", scripting, "loadScript", "ss", (str(path), self.plugin)).body[0]
        if sid < 0:
            raise RuntimeError("KWin refused the script")
        for obj in (f"/Scripting/Script{sid}", f"/{sid}"):  # Plasma 6, Plasma 5
            try:
                self._kwin(obj, "org.kde.kwin.Script", "run")
                return
            except Exception:
                continue
        self._kwin("/Scripting", scripting, "start")

    def run(self) -> None:
        try:
            from jeepney import HeaderFields, MessageType, new_method_return
            from jeepney.bus_messages import message_bus
            from jeepney.io.blocking import open_dbus_connection
            self._conn = open_dbus_connection(bus="SESSION")
            self._ctl = open_dbus_connection(bus="SESSION")
            if self._conn.send_and_get_reply(message_bus.RequestName(self.service, 4)).body[0] != 1:
                raise RuntimeError(f"D-Bus name {self.service} taken")
            self._load()
            self.ok = True
        except Exception as e:
            self.reason = f"KWin not reachable: {e}"
            log.info("active window unknown on this desktop (%s)", e)
            self.ready.set()
            return
        log.info("KWin bridge up as %s", self.service)
        self.ready.set()
        while not self._stop:
            try:
                msg = self._conn.receive(timeout=1.0)
            except TimeoutError:
                continue
            except Exception:
                if not self._stop:
                    log.exception("KWin bridge connection lost")
                break
            h = msg.header
            if h.message_type == MessageType.method_call and h.fields.get(HeaderFields.interface) == IFACE:
                self.on_call(h.fields.get(HeaderFields.member), msg.body)
                try:
                    self._conn.send(new_method_return(msg))
                except Exception:
                    pass
        self.ok = False

    def stop(self) -> None:
        self._stop = True
        try:
            if self._ctl is not None:
                self._kwin("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", (self.plugin,))
        except Exception:
            pass


_bridge: Bridge | None = None
_lock = threading.Lock()


def bridge(wait_s: float = 2.0) -> Bridge:
    """The one bridge of this process, started on first use (the first call waits up to wait_s for the first
    report)."""
    global _bridge
    with _lock:
        if _bridge is None:
            _bridge = Bridge()
            _bridge.start()
            _bridge.ready.wait(wait_s)
            end = time.monotonic() + wait_s
            while _bridge.ok and not _bridge.updated and time.monotonic() < end:
                time.sleep(0.02)
    return _bridge


def active_window() -> dict | None:
    try:
        return bridge().active
    except Exception:
        log.exception("active window")
        return None


def window_list() -> list[dict]:
    try:
        return list(bridge().windows)
    except Exception:
        log.exception("window list")
        return []
