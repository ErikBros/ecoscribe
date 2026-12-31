"""Recordings, transcripts, settings and logs are for the user's own account only (Linux and macOS): folders 0700,
files 0600. The one owner of file modes. `start()` is the first line of every process of the app, so a file is private
from the moment it exists. What leaves the app keeps the modes the user's other programs give: a download
(`export_folder`, `exported`) and the programs the app starts (`child_umask`). Windows: a user's folders are the
user's own there already, and nothing here runs."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PRIVATE = 0o077  # the umask: nothing for the group, nothing for others
ENV = "ECOSCRIBE_UMASK"  # the user's own umask, handed down: a child process starts with PRIVATE already
_users: int | None = None  # None: start() never ran (Windows, a test, a tool that imports one module)


def start() -> None:
    global _users
    if sys.platform == "win32":
        return
    mine = os.umask(PRIVATE)
    if mine == PRIVATE:  # started by another process of the app, or the user's own is this strict
        mine = _handed_down(PRIVATE)
    _users = mine
    os.environ[ENV] = f"{mine:o}"


def _handed_down(default: int) -> int:
    try:
        n = int(os.environ.get(ENV, ""), 8)
    except ValueError:
        return default
    return n if 0 <= n <= 0o777 else default


def child_umask() -> int:
    """subprocess's `umask=` for a program that isn't ours (a browser, Claude Code, the installer, the user's own
    command): the files it writes are its own business. -1 leaves the umask alone."""
    return -1 if _users is None else _users


def copy_in(src: Path, dest: Path) -> None:
    """A file taken into the app: its content and its time, never its modes (shutil.copy2 brings those along)."""
    shutil.copyfile(src, dest)
    st = os.stat(src)
    os.utime(dest, ns=(st.st_atime_ns, st.st_mtime_ns))


def export_folder(d: Path) -> None:
    """The folder a download goes to, made when missing, with the user's usual modes. One that exists stays as it is."""
    d = Path(d)
    new = [p for p in (d, *d.parents) if not p.exists()]
    d.mkdir(parents=True, exist_ok=True)
    for p in new:
        _usual(p, 0o777)


def exported(f: Path) -> None:
    """A finished download gets the user's usual modes. By chmod: the umask is one per process, threads share it."""
    _usual(f, 0o666)


def _usual(p: Path, mode: int) -> None:
    if _users is None:
        return
    try:
        os.chmod(p, mode & ~_users)
    except OSError:  # a drive without modes: the file is there, that is what counts
        pass
