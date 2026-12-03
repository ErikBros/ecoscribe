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
