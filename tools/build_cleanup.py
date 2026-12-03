"""Builds clean up after themselves (dictado-7plc): the build folder keeps only the newest installer of each
product, and the work, dist and unpacked-runtime folders go once the installer or the release gate is done.

Used by tools/release_gate.py and packaging/speakers/build_speakers.py. Only ever touches the paths it is given
and installers named <prefix><version>.exe in the one folder it is given.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def remove(paths) -> int:
    """Delete each path that exists (folder or file); returns the bytes freed."""
    freed = 0
    for p in map(Path, paths):
        if not p.exists():
            continue
        freed += _size(p)
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)
    return freed


def installers(folder: Path, prefix: str) -> list[Path]:
    """<prefix><version>.exe in folder, oldest version first (1.10.0 after 1.9.0)."""
    pat = re.compile(re.escape(prefix) + r"(\d+(?:\.\d+)+)\.exe")
    found = []
    for p in Path(folder).glob(f"{prefix}*.exe"):
        m = pat.fullmatch(p.name)
        if m:
            found.append((tuple(int(x) for x in m.group(1).split(".")), p))
    return [p for _, p in sorted(found)]



def others(folder: Path, prefix: str, keep: Path) -> list[Path]:
    """Every installer of this product in folder except keep (the one just built or gated)."""
    return [p for p in installers(folder, prefix) if p.name != Path(keep).name]
