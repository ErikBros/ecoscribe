"""Linux test runs (dictado-hx6s): which failures mean "this test needs Windows or macOS".

The shared dispatchers (ipc.py, deliver.py, ...) still pick the Windows half on every OS but macOS until the Linux
halves exist (dictado-dbae.7 and the other dictado-dbae tickets). On Linux a test that reaches a Windows- or
macOS-only module skips, with the module named (tests/conftest.py); any other import error still fails. When a
dbae ticket gives a dispatcher its Linux half, the tests behind it start running by themselves.
"""
from __future__ import annotations

import re

OTHER_OS = re.compile(
    r"No module named '(win32\w*|pywintypes|pythoncom|comtypes|pycaw|pyaudiowpatch|winreg|msvcrt|_winapi|winsound"
    r"|objc|AppKit|Foundation|Quartz|ApplicationServices|AVFoundation|CoreAudio|mlx\w*)[.']"
    r"|module 'ctypes' has no attribute '(windll|WinDLL|oledll|OleDLL|WINFUNCTYPE|FormatError|GetLastError)'")


def other_os_module(text: str) -> str | None:
    """The Windows- or macOS-only module an error message names (None for any other error)."""
    m = OTHER_OS.search(text)
    return (m.group(1) or f"ctypes.{m.group(2)}") if m else None


def skip_on_linux(rep, path: str, lineno: int, error: str, linux: bool) -> bool:
    """Turn a failed pytest report into a skip naming the module, on Linux only. True when it did."""
    module = other_os_module(error) if linux and rep.failed else None
    if module:
        rep.outcome = "skipped"
        rep.longrepr = (path, lineno, f"Skipped: needs Windows or macOS ({module}): the Linux half comes with dictado-dbae")
    return bool(module)
