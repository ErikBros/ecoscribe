"""dictado-zt23: a tray icon change never waits for Explorer on the caller's (tk) thread.

pystray's icon setter calls Shell_NotifyIcon(NIM_MODIFY), which waits for Explorer. Two freeze dumps caught
the main thread there right after the PC woke up. Here the setter blocks for 5 s: set_state must still return
at once, and once the block ends the icon shows the last state asked for."""
import sys
import threading
import time
import types

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the Windows tray")


class FakeIcon:  # pystray.Icon as far as Tray uses it
    block_s = 0.0

    def __init__(self, name, image, title, menu):
        self._icon, self._handles, self.shown, self.threads = image, {}, [], []
        self.done = threading.Event()

    @property
    def icon(self):
        return self._icon

    @icon.setter
    def icon(self, image):  # the real one runs Shell_NotifyIcon and waits for Explorer
        self.threads.append(threading.current_thread().name)
        if not self.shown and FakeIcon.block_s:
            time.sleep(FakeIcon.block_s)
        self._icon = image
        self.shown.append(image)
        self.done.set()

    def run(self):
        pass

    def update_menu(self):
        pass

    def stop(self):
        pass


@pytest.fixture
def tray(monkeypatch, tmp_path):
    fake = types.ModuleType("pystray")
    fake.Icon = FakeIcon
    fake.MenuItem = lambda *a, **k: (a, k)
    fake.Menu = type("Menu", (), {"SEPARATOR": None, "__init__": lambda self, *items: None})
    monkeypatch.setitem(sys.modules, "pystray", fake)
    from ecoscribe.platform.windows.shell import Tray
    return Tray(lambda: None, tmp_path / "log.txt", on_quit=lambda: None)


def _wait_for(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_set_state_returns_at_once_while_explorer_blocks_and_the_last_state_wins(tray, monkeypatch):
    monkeypatch.setattr(FakeIcon, "block_s", 5.0)
    icon = tray.icon
    for state in ("recording", "busy", "recording", "idle", "busy"):
        t0 = time.perf_counter()
        tray.set_state(state)
        assert time.perf_counter() - t0 < 0.05, f"set_state({state!r}) waited on the icon setter"
    assert _wait_for(lambda: icon.icon is tray._images["busy"]), "the icon never showed the last state"
    time.sleep(0.2)  # nothing older lands after it
    assert icon.icon is tray._images["busy"]
    assert icon.shown[-1] is tray._images["busy"]
    assert len(icon.shown) <= 2  # the first change, then only the latest: the ones in between are dropped
    assert threading.current_thread().name not in icon.threads


def test_an_unchanged_state_is_not_redrawn(tray):
    icon = tray.icon
    tray.set_state("recording")
    assert _wait_for(lambda: len(icon.shown) == 1)
    tray.set_state("recording")
    time.sleep(0.2)
    assert len(icon.shown) == 1
    tray.set_state("idle")
    assert _wait_for(lambda: icon.icon is tray._images["idle"])


def test_a_failing_icon_setter_does_not_stop_later_changes(tray, monkeypatch):
    icon = tray.icon
    calls = []

    def flaky(self, image):
        calls.append(image)
        if len(calls) == 1:
            raise OSError("Shell_NotifyIcon failed")
        self._icon = image
        self.shown.append(image)

    monkeypatch.setattr(FakeIcon, "icon", property(lambda self: self._icon, flaky))
    tray.set_state("recording")
    assert _wait_for(lambda: len(calls) == 1)
    tray.set_state("busy")
    assert _wait_for(lambda: icon.shown and icon.shown[-1] is tray._images["busy"])
