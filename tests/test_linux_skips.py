"""dictado-hx6s: on Linux a test that reaches a Windows- or macOS-only module skips, named; nothing else does."""
from types import SimpleNamespace

from tests.other_os import other_os_module, skip_on_linux


def test_windows_and_macos_only_modules_are_named():
    assert other_os_module("ModuleNotFoundError: No module named 'win32con'") == "win32con"
    assert other_os_module("No module named 'win32com.client'") == "win32com"
    assert other_os_module("No module named 'pywintypes'") == "pywintypes"
    assert other_os_module("No module named 'AppKit'") == "AppKit"
    assert other_os_module("No module named 'mlx_whisper'") == "mlx_whisper"
    assert other_os_module("AttributeError: module 'ctypes' has no attribute 'WinDLL'") == "ctypes.WinDLL"
    assert other_os_module("module 'ctypes' has no attribute 'windll'") == "ctypes.windll"


def test_any_other_error_is_not_a_reason_to_skip():
    assert other_os_module("No module named 'numpy'") is None
    assert other_os_module("No module named 'ecoscribe.platform.linux.keys'") is None
    assert other_os_module("No module named 'webview'") is None
    assert other_os_module("module 'ctypes' has no attribute 'c_int8x'") is None
    assert other_os_module("AssertionError: assert 1 == 2") is None


def _report():
    return SimpleNamespace(outcome="failed", failed=True, longrepr="E   ModuleNotFoundError: No module named 'win32con'")


def test_on_linux_the_failure_becomes_a_named_skip():
    rep = _report()
    assert skip_on_linux(rep, "tests/test_x.py", 7, rep.longrepr, linux=True)
    assert rep.outcome == "skipped"
    assert rep.longrepr[:2] == ("tests/test_x.py", 7)
    assert "win32con" in rep.longrepr[2] and "dictado-dbae" in rep.longrepr[2]


def test_on_windows_and_macos_the_failure_stays():
    rep = _report()
    assert not skip_on_linux(rep, "tests/test_x.py", 7, rep.longrepr, linux=False)
    assert rep.outcome == "failed"


def test_a_passing_report_is_left_alone():
    rep = SimpleNamespace(outcome="passed", failed=False, longrepr=None)
    assert not skip_on_linux(rep, "tests/test_x.py", 7, "No module named 'win32con'", linux=True)
    assert rep.outcome == "passed"
