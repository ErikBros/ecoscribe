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
