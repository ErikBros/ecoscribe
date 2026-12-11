"""Inside windows on Linux through AT-SPI (dictado-dbae.16): is the cursor in a text box, and the texts of the window
you dictate into (names on screen).

AT-SPI is the desktop's accessibility bus. Apps only fill it in fully while accessibility is on, and that slows some of
them (browsers and Electron apps build a tree of every page), so Ecoscribe reads it only when Settings turns
"Read inside windows" on ([text] read_inside_windows, off by default). Then it switches accessibility on, follows focus
changes in a thread of its own (one D-Bus signal per change: nothing is polled) and, at the paste, asks the focused
element for its role and state. Texts are read from the front app's tree at the tap, within a node and time budget.
When it stops, accessibility goes back to how it was. Nothing is stored and nothing leaves the computer.

D-Bus through jeepney (pure Python, already used for KWin): no PyGObject in the app.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

REGISTRY = "org.a11y.atspi.Registry"
ROOT = "/org/a11y/atspi/accessible/root"
ACCESSIBLE = "org.a11y.atspi.Accessible"
FOCUS_EVENT = "object:state-changed:focused"
STATE_EDITABLE = 7  # AtspiStateType
STATE_FOCUSED = 12
MAX_NODES, MAX_S = 400, 0.4  # the texts budget at the tap

_reader: "Reader | None" = None
_lock = threading.Lock()


def has_state(states, bit: int) -> bool:
    """AT-SPI's GetState: two uint32 words, bit n of the 64."""
    words = list(states or [])
    return len(words) > bit // 32 and bool(words[bit // 32] & (1 << (bit % 32)))


class Reader(threading.Thread):
    """Follows focus changes on the accessibility bus; reads the focused element and the front app's texts."""

    def __init__(self, enable: bool = True, marker: Path | None = None):
        super().__init__(name="ecoscribe-atspi", daemon=True)
        self.enable = enable
        self.marker = marker  # "Ecoscribe switched accessibility on": a restart that skipped stop() still undoes it
        self.focus: tuple[str, str, float] | None = None  # (bus name, object path, monotonic time)
        self.ok = False
        self.ready = threading.Event()
        self._was_enabled: bool | None = None
        self._session = self._listen = self._ask = None
        self._ask_lock = threading.Lock()
        self._stop = False

    # --- D-Bus helpers ---
    def _call(self, conn, dest, path, iface, method, sig="", body=()):
        from jeepney import DBusAddress, new_method_call
        msg = new_method_call(DBusAddress(path, bus_name=dest, interface=iface), method, sig, tuple(body))
        reply = conn.send_and_get_reply(msg, timeout=1)
        if reply.header.message_type.name == "error":
            raise RuntimeError(f"{method}: {reply.body}")
        return reply.body

    def ask(self, dest, path, iface, method, sig="", body=()):
        with self._ask_lock:
            return self._call(self._ask, dest, path, iface, method, sig, body)

    def prop(self, dest, path, iface, name):
        return self.ask(dest, path, "org.freedesktop.DBus.Properties", "Get", "ss", (iface, name))[0][1]

    def _status(self, value: bool | None = None):
        args = ("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties")
        if value is None:
            return bool(self._call(self._session, *args, "Get", "ss", ("org.a11y.Status", "IsEnabled"))[0][1])
        self._call(self._session, *args, "Set", "ssv", ("org.a11y.Status", "IsEnabled", ("b", bool(value))))

    def _switch_on(self) -> None:
        """Accessibility on; it counts as ours (switched back at stop) when it was off, or when the marker says an
        earlier run of Ecoscribe switched it on."""
        on = self._status()
        self._was_enabled = on and not (self.marker is not None and self.marker.exists())
        if not on:
            self._status(True)
        if not self._was_enabled and self.marker is not None:
            _touch(self.marker)

    # --- the thread ---
    def run(self) -> None:
        try:
            from jeepney.bus_messages import MatchRule, message_bus
            from jeepney.io.blocking import open_dbus_connection
            self._session = open_dbus_connection(bus="SESSION")
            if self.enable:
                self._switch_on()
            addr = self._call(self._session, "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress")[0]
            self._listen = open_dbus_connection(bus=addr)
            self._ask = open_dbus_connection(bus=addr)
            rule = MatchRule(type="signal", interface="org.a11y.atspi.Event.Object", member="StateChanged")
            self._listen.send_and_get_reply(message_bus.AddMatch(rule), timeout=2)
            self._call(self._listen, REGISTRY, "/org/a11y/atspi/registry", REGISTRY, "RegisterEvent", "sass",
                       (FOCUS_EVENT, [], ""))
            self.ok = True
        except Exception as e:
            log.info("reading inside windows unavailable (%s)", e)
            self.ready.set()
            return
        log.info("reading inside windows: on")
        self.ready.set()
        while not self._stop:
            try:
                msg = self._listen.receive(timeout=1.0)
            except TimeoutError:
                continue
            except Exception:
                if not self._stop:
                    log.exception("accessibility bus lost")
                break
            self.on_signal(msg)
        self.ok = False

    def on_signal(self, msg) -> None:
        from jeepney import HeaderFields, MessageType
        h = msg.header
        if h.message_type != MessageType.signal or h.fields.get(HeaderFields.member) != "StateChanged":
            return
        body = msg.body or ()
        if len(body) >= 2 and body[0] == "focused" and body[1] == 1:
            self.focus = (h.fields.get(HeaderFields.sender), h.fields.get(HeaderFields.path), time.monotonic())

    def stop(self) -> None:
        self._stop = True
        try:
            if self.enable and self._was_enabled is False and self._session is not None:
                self._status(False)
                if self.marker is not None:
                    self.marker.unlink(missing_ok=True)
        except Exception:
            log.debug("accessibility not switched back", exc_info=True)

    # --- reads ---
    def pid_of(self, bus_name: str) -> int:
        return int(self.ask("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                            "GetConnectionUnixProcessID", "s", (bus_name,))[0])

    def focused(self) -> dict | None:
        """The element with the keyboard focus: role name, editable, focused still, its app's pid, when it got focus."""
        if not self.ok or not self.focus:
            return None
        bus, path, at = self.focus
        try:
            states = self.ask(bus, path, ACCESSIBLE, "GetState")[0]
            role = self.ask(bus, path, ACCESSIBLE, "GetRoleName")[0]
            try:
                pid = self.pid_of(bus)
            except Exception:
                pid = 0
        except Exception:
            return None  # gone (window closed)
        return {"role": str(role), "editable": has_state(states, STATE_EDITABLE),
                "focused": has_state(states, STATE_FOCUSED), "pid": pid, "at": at}

    def app_for(self, pid: int):
        for bus, _path in self.ask(REGISTRY, ROOT, ACCESSIBLE, "GetChildren")[0]:
            try:
                if self.pid_of(bus) == pid:
                    return bus
            except Exception:
                continue
        return None

    def texts(self, pid: int, max_nodes: int = MAX_NODES, max_s: float = MAX_S, since: float | None = None) -> list[str]:
        """Names in the front app's tree, breadth first, within the budget. The app is the one with the window's pid;
        a sandboxed app answers through a D-Bus proxy with another pid, so failing that, the app whose element took
        the focus after `since` (when the window came to the front)."""
        if not self.ok:
            return []
        end = time.monotonic() + max_s
        try:
            bus = self.app_for(pid) if pid else None
        except Exception:
            bus = None
        if not bus and since is not None and self.focus and self.focus[2] >= since:
            bus = self.focus[0]
        if not bus:
            return []
        out, queue, seen = [], [ROOT], 0
        while queue and seen < max_nodes and time.monotonic() < end:
            path = queue.pop(0)
            seen += 1
            try:
                name = self.prop(bus, path, ACCESSIBLE, "Name")
                if name and str(name).strip():
                    out.append(str(name).strip())
                queue.extend(p for b, p in self.ask(bus, path, ACCESSIBLE, "GetChildren")[0] if b == bus)
            except Exception:
                continue
        return out


def reader() -> Reader | None:
    return _reader


def start(enable: bool = True, wait_s: float = 2.0, marker: Path | None = None) -> Reader:
    """The one reader of this process (Settings "Read inside windows" on)."""
    global _reader
    with _lock:
        if _reader is None or not _reader.is_alive():
            _reader = Reader(enable, marker)
            _reader.start()
            _reader.ready.wait(wait_s)
        return _reader


def stop() -> None:
    global _reader
    with _lock:
        if _reader is not None:
            _reader.stop()
            _reader = None


def _touch(marker: Path) -> None:
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("")
    except OSError:
        log.debug("accessibility marker not written", exc_info=True)


def release(marker: Path, set_status=None) -> bool:
    """The switch is off: accessibility back off if an earlier run of Ecoscribe switched it on (a Settings save
    restarts the app without its exit steps). True when it was switched back."""
    if not marker.exists():
        return False
    try:
        if set_status is None:
            from jeepney import DBusAddress, new_method_call
            from jeepney.io.blocking import open_dbus_connection
            conn = open_dbus_connection(bus="SESSION")
            try:
                msg = new_method_call(DBusAddress("/org/a11y/bus", bus_name="org.a11y.Bus",
                                                  interface="org.freedesktop.DBus.Properties"),
                                      "Set", "ssv", ("org.a11y.Status", "IsEnabled", ("b", False)))
                conn.send_and_get_reply(msg, timeout=1)
            finally:
                conn.close()
        else:
            set_status(False)
    except Exception:
        log.info("accessibility not switched back off", exc_info=True)
        return False
    marker.unlink(missing_ok=True)
    log.info("reading inside windows: off, accessibility switched back off")
    return True
