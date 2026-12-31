"""Recordings, transcripts, settings and logs are for the user's own account only (Linux and macOS): folders 0700,
files 0600. The one owner of file modes. `start()` is the first line of every process of the app, so a file is private
from the moment it exists. What leaves the app keeps the modes the user's other programs give: a download
(`export_folder`, `exported`) and the programs the app starts (`child_umask`). Windows: a user's folders are the
user's own there already, and nothing here runs. Files from before lose the
group's and others' access at each start (`tighten_later`)."""
from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import sys
import threading
from pathlib import Path

log = logging.getLogger(__name__)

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


# --- files from before, once at each start ---

APART = ("app", "models", "runtime")  # in the data folder: the program, the models (they can be hard links into the
#                                       shared model cache) and the graphics libraries: nothing of the user's
INDEXES = (".search.sqlite", ".meaning.sqlite")  # ours in a recordings folder (search.py, meaning.py), and theirs:
INDEX_FILES = tuple(f + end for f in INDEXES for end in ("", "-wal", "-shm", "-journal")) + (".search-misses.json",)


def tighten(data: Path, recordings: Path, settings: Path | None = None) -> dict:
    """Takes the group's and others' access off what is there already; the owner's stays as it is. Only modes change:
    nothing is moved, rewritten or deleted, and links are never followed. {"changed", "failed"}: how many.
    A recordings folder outside `data` is one the user picked: it can hold other things, so only our own sessions and
    index files in it are touched, never the folder itself."""
    n = {"changed": 0, "failed": 0}
    data, recordings = Path(data).resolve(), Path(recordings).resolve()
    ours = _may_close(data)  # a data folder set to something odd: leave it
    if ours:
        _tree(data, n, skip=APART)
    if not (ours and recordings.is_relative_to(data)) and recordings.is_dir():
        for e in _entries(recordings, n):
            if e.name in INDEX_FILES and e.is_file(follow_symlinks=False):
                _tighten_one(e.path, n)
            elif e.is_dir(follow_symlinks=False) and _is_session(Path(e.path)):
                _tree(e.path, n)
    if settings is not None and _may_close(Path(settings).parent.resolve()):
        _tighten_one(Path(settings).parent.resolve(), n)  # closed, it closes off what else the user keeps in it
        _tighten_one(settings, n)
    return n


def _may_close(folder: Path) -> bool:
    """Never the home folder or one above it (`folder` with its links resolved: /home is a link on some systems)."""
    home = Path.home().resolve()
    return folder != home and folder not in home.parents


def tighten_later(data: Path, recordings: Path, settings: Path | None = None) -> threading.Thread:
    """tighten() without holding up the start; the log gets counts, never a name."""
    def run():
        try:
            n = tighten(data, recordings, settings)
        except Exception as e:  # an unreadable drive: the app works all the same
            log.warning("private files: stopped, %s", type(e).__name__)
            return
        if n["changed"] or n["failed"]:
            log.info("private files: %d changed, %d could not be", n["changed"], n["failed"])
    t = threading.Thread(target=run, name="ecoscribe-private", daemon=True)
    t.start()
    return t


def _tree(top, n: dict, skip: tuple = ()) -> None:
    _tighten_one(top, n)  # the top first: from here on nobody else gets in
    folders = [top]
    while folders:
        d = folders.pop()
        for e in _entries(d, n):
            if d == top and e.name in skip:
                continue
            _tighten_one(e.path, n)
            if e.is_dir(follow_symlinks=False):
                folders.append(e.path)


def _entries(d, n: dict) -> list:
    try:
        with os.scandir(d) as it:
            return list(it)
    except FileNotFoundError:  # deleted meanwhile
        return []
    except OSError:
        n["failed"] += 1
        return []


def _tighten_one(p, n: dict) -> None:
    try:
        m = os.lstat(p).st_mode
        if (stat.S_ISREG(m) or stat.S_ISDIR(m)) and m & PRIVATE:
            os.chmod(p, stat.S_IMODE(m) & ~PRIVATE)
            n["changed"] += 1
    except FileNotFoundError:  # a temporary file that got its real name, or a deleted one
        pass
    except OSError:
        n["failed"] += 1


def _is_session(d: Path) -> bool:
    """A folder sessions.create made: other programs have a meta.json too."""
    f = d / "meta.json"
    try:
        if not stat.S_ISREG(os.lstat(f).st_mode):
            return False
        m = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(m, dict) and {"created", "status", "source"} <= m.keys()
