"""dictado-n2gd: Windows ran the windowless engine worker as background work on the efficiency cores
(power throttling): large-v3 took ~1.1 s per 9 s clip there and ~0.73 s on the performance cores. The
speech processes opt out of power throttling at start."""
import ctypes
import sys

import pytest

from ecoscribe import winutil


class _State(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]


def _throttle_state() -> tuple[int, int]:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.GetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
    s = _State(1, 0, 0)
    assert k32.GetProcessInformation(k32.GetCurrentProcess(), 4, ctypes.byref(s), ctypes.sizeof(s)), ctypes.get_last_error()
    return s.ControlMask, s.StateMask


@pytest.mark.skipif(sys.platform != "win32", reason="power throttling is Windows")
def test_full_speed_turns_power_throttling_off_for_this_process():
    assert winutil.full_speed() is True
    control, state = _throttle_state()
    assert control & 1 and not state & 1  # EXECUTION_SPEED: decided by us, and off


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS stub")
def test_full_speed_is_a_no_op_on_macos():
    assert winutil.full_speed() is False


def test_the_engine_worker_runs_at_full_speed_before_it_loads_and_says_so(tmp_path, monkeypatch, caplog):
    from ecoscribe import engine, engine_proc, gpu, paths
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "config_path", lambda: tmp_path / "config.toml")
    monkeypatch.setattr(winutil, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr(engine_proc, "fault_log", lambda data: None)
    monkeypatch.setattr(engine_proc, "serve", lambda e, *pipes: None)
    monkeypatch.setattr(engine_proc, "std_pipes", lambda: (None, None))
    monkeypatch.setattr(gpu, "driver_cuda", lambda: None)
    calls = []
    monkeypatch.setattr(winutil, "full_speed", lambda: calls.append("full_speed") or True)

    def load(self, fallback=True):
        calls.append("load")
        self.device = "cuda"
    monkeypatch.setattr(engine.Engine, "load", load)
    with caplog.at_level("INFO", logger="ecoscribe.engine_proc"):
        assert engine_proc.worker_main() == 0
    assert calls == ["full_speed", "load"]
    assert "full_speed=yes" in caplog.text


def test_the_live_meeting_process_runs_at_full_speed(tmp_path, monkeypatch):
    from ecoscribe import meeting, paths
    monkeypatch.setattr(paths, "config_path", lambda: tmp_path / "config.toml")
    monkeypatch.setattr(winutil, "setup_logging", lambda *a, **k: None)
    calls = []
    monkeypatch.setattr(winutil, "full_speed", lambda: calls.append("full_speed") or True)
    monkeypatch.setattr(meeting, "run", lambda *a, **k: calls.append("run") or 0)
    assert meeting.main(str(tmp_path)) == 0
    assert calls == ["full_speed", "run"]


class _Stop(Exception):
    pass


def test_the_background_app_runs_at_full_speed_from_its_start_in_either_dictation_mode(tmp_path, monkeypatch):
    """dictado-cgj9: the background app's main thread got no CPU time for seconds while a speakers job loaded the
    PC. In the on-demand mode it never opted out of power throttling (only the in-process engine branch did), so
    it opts out at start, before the config (and with it the mode) is read."""
    import signal

    from ecoscribe import __main__ as app_main
    from ecoscribe import crash, paths
    monkeypatch.setattr(paths, "migrate_all", lambda: [])
    monkeypatch.setattr(crash, "enable", lambda data, pid: None)  # no fault file, no stderr swap in the test run
    monkeypatch.setattr(signal, "signal", lambda *a: None)  # the Mac's SIGTERM handler stays out of pytest
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(winutil, "set_dpi_aware", lambda: None)
    monkeypatch.setattr(winutil, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr(winutil, "single_instance", lambda name: True)
    calls = []
    monkeypatch.setattr(winutil, "full_speed", lambda: calls.append("full_speed") or True)

    def stop():  # the first step after start; the config and the dictation mode come after it
        calls.append("cuda_dirs")
        raise _Stop
    monkeypatch.setattr(winutil, "add_cuda_dll_dirs", stop)
    with pytest.raises(_Stop):
        app_main.main(["--test", "--no-tray", "--log", str(tmp_path / "app.log")])
    assert calls == ["full_speed", "cuda_dirs"]


@pytest.mark.skipif(sys.platform != "win32", reason="the hook process is Windows")
def test_the_hook_process_runs_at_full_speed_before_its_hooks_start(monkeypatch):
    """dictado-cgj9: Windows gives a low-level keyboard hook callback a time limit; the windowless --hook process
    opts out of power throttling so it keeps meeting it while the PC is loaded."""
    import io
    import types

    from ecoscribe.platform.windows import hook, sysutil
    calls = []
    monkeypatch.setattr(sysutil, "full_speed", lambda: calls.append("full_speed") or True)

    class FakeHook:
        def __init__(self, *a, **k):
            pass

        def run(self):
            calls.append("hook loop")

    class NoThread:  # the writer and reader would read the test run's stdin and end the process
        def __init__(self, *a, **k):
            pass

        def start(self):
            pass
    monkeypatch.setattr(hook, "HookThread", FakeHook)
    monkeypatch.setattr(hook, "threading", types.SimpleNamespace(Thread=NoThread))
    monkeypatch.setattr(sys, "stdout", types.SimpleNamespace(buffer=io.BytesIO()))
    assert hook.hook_process_main(["163", "0.4", "30"]) == 0
    assert calls == ["full_speed", "hook loop"]
