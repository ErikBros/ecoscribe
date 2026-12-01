"""dictado-jaty: a window process that outlived its window held the one-window lock, so Open did nothing."""
import subprocess
import sys
import threading
import time

import pytest

from ecoscribe import window


def _fakes(lock_free_after_end=True, focused=False, ended=True):
    calls = []
    tries = iter([False, lock_free_after_end])

    def single_instance(name):
        calls.append("lock")
        return next(tries)

    def focus():
        calls.append("focus")
        return focused

    def end_stale():
        calls.append("end")
        return ended
    return calls, single_instance, focus, end_stale


def test_open_ends_a_windowless_holder_of_the_lock_and_opens():
    calls, si, focus, end = _fakes()
    assert window._claim(si, focus, end) is True
    assert calls == ["lock", "focus", "end", "lock"]


def test_open_with_a_real_window_only_brings_it_forward():
    calls, si, focus, end = _fakes(focused=True)
    assert window._claim(si, focus, end) is False
    assert calls == ["lock", "focus"]


def test_open_gives_up_when_the_holder_cannot_be_ended():
    calls, si, focus, end = _fakes(ended=False)
    assert window._claim(si, focus, end) is False
    assert calls == ["lock", "focus", "end"]


def test_the_process_ends_soon_after_its_window_closes():
    dumped, ended = threading.Event(), []
    window._end_after_close(0.05, dump=dumped.set, exit_=ended.append)
    deadline = time.monotonic() + 2
    while not ended and time.monotonic() < deadline:
        time.sleep(0.01)
    assert dumped.is_set() and ended == [0]  # every thread's stack goes to window.log first


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process handling")
def test_a_windowless_copy_of_our_own_program_is_ended_but_nothing_else(tmp_path):
    from ecoscribe.platform.windows import ipc
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert ipc.end_stale_ui(p.pid, exe="SomethingElse.exe") is False  # never someone else's program
        assert p.poll() is None
        assert ipc.end_stale_ui(p.pid, exe=sys.executable) is True
        assert p.wait(5) is not None
        assert ipc.end_stale_ui(p.pid, exe=sys.executable) is False  # gone already
        assert ipc.end_stale_ui(None, exe=sys.executable) is False
    finally:
        p.kill()


def test_the_window_pid_file_names_the_holder(tmp_path, monkeypatch):
    monkeypatch.setattr(window.paths, "data_dir", lambda: tmp_path)
    assert window._holder_pid() is None
    (tmp_path / window.WINDOW_PID).write_text("1234", encoding="utf-8")
    assert window._holder_pid() == 1234
    (tmp_path / window.WINDOW_PID).write_text("junk", encoding="utf-8")
    assert window._holder_pid() is None


def test_a_holder_still_opening_its_window_is_left_alone(tmp_path, monkeypatch):
    """A double-click on Open starts two windows ~0.3 s apart: the second must not end the first."""
    import os
    ended = []
    monkeypatch.setattr(window.paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(window.ipc, "end_stale_ui", lambda pid: ended.append(pid) or True, raising=False)
    pid_file = tmp_path / window.WINDOW_PID
    pid_file.write_text("4321", encoding="utf-8")
    assert window._end_stale() is False and ended == []  # just took the lock: still opening
    old = time.time() - window.STARTING_S - 5
    os.utime(pid_file, (old, old))
    assert window._end_stale() is True and ended == [4321]  # held it 20 s with no window: a leftover
    monkeypatch.delattr(window.ipc, "end_stale_ui")
    assert window._end_stale() is False  # a platform without it (the Mac: dictado-jaty.1)


class _Events:
    def __init__(self):
        self.closed, self.loaded = _Hook(), _Hook()


class _Hook(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self


def _fake_webview(monkeypatch, on_start):
    import types
    win = types.SimpleNamespace(events=_Events())
    mod = types.SimpleNamespace(settings={}, create_window=lambda *a, **k: win,
                                start=lambda **k: on_start(win))
    monkeypatch.setitem(sys.modules, "webview", mod)
    return win


class _FakeApi:
    stops = 0

    def __init__(self, page=None):
        pass

    def _load(self):
        from ecoscribe.config import Config
        return Config()

    def mic_test_stop(self):
        type(self).stops += 1


def test_main_takes_the_lock_writes_its_pid_and_ends_after_close(tmp_path, monkeypatch):
    import os
    from ecoscribe import winutil
    monkeypatch.delenv(window.QUIET_ENV, raising=False)
    monkeypatch.setattr(window.paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(winutil, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr(winutil, "single_instance", lambda name: True)
    monkeypatch.setattr(window, "Api", _FakeApi)
    watch = []
    monkeypatch.setattr(window, "_end_after_close", lambda *a, **k: watch.append("armed"))

    def start(win):
        assert (tmp_path / window.WINDOW_PID).read_text(encoding="utf-8") == str(os.getpid())  # before it shows
        for fn in win.events.closed:  # the user closes the window
            fn()
    _fake_webview(monkeypatch, start)
    assert window.main() == 0
    assert watch == ["armed"] and _FakeApi.stops >= 1


def test_main_with_the_lock_held_and_no_window_ends_the_holder(tmp_path, monkeypatch):
    from ecoscribe import winutil
    monkeypatch.delenv(window.QUIET_ENV, raising=False)
    monkeypatch.setattr(window.paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(winutil, "setup_logging", lambda *a, **k: None)
    free = []
    monkeypatch.setattr(winutil, "single_instance", lambda name: bool(free))
    monkeypatch.setattr(window.ipc, "focus_ui", lambda: False)
    monkeypatch.setattr(window, "_end_stale", lambda: free.append(1) or True)
    monkeypatch.setattr(window, "Api", _FakeApi)
    started = []
    _fake_webview(monkeypatch, lambda win: started.append(win))
    assert window.main() == 0 and free == [1] and started  # the leftover went, the window opened


def test_the_window_process_never_waits_on_leftover_threads(monkeypatch):
    """__main__ --ui ends the process the moment the window's main returns (no interpreter teardown)."""
    from ecoscribe import __main__ as entry
    from ecoscribe import winutil

    class Exited(Exception):
        pass

    def hard_exit(code=0):
        raise Exited(code)
    monkeypatch.setattr(entry.paths, "migrate_all", lambda: [])
    monkeypatch.setattr(winutil, "set_dpi_aware", lambda: None)
    monkeypatch.setattr(winutil, "hard_exit", hard_exit)
    monkeypatch.setattr(window, "main", lambda page=None: 7)
    with pytest.raises(Exited) as e:
        entry.main(["--ui"])
    assert e.value.args == (7,)
