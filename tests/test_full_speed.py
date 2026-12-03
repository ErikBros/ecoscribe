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
