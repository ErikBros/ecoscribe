"""Process helpers: logging here; single instance, CUDA DLL dirs, DPI, full speed, hard exit, idle time, who holds the GPU, is a pid alive and
the watchdog's give-up notice per platform."""
from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path


def setup_logging(path: Path, level: int = logging.INFO) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)


if sys.platform == "darwin":  # macOS: file lock, no CUDA/DPI, os._exit (ecoscribe/platform/macos/sysutil.py)
    from .platform.macos.procs import alive as pid_alive  # noqa: F401
    from .platform.macos.sysutil import add_cuda_dll_dirs, full_speed, gpu_taken_by, hard_exit, held, idle_seconds, release_instance, set_dpi_aware, single_instance  # noqa: F401
elif sys.platform.startswith("linux"):  # file lock as on macOS, idle time from the input devices (ecoscribe/platform/linux/sysutil.py)
    from .platform.linux.procs import alive as pid_alive  # noqa: F401
    from .platform.linux.sysutil import add_cuda_dll_dirs, full_speed, gpu_taken_by, hard_exit, held, idle_seconds, release_instance, set_dpi_aware, single_instance  # noqa: F401
else:  # named mutex, CUDA DLL dirs, TerminateProcess (ecoscribe/platform/windows/sysutil.py)
    from .platform.windows.procs import alive as pid_alive  # noqa: F401
    from .platform.windows.sysutil import add_cuda_dll_dirs, full_speed, gpu_taken_by, hard_exit, held, idle_seconds, release_instance, set_dpi_aware, single_instance  # noqa: F401


def gave_up_notice(text: str, path: str, title: str = "Ecoscribe", plat: str = sys.platform) -> None:
    """The watchdog's give-up notice (platform/*/desktop.py): the report's folder, then the native message.
    `plat` picks the side, so a test can show the other platform's notice; errors are logged there, never raised."""
    if plat == "darwin":
        from .platform.macos.desktop import gave_up_notice as notice
    elif plat.startswith("linux"):
        from .platform.linux.desktop import gave_up_notice as notice
    else:
        from .platform.windows.desktop import gave_up_notice as notice
    notice(text, path, title)
