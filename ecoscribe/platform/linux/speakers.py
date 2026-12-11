"""Where the speaker add-on lives on Linux, and whether the GPU has room for it next to a call (diarize.addon_exe,
meetings.py; Windows: platform/windows/speakers.py, dictado-dbae.12).

The add-on unpacks per user, like the app, into ~/.local/share/ecoscribe-speakers/ (XDG_DATA_HOME honoured), with
EcoscribeSpeakers inside. pyannote runs on CUDA there, as on Windows, so the room check is the same nvidia-smi read.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

NAME = "EcoscribeSpeakers"
MIN_FREE_MB = 3000  # the add-on peaks ~2.6 GB on CUDA next to a live meeting (measured on Windows, dictado-ngp)


def addon_dir(env=os.environ) -> Path:
    base = Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "ecoscribe-speakers"


def addon_exe(env=os.environ) -> Path:
    """The add-on's program; where it will be when it isn't installed yet."""
    return addon_dir(env) / NAME


def gpu_room(min_free_mb: int = MIN_FREE_MB, run=subprocess.run) -> bool:
    """True when the NVIDIA GPU has room for the speakers pass next to a recording call. No NVIDIA GPU, or
    nvidia-smi fails: False, and the pass waits for the call to end."""
    try:
        out = run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                  capture_output=True, text=True, timeout=5).stdout
        return int(out.strip().splitlines()[0]) >= min_free_mb
    except Exception:
        return False
