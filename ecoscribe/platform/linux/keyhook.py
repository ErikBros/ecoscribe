"""The dictation key on Linux: keyboards read through evdev (hook.py's HookThread for Linux, dictado-dbae.3).

Wayland gives no app a global key hook, so Ecoscribe reads the keyboards' event devices itself (the user is in the
`input` group: Setup says how). To swallow keys as on Windows (the Esc of the cancel while recording, dictation
key + L / R / E, a combo shortcut, the numpad Enter as the dictation key) a keyboard is grabbed exclusively and every
other event is passed on, unchanged, through a virtual twin of that keyboard (uinput). Mice, touchpads and pens are
only read, never grabbed: a click counts as "another key" for the tap rule, and pointer motion never goes through
Python.

Safety, because a grabbed keyboard depends on this code:
- Only the separate `--hook` process grabs (HookClient). It writes a heartbeat every second; the app kills a hook
  that stops beating (BEAT_STALE_S), and the kernel drops the grab and the virtual keyboard with the process. A wake
  from sleep starts the silence over: the monotonic clock goes on while the PC suspends and resumes (dictado-8poj).
- In the app's own process (the fallback when the hook process keeps dying) nothing is grabbed: keys are read only,
  so a frozen app never takes the keyboard with it.
- A keyboard is grabbed only when none of its keys is down, checked again just before the grab. The desktop counts
  a key's presses across all keyboards and acts only when that count goes 0 -> 1 and back to 0: a key it saw go down
  on the real keyboard but never come up (the release went to the grab) makes every later press of that key through
  the twin 1 -> 2 -> 1, so it never types again (dictado-dbae.18). Events stamped before the grab reached the desktop
  and are not passed on; a release of a key the grab never saw go down (held through the grab, or pressed in the
  gap) is repaired by letting go and putting that key down and up on the real keyboard, then grabbing again.
- Ecoscribe's own virtual devices ("Ecoscribe ...") are never grabbed; our paste keyboard is read only with
  accept_injected (the end-to-end tests).
"""
from __future__ import annotations

import logging
import os
import queue
import select
import struct
import threading
import time
from typing import Callable

from ...keystate import KeyState
from . import keymap

log = logging.getLogger(__name__)
VK_LANG = 0x4C  # L: dictation key + L picks the next dictation's language
VK_REPASTE = 0x52  # R: dictation key + R pastes the last dictation again
VK_EDIT = 0x45  # E: dictation key + E edits the selection (Command mode)
VK_ESCAPE = 0x1B
OWN_PREFIX = "Ecoscribe"  # every virtual device Ecoscribe makes starts with this
PASTE_KEYBOARD = "Ecoscribe keyboard"  # the paste keys' device (platform/linux/keys.py)
EV_SYN, EV_KEY, EV_REL, EV_LED = 0, 1, 2, 0x11
RESCAN_S = 2.0
BEAT_S = 1.0
_EVENT = struct.Struct("llHHi")  # struct input_event on 64-bit Linux


def node_id(path: str):
    """Which device a /dev/input node is: the kernel makes a new node (new inode, new change time) for a new device,
    even under a name an unplugged one had."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_ctime_ns, st.st_rdev)


def classify(name: str, keys: set[int], accept_injected: bool = False) -> str | None:
    """'keyboard' (grab), 'pointer' (read only), or None (not ours to read)."""
    if name.startswith(OWN_PREFIX):
        return "pointer" if accept_injected and name == PASTE_KEYBOARD else None  # read, never grab
    if keymap.BTN_LEFT in keys or keymap.BTN_TASK in keys:
        return "pointer"  # a mouse, even one that also says it has letter keys (receivers do)
    if {30, 44, 57, keymap.KEY_ENTER} <= keys:  # A, Z, Space, Enter: a typing keyboard
        return "keyboard"
    if any(keymap.is_mouse_button(k) for k in keys):
        return "pointer"
    return None


class HookThread(threading.Thread):
    def __init__(self, on_action: Callable[[str], None] | None, toggle_vk: int, max_tap_s: float,
                 accept_injected: bool = False, reinstall_s: float = 30.0,
                 swallow_cancel: Callable[[], bool] = lambda: False, combo=None, command_key: str = "e",
                 hold: bool = False, hold_s: float = 0.5, numpad_enter: bool = False, emit=None,
                 consume: bool = True, grab: bool = False, beat: bool = False):
        super().__init__(name="ecoscribe-hook", daemon=True)
        self.on_action = on_action
        self.toggle_vk = toggle_vk
        self.keys = KeyState(toggle_vk, max_tap_s, hold=hold, hold_s=hold_s)
        self.accept_injected = accept_injected
        self.reinstall_s = reinstall_s
        self.swallow_cancel = swallow_cancel
        self.combo = combo
        self.command_key = command_key
        from ...hotkeys import command_parts
        edit_vk, self.edit_combo = command_parts(command_key)
        self.action_keys = {VK_REPASTE: "repaste", **({edit_vk: "edit"} if edit_vk else {})}
        self.numpad_enter = numpad_enter
        self.grab = grab
        self.beat = beat
        self.ok = False  # at least one keyboard is read
        self.reason = ""  # why not, for the log and Setup
        self.ready = threading.Event()
        self.installs = 0
        self._toggle_down = False
        self._eat_esc_up = False
        self._lang_held = False
        self._action_held: set[int] = set()
        self._alias_down = False
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._emit = emit or self._q.put
        self._consume_events = consume
        self._consumer = threading.Thread(target=self._consume, name="ecoscribe-keys", daemon=True)
        self._running = True
        self._devs: dict[str, dict] = {}  # path -> {"dev", "kind", "ui" (the virtual twin when grabbed)}
        # path -> (node id, "denied" | "other"): devices turned down once are never opened again until their node
        # changes. Re-opening the 10-15 non-keyboard devices every RESCAN_S took ~0.2 s under load, and key
        # releases waited for it (dictado-dbae.22).
        self._rejected: dict[str, tuple] = {}

    # --- pure part: one key event in, swallow or not out (the same rules as Windows and the Mac) ---
    def lang_key(self, vk: int, down: bool, t: float) -> bool:
        if self.combo is not None or vk != VK_LANG or not (self._toggle_down or self._lang_held):
            return False
        if down and not self._lang_held:
            self._lang_held = True
            self._emit(("lang", vk, t))
        elif not down:
            self._lang_held = False
        return True

    def action_key(self, vk: int, down: bool, t: float) -> bool:
        if self.combo is not None or vk not in self.action_keys or not (self._toggle_down or vk in self._action_held):
            return False
        if down and vk not in self._action_held:
            self._action_held.add(vk)
            self._emit((self.action_keys[vk], vk, t))
        elif not down:
            self._action_held.discard(vk)
        return True

    def numpad_alias(self, code: int) -> bool:
        return (self.numpad_enter and code == keymap.KEY_KPENTER
                and (bool(self.toggle_vk) or self.combo is not None))

    def would_swallow(self, vk: int, down: bool) -> bool:
        if vk != VK_ESCAPE:
            return False
        if down:
            if self._toggle_down and self.swallow_cancel():
                self._eat_esc_up = True
                return True
            return False
        if self._eat_esc_up:
            self._eat_esc_up = False
            return True
        return False

    def mouse(self, t: float | None = None) -> None:
        self._emit(("mouse", 0, time.monotonic() if t is None else t))

    def handle(self, code: int, value: int, t: float | None = None) -> bool:
        """One EV_KEY event (value 1 down, 0 up, 2 auto-repeat). True: swallow it."""
        t = time.monotonic() if t is None else t
        down = value != 0
        if self.numpad_alias(code):
            self._alias_down = down
            if self.combo is not None:
                if value == 1:
                    self._emit(("combo", self.toggle_vk, t))
                return True
            self._toggle_down = down
            self._emit(("down" if down else "up", self.toggle_vk, t))
            return True
        vk = keymap.to_vk(code)
        if self.edit_combo is not None:
            fire, eat = self.edit_combo.key(vk, down)
            if fire:
                self._emit(("edit", vk, t))
            if eat:
                self._emit(("down" if down else "up", vk, t))
                return True
        if self.combo is not None:
            fire, eat = self.combo.key(vk, down)
            if fire:
                self._emit(("combo", vk, t))
            if eat:
                return True
        if vk == self.toggle_vk:
            self._toggle_down = down
        self._emit(("down" if down else "up", vk, t))
        if self.lang_key(vk, down, t) or self.action_key(vk, down, t):
            return True
        return self.would_swallow(vk, down)

    def reset(self) -> None:
        """A keyboard went away mid-press: nothing is held any more."""
        if self._toggle_down or self._alias_down:
            self._emit(("up", self.toggle_vk, time.monotonic()))
        self._toggle_down = self._alias_down = self._eat_esc_up = self._lang_held = False
        self._action_held.clear()

    # --- devices ---
    def _evdev(self):
        import evdev
        return evdev

    def scan(self) -> None:
        """Open new devices, drop gone ones. Keyboards are grabbed (hook process only) once no key is down."""
        evdev = self._evdev()
        try:
            paths = set(evdev.list_devices())
        except OSError:
            paths = set()
        for gone in [p for p in self._devs if p not in paths]:
            self._drop(gone)
        for gone in [p for p in self._rejected if p not in paths]:
            del self._rejected[gone]
        denied = 0
        for p in sorted(paths):
            entry = self._devs.get(p)
            if entry is None:
                node = node_id(p)
                seen = self._rejected.get(p)
                if seen is not None and seen[0] == node:
                    denied += seen[1] == "denied"
                    continue
                try:
                    dev = evdev.InputDevice(p)
                except PermissionError:
                    denied += 1
                    self._rejected[p] = (node, "denied")
                    continue
                except OSError:
                    continue
                kind = classify(dev.name or "", set(dev.capabilities().get(EV_KEY, [])), self.accept_injected)
                if kind is None:
                    dev.close()
                    self._rejected[p] = (node, "other")
                    continue
                entry = self._devs[p] = {"dev": dev, "kind": kind, "ui": None}
                log.info("reading %s %s (%s)", kind, dev.name, p)
            if entry["kind"] == "keyboard" and self.grab and entry["ui"] is None and not entry.get("no_grab"):
                self._try_grab(entry)
        keyboards = [e for e in self._devs.values() if e["kind"] == "keyboard"]
        self.ok = bool(keyboards)
        if not self.ok:
            self.reason = ("no permission to read the keyboard: join the input group" if denied
                           else "no keyboard found")

    def _try_grab(self, entry) -> None:
        dev = entry["dev"]
        try:
            if dev.active_keys():
                return  # a key is down: grab later, or it would stay down for the desktop
            from evdev import UInput
            ui = UInput.from_device(dev, name=f"{OWN_PREFIX} pass-through {dev.name}"[:79])
        except Exception as e:
            entry["no_grab"] = True
            log.warning("keyboard %s read only (no virtual keyboard: %s): keys are not swallowed", dev.name, e)
            return
        try:
            if dev.active_keys():  # pressed while the twin was made (that takes a moment): grab later
                ui.close()
                return
            grabbed_at = time.time()  # event times are CLOCK_REALTIME; older events reached the desktop already
            dev.grab()
        except OSError as e:
            ui.close()
            entry["no_grab"] = True
            log.warning("keyboard %s read only (grab: %s)", dev.name, e)
            return
        # No active_keys() from here on: asking the kernel which keys are down also drops the key events still
        # queued for this reader, and the release that shows a stuck key would go with them.
        entry["ui"] = ui
        entry["down"] = set()  # keys seen going down since the grab
        entry["grabbed_at"] = grabbed_at
        self.installs += 1
        log.info("keyboard %s grabbed, passed on through %s", dev.name, ui.name)

    def _release(self, entry, ui=None) -> None:
        """Ungrab and close the twin; the next scan grabs again (with the same checks)."""
        ui = ui or entry.get("ui")
        for closer in (entry["dev"].ungrab, lambda: ui and ui.close()):
            try:
                closer()
            except Exception:
                pass
        entry["ui"] = None
        entry.pop("down", None)
        entry.pop("grabbed_at", None)

    def _unstick(self, entry, code: int) -> None:
        """A key came up that the grab never saw go down: the desktop still counts it down on the real keyboard,
        and would drop that key from the twin for good. Let go, put it down and up on the real keyboard (the desktop
        ignores a second down and takes the up), and grab again at the next scan."""
        dev = entry["dev"]
        log.warning("keyboard %s: key %d was down for the desktop when grabbed; releasing it there", dev.name, code)
        self._release(entry)
        entry.setdefault("skip", []).extend([(code, 1), (code, 0)])  # our own reads of it: not the user's keys
        try:
            for value in (1, 0):
                dev.write(EV_KEY, code, value)
                dev.write(EV_SYN, 0, 0)
        except OSError as e:
            log.warning("could not release key %d on %s: %s", code, dev.name, e)

    def _drop(self, path: str) -> None:
        entry = self._devs.pop(path, None)
        if not entry:
            return
        if entry["kind"] == "keyboard":
            self.reset()
        for closer in (lambda: entry["ui"] and entry["ui"].close(), lambda: entry["dev"].ungrab() if entry["ui"] else None,
                       entry["dev"].close):
            try:
                closer()
            except Exception:
                pass
        log.info("stopped reading %s", path)

    def _pump(self, entry) -> None:
        dev = entry["dev"]
        for ev in dev.read():
            ui = entry["ui"]
            if ev.type == EV_KEY and entry.get("skip") and (ev.code, ev.value) == entry["skip"][0]:
                entry["skip"].pop(0)  # _unstick's own down and up
                continue
            if ui is not None and entry["kind"] == "keyboard" and ev.timestamp() <= entry["grabbed_at"]:
                if ev.type == EV_KEY:  # queued before the grab: the desktop has it; only our rules still see it
                    self.handle(ev.code, ev.value, time.monotonic())
                continue
            if ev.type == EV_KEY and ui is not None and entry["kind"] == "keyboard":
                down = entry["down"]
                if ev.value == 1:
                    down.add(ev.code)
                elif ev.code not in down:  # up (or repeat) of a key that went down before the grab
                    if ev.value == 0:
                        self.handle(ev.code, 0, time.monotonic())  # our rules saw it go down: let them see it up
                        self._unstick(entry, ev.code)
                    continue
                elif ev.value == 0:
                    down.discard(ev.code)
            if ev.type == EV_KEY:
                t = time.monotonic()  # the consumer compares with time.monotonic(), not the event clock
                if entry["kind"] == "pointer":
                    if ev.value == 1 and keymap.is_mouse_button(ev.code):
                        self.mouse(t)
                    elif entry["dev"].name == PASTE_KEYBOARD:
                        self.handle(ev.code, ev.value, t)
                    continue
                if self.handle(ev.code, ev.value, t) and ui is not None:
                    continue  # swallowed: the desktop never sees it
            if ui is not None:
                ui.write(ev.type, ev.code, ev.value)

    def _leds(self, entry) -> None:
        """The desktop sets Caps Lock's light on the virtual twin: show it on the real keyboard."""
        if entry["ui"] is None:  # let go of since the select (_release)
            return
        try:
            data = os.read(entry["ui"].fd, _EVENT.size * 16)
        except OSError:
            return
        for i in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
            _, _, typ, code, value = _EVENT.unpack_from(data, i)
            if typ == EV_LED:
                try:
                    entry["dev"].write(EV_LED, code, value)
                    entry["dev"].write(EV_SYN, 0, 0)
                except OSError:
                    pass

    def run(self) -> None:
        if self._consume_events:
            self._consumer.start()
        try:
            self._evdev()
        except ImportError as e:
            self.reason = f"evdev missing: {e}"
            log.error("key hook: %s", self.reason)
            self.ready.set()
            return
        self.scan()
        log.info("key hook up: %d device(s), keyboard=%s%s", len(self._devs), self.ok,
                 "" if self.ok else f" ({self.reason})")
        self.ready.set()
        next_scan = time.monotonic() + RESCAN_S
        next_beat = 0.0
        while self._running:
            now = time.monotonic()
            if self.beat and now >= next_beat:
                self._emit(("beat", 0, now))
                next_beat = now + BEAT_S
            if now >= next_scan:
                self.scan()
                next_scan = now + RESCAN_S
            fds = {}
            for p, e in self._devs.items():
                fds[e["dev"].fd] = (p, "dev")
                if e["ui"] is not None:
                    fds[e["ui"].fd] = (p, "ui")
            try:
                ready = select.select(list(fds), [], [], 0.5)[0] if fds else (time.sleep(0.5) or [])
            except (OSError, ValueError):
                ready = []
                self.scan()
            for fd in ready:
                p, what = fds[fd]
                entry = self._devs.get(p)
                if entry is None:
                    continue
                try:
                    if what == "dev":
                        self._pump(entry)
                    else:
                        self._leds(entry)
                except BlockingIOError:
                    pass
                except OSError:  # unplugged
                    self._drop(p)
                except Exception:
                    log.exception("key event handling failed")
        for p in list(self._devs):
            self._drop(p)
        self._q.put(None)

    def stop(self) -> None:
        self._running = False

    # --- consumer thread: state machine + callbacks (same as the Windows and Mac hooks) ---
    def _consume(self) -> None:
        while True:
            try:
                ev = self._q.get(timeout=0.05) if self.keys.hold else self._q.get()
            except queue.Empty:
                ev = ()
            if ev is None:
                return
            try:
                if ev:
                    if ev[0] == "beat":
                        continue
                    action = {"combo": "toggle", "lang": "lang", "repaste": "repaste", "edit": "edit"}.get(ev[0]) \
                        or self.keys.feed(*ev)
                    if action and self.on_action:
                        self.on_action(action)
                action = self.keys.tick(time.monotonic())
                if action and self.on_action:
                    self.on_action(action)
            except Exception:
                log.exception("key handling failed")


class HookClient(HookThread):
    """The keyboard grab in its own process (`Ecoscribe --hook`), like Windows' HookClient: a frozen app must never
    take the keyboard with it. Events come over the process's stdout ("down 163 1234.5678", "beat 0 ..."), the
    recording state goes to it over stdin ("rec 1|0"). A hook that stops beating for BEAT_STALE_S is killed and
    started again; if it keeps dying, keys are read in the app instead, without a grab."""

    MAX_RESPAWNS = 5
    BEAT_STALE_S = 3.0

    def __init__(self, *a, spawn=None, **kw):
        super().__init__(*a, **kw)
        self.spawn = spawn
        self.proc = None
        self.mode = "process"
        self._stopping = False
        from ...crash import sleep_clock  # here: only the app runs a HookClient; the --hook process stays light
        self.clock, self.sleep_clock = time.monotonic, sleep_clock()  # sleep_clock: counts sleep too (or None)
        self._seen: tuple[float, float] | None = None  # (clock, sleep_clock) at the watch's last look
        self._last_line = self.clock()

    def _hook_args(self) -> list[str]:
        a = ["--hook", str(self.toggle_vk), f"{self.keys.max_tap_s}", f"{self.reinstall_s}"]
        if self.accept_injected:
            a.append("--hook-injected")
        if self.combo is not None:
            a += ["--hook-combo", self.combo.spec]
        if self.numpad_enter:
            a.append("--hook-numenter")
        if self.command_key != "e":
            a += ["--hook-edit", self.command_key]
        return a

    def _push_state(self) -> None:
        last = None
        while not self._stopping:
            try:
                cur = bool(self.swallow_cancel())
                p = self.proc
                if p is not None and cur != last:
                    p.stdin.write(b"rec 1\n" if cur else b"rec 0\n")
                    p.stdin.flush()
                    last = cur
            except Exception:
                last = None
            time.sleep(0.03)

    def _watch(self) -> None:
        """Kill a hook process that stopped beating: it may hold the keyboard."""
        while not self._stopping:
            time.sleep(0.5)
            self._look()

    def _look(self) -> None:
        """One look of the watch. A stretch in which the PC slept (the sleep clock moved more than BEAT_STALE_S
        past the awake clock) is no silence: every process stood still and the monotonic clock still went on 6 to
        7 s while devices suspended and resumed, so the hook was killed at every wake (dictado-8poj)."""
        now = self.clock()
        if self.sleep_clock is not None:
            slept = self.sleep_clock()
            if self._seen is not None and (slept - self._seen[1]) - (now - self._seen[0]) > self.BEAT_STALE_S:
                log.info("woke from sleep (%.0f s asleep): the hook process's silence starts over",
                         (slept - self._seen[1]) - (now - self._seen[0]))
                self._last_line = now
            self._seen = (now, slept)
        p = self.proc
        if p is not None and p.poll() is None and now - self._last_line > self.BEAT_STALE_S:
            log.error("hook process pid=%s silent for %.0f s: killing it (it may hold the keyboard)",
                      getattr(p, "pid", None), now - self._last_line)
            try:
                p.kill()
            except Exception:
                pass
            self._last_line = self.clock()

    def line(self, raw: bytes) -> None:
        self._last_line = self.clock()
        parts = raw.split()
        if len(parts) == 3:
            try:
                ev = (parts[0].decode(), int(parts[1]), float(parts[2]))
            except ValueError:
                return
            if ev[0] != "beat":
                self._q.put(ev)
        elif parts[:1] == [b"ready"]:
            self.ok = parts[1:2] == [b"1"]
            self.reason = b" ".join(parts[2:]).decode(errors="replace")
            self.ready.set()
            log.info("key hook up (own process): keyboard=%s %s", self.ok, self.reason)

    def run(self) -> None:
        self._consumer.start()
        threading.Thread(target=self._push_state, name="ecoscribe-hookstate", daemon=True).start()
        threading.Thread(target=self._watch, name="ecoscribe-hookwatch", daemon=True).start()
        spawned = 0
        while not self._stopping:
            try:
                self.proc = self.spawn(self._hook_args())
            except Exception:
                log.exception("hook process did not start; keys are read in the app instead")
                break
            self._last_line = self.clock()
            spawned += 1
            log.info("hook process started pid=%s", getattr(self.proc, "pid", None))
            for raw in self.proc.stdout:
                self.line(raw)
            if self._stopping:
                break
            log.error("hook process ended (exit %s); restarting it", self.proc.poll())
            if spawned >= self.MAX_RESPAWNS:
                log.error("hook process keeps dying; keys are read in the app instead (no grab)")
                break
            time.sleep(0.2)
        if not self._stopping:
            self.mode = "inprocess"
            self.grab = False
            self.beat = False
            self._consume_events = False  # the consumer runs already
            HookThread.run(self)
        else:
            self._q.put(None)

    def stop(self) -> None:
        self._stopping = True
        p = self.proc
        if p is not None:
            try:
                p.stdin.close()
            except Exception:
                pass
            try:
                p.wait(timeout=2)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        if self.mode == "inprocess":
            HookThread.stop(self)


def spawn_hook_process(args: list[str]):
    import subprocess
    import sys
    frozen = getattr(sys, "frozen", False)
    argv = [sys.executable] if frozen else [sys.executable, "-m", "ecoscribe"]
    cwd = None if frozen else os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return subprocess.Popen(argv + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=cwd)


def hook_process_main(argv: list[str]) -> int:
    """`Ecoscribe --hook <vk> <max_tap_s> <reinstall_s> [--hook-injected] [--hook-combo SPEC] [--hook-numenter]
    [--hook-edit KEY]`: read (and grab) the keyboards; events as lines on stdout, "rec 1|0" on stdin. Ends when
    stdin closes (the app quit or died), so the grab never outlives the app."""
    import sys
    vk, max_tap, reinstall = int(argv[0]), float(argv[1]), float(argv[2])
    combo = None
    if "--hook-combo" in argv:
        from ...hotkeys import ComboMatcher
        combo = ComboMatcher(argv[argv.index("--hook-combo") + 1])
    state = {"rec": False}
    out_q: queue.SimpleQueue = queue.SimpleQueue()
    out = sys.stdout.buffer

    def os_exit(code):
        os._exit(code)

    def writer():
        while True:
            ev = out_q.get()
            try:
                if ev[0] == "ready":
                    out.write(ev[1])
                else:
                    out.write(f"{ev[0]} {ev[1]} {ev[2]:.4f}\n".encode())
                out.flush()
            except Exception:
                os_exit(0)

    def reader():
        for line in sys.stdin.buffer:
            if line.startswith(b"rec "):
                state["rec"] = line.strip().endswith(b"1")
        os_exit(0)

    h = HookThread(None, vk, max_tap, accept_injected="--hook-injected" in argv, reinstall_s=reinstall,
                   swallow_cancel=lambda: state["rec"], combo=combo, emit=out_q.put, consume=False,
                   numpad_enter="--hook-numenter" in argv,
                   command_key=argv[argv.index("--hook-edit") + 1] if "--hook-edit" in argv else "e",
                   grab=True, beat=True)
    threading.Thread(target=writer, name="hook-writer", daemon=True).start()
    threading.Thread(target=reader, name="hook-reader", daemon=True).start()

    def announce():
        h.ready.wait()
        out_q.put(("ready", f"ready {int(h.ok)} {h.reason}\n".encode()))
    threading.Thread(target=announce, name="hook-ready", daemon=True).start()
    h.run()
    return 0
