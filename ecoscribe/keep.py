"""How long meetings are kept (dictado-8db4): the user can set a keep time for the audio and one for the transcripts.

Two separate keep times, in days, both forever until the user picks one ([meetings] keep_audio_days and
keep_transcripts_days). When the audio's passes, a finished meeting or imported file loses its audio and nothing else;
when the transcript's passes, the whole meeting goes, as with Delete.

Nothing goes on the settings alone. The user sees the list of what goes first, in Settings, and says yes; that yes is
kept in <data>/keep.json with the exact days and the recordings folder the list was made for. `agreed` compares it with
the settings file as it is on disk now: other days, another folder, a missing or damaged keep.json, or days typed into
the file by hand all mean that nothing is deleted. A yes whose days no longer match is forgotten (`settle`).

Never touched, whatever the age: anything in use or unclear (`examine` has the whole list), and a meeting without a
readable transcript, whose audio is the only copy. The background app is the only one that deletes: `Sweeper`, ticked
by meetings.Controller.sweep under its lock. No links are followed and nothing outside the recordings folder goes.
Decision note 0010.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config, sessions

log = logging.getLogger(__name__)
FILE, LOCK = "keep.json", "keep.lock"
KINDS = {"audio": "keep_audio_days", "transcripts": "keep_transcripts_days"}  # kind -> its [meetings] setting
CHOICES = [(0, "Forever"), (7, "7 days"), (14, "14 days"), (30, "30 days"), (90, "90 days"), (180, "180 days"),
           (365, "1 year")]
DAY_S = 86400
FIRST_S = 60  # the first look, this long after the app started
EVERY_S = 3600
TICK_S = 0.05  # one tick works at most about this long: it runs on the thread that also draws the pill
LOCK_OLD_S = 10  # a lock this old was left by a process that died
STRAY_AUDIO = "speakers-input.flac"  # diarize.run's copy of the audio, left behind when that pass was killed
OWN_AUDIO = {"mic.flac", "system.flac", "mix.flac"}  # a recorded meeting's own files (session_rec.py)


# ---------------- the yes ----------------
def folder_id(root: Path) -> str:
    """The recordings folder as the yes names it, its links resolved (/home is one on some systems)."""
    return str(Path(root).resolve())


def read_yes(data: Path) -> dict:
    """{kind: {"days", "folder", "when"}}; a missing or damaged file, or a record that isn't whole, is no yes."""
    try:
        raw = json.loads((Path(data) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if k in KINDS and isinstance(v, dict) and config.keep_days(v.get("days"))
            and isinstance(v.get("folder"), str)}


def agreed(data: Path, cfg, root: Path) -> dict:
    """{kind: days} for the keep times that may delete: a yes for exactly the days set in `cfg`, given on a list of
    this recordings folder."""
    yes, here, out = read_yes(data), folder_id(root), {}
    for kind, name in KINDS.items():
        days = config.keep_days(getattr(cfg.meetings, name))
        if days and kind in yes and yes[kind]["days"] == days and yes[kind]["folder"] == here:
            out[kind] = days
    return out


def asks(data: Path, cfg, root: Path, new: dict, same: bool = False) -> list[str]:
    """The kinds in `new` ({kind: days}) that need a yes on their list before they are saved: the first keep time, a
    shorter one, and any other than today's when today's was never agreed to. Forever never asks. `same`: also the ones
    that keep today's days but have no yes for them (days typed by hand)."""
    ok, out = agreed(data, cfg, root), []
    for kind, days in new.items():
        now = config.keep_days(getattr(cfg.meetings, KINDS[kind]))
        if days and (days != now or same) and not (kind in ok and days >= now):
            out.append(kind)
    return out


@contextmanager
def locked(data: Path, wait_s: float = 2.0):
    """keep.json and the settings file change together or not at all: the window saves both under this lock, and the
    background app compares them under it. TimeoutError when another process holds it for longer than wait_s."""
    p, end = Path(data) / LOCK, time.monotonic() + wait_s
    while True:
        try:
            os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            break
        except (FileExistsError, PermissionError) as e:  # Windows: PermissionError while the other one removes it
            try:
                if time.time() - p.stat().st_mtime > LOCK_OLD_S:
                    p.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= end:
                raise TimeoutError("keep.lock") from e
            time.sleep(0.02)
    try:
        yield
    finally:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            log.exception("keep.lock not removed")


def write_yes(data: Path, cfg, root: Path, kinds) -> None:
    """Lock held, `cfg` just saved. The kinds in `kinds` were agreed to at the days `cfg` has; a yes for days that
    `cfg` no longer has is forgotten, so turning a keep time on again asks again."""
    old = read_yes(data)
    new = {}
    for kind, name in KINDS.items():
        days = config.keep_days(getattr(cfg.meetings, name))
        if days and kind in kinds:
            new[kind] = {"days": days, "folder": folder_id(root), "when": datetime.now().isoformat(timespec="seconds")}
        elif days and kind in old and old[kind]["days"] == days:
            new[kind] = old[kind]
    if new != old:
        sessions._write_json(Path(data) / FILE, new)


def settle(data: Path, config_path: Path, wait_s: float = 2.0):
    """Forgets a yes whose days are no longer the ones in the settings file, so days typed back later don't find it.
    Returns the settings as they are on disk, or None when they can't be read (then nothing is forgotten or deleted)."""
    try:
        cfg = config.load(config_path)
        if any(y["days"] != getattr(cfg.meetings, KINDS[k]) for k, y in read_yes(data).items()):
            with locked(data, wait_s):
                cfg = config.load(config_path)  # the window may just have saved both
                write_yes(data, cfg, sessions.root_dir(cfg.transcribe.root), ())
        return cfg
    except Exception as e:
        log.warning("keep times: settings not read (%s), nothing is deleted", type(e).__name__)
        return None


# ---------------- what goes ----------------
def _is(p: Path, kind) -> bool:
    try:
        return kind(os.lstat(p).st_mode)  # never through a link
    except OSError:
        return False


def _read(d: Path) -> dict | None:
    """A session's meta, or None for anything that isn't one of our sessions: another folder, a link, no readable
    meta.json."""
    f = d / sessions.META
    if not _is(d, stat.S_ISDIR) or not _is(f, stat.S_ISREG):
        return None
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and {"created", "status", "source"} <= m.keys() else None


def _age_s(meta: dict, now: float) -> float | None:
    """Seconds since the meeting's `created` (local time when it has no zone); None when it can't be read or lies
    ahead."""
    c = meta.get("created")
    if not isinstance(c, str):
        return None
    try:
        age = now - datetime.fromisoformat(c.strip()).timestamp()
    except (ValueError, OverflowError, OSError):
        return None
    return age if age >= 0 else None


def _has_words(d: Path) -> bool:
    """The transcript is there and has at least one line. Without one the audio is the only copy of the meeting."""
    f = d / "transcript.json"
    if not _is(f, stat.S_ISREG):
        return False
    try:
        segs = json.loads(f.read_text(encoding="utf-8"))["segments"]
        return any(str(s.get("text") or "").strip() for s in segs)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def audio_files(d: Path) -> list[Path]:
    """Every audio file in a session's folder, from the disk (never from its status): what is in audio/, and a copy a
    stopped speakers pass left beside it. An audio folder that is a link has none of ours."""
    d, out = Path(d), []
    if _is(d / "audio", stat.S_ISDIR):
        try:
            with os.scandir(d / "audio") as it:
                out = sorted(Path(e.path) for e in it if not e.is_dir(follow_symlinks=False))
        except OSError:
            return []
    return out + ([d / STRAY_AUDIO] if os.path.lexists(d / STRAY_AUDIO) else [])


def _size(files) -> int:
    n = 0
    for f in files:
        try:
            n += os.lstat(f).st_size
        except OSError:
            pass
    return n


def _everything(d: Path) -> list[Path]:
    return [Path(top) / f for top, _, files in os.walk(d) for f in files]


def examine(d: Path, audio_days: int, transcripts_days: int, busy, now: float) -> tuple[str, dict] | None:
    """What goes from this session now: ("transcripts", meta) the whole meeting, ("audio", meta) its audio, or None.
    `busy`: folder names in use. None for: a link or another folder, an unreadable meta, anything that isn't done or
    whose speakers or summary are still being made, a creation time that is missing, unreadable or ahead, a linked
    audio folder, and a session without a readable transcript (unless its removal had already begun)."""
    d = Path(d)
    m = _read(d)
    if m is None or d.name in busy:
        return None
    if m["status"] != "done" or m.get("speakers") in ("pending", "running") or m.get("summary") == "running":
        return None
    if os.path.islink(d / "audio"):
        return None
    age = _age_s(m, now)
    if age is None:
        return None
    if transcripts_days and age > transcripts_days * DAY_S and (m.get("expired") or _has_words(d)):
        return "transcripts", m
    if audio_days and age > audio_days * DAY_S and not m.get("expired") and _has_words(d):
        if audio_files(d) or (m.get("audio_files") and not m.get("audio_removed")):  # the latter: stopped halfway
            return "audio", m
    return None


def _folders(root: Path) -> list[Path]:
    try:
        with os.scandir(root) as it:
            return sorted(Path(root) / e.name for e in it if e.is_dir(follow_symlinks=False))
    except OSError:
        return []


def due(root: Path, audio_days: int, transcripts_days: int, busy=(), now: float | None = None) -> list[dict]:
    """The list: what these keep times would delete now, whole meetings first, each kind oldest first. A meeting that
    goes whole is not on the audio part too."""
    now, out = time.time() if now is None else now, []
    for d in _folders(root):
        got = examine(d, audio_days, transcripts_days, busy, now)
        if got is None:
            continue
        kind, m = got
        files = _everything(d) if kind == "transcripts" else audio_files(d)
        if files:
            out.append({"kind": kind, "name": d.name, "title": str(m.get("title") or ""), "created": m["created"],
                        "bytes": _size(files)})
    out.sort(key=lambda x: (x["kind"] != "transcripts", x["created"], x["name"]))
    return out


# ---------------- removing ----------------
def _unlink_all(files) -> bool:
    """A link goes, never what it points to. One that can't be deleted is logged and the rest still go."""
    ok = True
    for f in files:
        try:
            os.unlink(f)
        except FileNotFoundError:
            pass
        except OSError as e:
            ok = False
            log.warning("keep times: a file of %s could not be deleted (%s)", _session_of(f), type(e).__name__)
    return ok


def _session_of(f: Path) -> str:
    return f.parent.parent.name if f.parent.name == "audio" else f.parent.name


def remove_audio(d: Path, now: float | None = None) -> bool:
    """Only the audio; the empty folder stays. The meta first notes the files' names (debug_privacy.py hides an imported
    file's name, and a removal that was stopped is finished on the next run), and says the audio was removed only
    once all of it is gone."""
    d = Path(d)
    files = audio_files(d)
    if files:
        names = list(dict.fromkeys([*(sessions.read_meta(d).get("audio_files") or []), *(f.name for f in files)]))
        sessions.write_meta(d, audio_files=names)
    if not _unlink_all(files):
        return False
    when = datetime.fromtimestamp(time.time() if now is None else now)
    sessions.write_meta(d, audio_removed=when.isoformat(timespec="seconds"))
    return True


def remove_meeting(d: Path) -> bool:
    """The whole folder: the audio first and meta.json last, so a removal that stops halfway never leaves audio in a
    folder the app no longer shows, and the next run finds it (`expired`) and finishes it."""
    d = Path(d)
    if not sessions.read_meta(d).get("expired"):
        sessions.write_meta(d, expired=True)
    if not _unlink_all(audio_files(d)):
        return False
    ok = True
    for e in list(os.scandir(d)):
        if e.name == sessions.META:
            continue
        if e.is_dir(follow_symlinks=False):
            try:
                shutil.rmtree(e.path)  # a link inside goes as a link
            except OSError as err:
                ok = False
                log.warning("keep times: a folder of %s could not be deleted (%s)", d.name, type(err).__name__)
        else:
            ok = _unlink_all([Path(e.path)]) and ok
    if not ok:
        return False
    (d / sessions.META).unlink()
    os.rmdir(d)
    return True


class Sweeper:
    """The one that deletes. tick() is called every second under the controller's lock: a first run FIRST_S after the
    start, then every EVERY_S, and soon after a change in Settings. A run goes over the sessions a few per tick
    (TICK_S). Settings, yes and each session's own state are read again right before anything of it goes."""

    def __init__(self, data: Path, config_path: Path, root: Path, clock=time.time):
        self.data, self.config_path, self.root, self.clock = Path(data), Path(config_path), Path(root), clock
        self._first = self._next = clock() + FIRST_S
        self._seen = None  # the settings file and keep.json when last compared
        self._retry = 0.0  # when to compare again after they couldn't be read
        self._todo: list[Path] = []
        self._running = False
        self._n = {"looked": 0, "audio": 0, "meetings": 0, "failed": 0}
        self.runs, self.last = 0, None  # runs finished, and the last one's counts

    def _stamp(self) -> tuple:
        out = []
        for p in (self.config_path, self.data / FILE):
            try:
                st = p.stat()
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)

    def tick(self, busy=(), reading=None) -> None:
        """`busy`: folder names in use. `reading` () -> folder names other workers read now, or None when it can't
        tell (then nothing is deleted this time); asked only while a run has sessions left."""
        now = self.clock()
        stamp = self._stamp()
        if stamp != self._seen:
            if now < self._retry:
                return
            if settle(self.data, self.config_path, wait_s=0.05) is None:
                self._retry = now + 10
                return
            if self._seen is not None:
                self._next = min(self._next, max(now, self._first))
            self._seen = self._stamp()
        if not self._running:
            if now < self._next:
                return
            self._running, self._next, self._todo = True, now + EVERY_S, _folders(self.root)
            self._n = dict.fromkeys(self._n, 0)
        end = time.perf_counter() + TICK_S
        if self._todo:
            try:
                cfg = config.load(self.config_path)
            except Exception:
                return
            ok = agreed(self.data, cfg, self.root) \
                if folder_id(sessions.root_dir(cfg.transcribe.root)) == folder_id(self.root) else {}
            others = reading() if reading else ()
            if others is None:
                return
            busy = set(busy) | set(others)
            while self._todo:
                self._one(self._todo.pop(0), ok, busy, now)
                if time.perf_counter() >= end:
                    break
        if not self._todo:
            self._running, self.last = False, dict(self._n)
            self.runs += 1
            if self._n["audio"] or self._n["meetings"] or self._n["failed"]:
                log.info("keep times: audio of %d meetings and %d whole meetings deleted, %d could not be",
                         self._n["audio"], self._n["meetings"], self._n["failed"])

    def _one(self, d: Path, ok: dict, busy: set, now: float) -> None:
        self._n["looked"] += 1
        try:
            got = examine(d, ok.get("audio", 0), ok.get("transcripts", 0), busy, now)
            if got is None:
                return
            whole = got[0] == "transcripts"
            gone = remove_meeting(d) if whole else remove_audio(d, now)
            self._n["failed" if not gone else "meetings" if whole else "audio"] += 1
            log.info("keep times: %s %s %s", d.name, "whole meeting" if whole else "audio",
                     "deleted" if gone else "not deleted, tried again on the next run")
        except Exception as e:  # one meeting never stops the rest
            self._n["failed"] += 1
            log.warning("keep times: %s skipped (%s)", d.name, type(e).__name__)
