"""Meetings and file jobs, owned by the background app: at most ONE worker process.

A meeting is `ecoscribe --meeting DIR`, a file job `ecoscribe --transcribe DIR`. Two at
once is never allowed (three models at once stalled dictation in t0u.2): imports
queue FIFO, and a call can't wait, so a meeting started while a job runs kills the
job (its session goes back to the FRONT of the queue and restarts from scratch
after the meeting). The state lives in <data>/meetings.json for the window and
the pill; workers are detached, so a restarted background app adopts them by pid. Quit is not a
restart: shutdown() stops every worker and queues its session for the next start (dictado-7n9r).

A call that starts while the last meeting is saving waits only until that worker has finished
its audio files (status finalizing, seconds after the stop); then the old worker's final pass is
killed and goes back to the queue front, and the new call records. The call can't wait; the old
transcript can (it reruns after the call, from the saved audio).

A session that ends done gets a speakers pass (`ecoscribe --speakers DIR`, t0u.22) when
the speaker add-on is installed: a queued job like a file, run by meta `speakers:
pending`, never touching the session's status (the transcript is usable meanwhile). The pass
is the one job that may run while a call records (dictado-ngp): back-to-back calls held it for
hours, and it needs ~1 min and ~2.6 GB of GPU. Only when the GPU has room; else after the call.

While another heavy program or a full-screen app uses the graphics card (dictado-e3mn), no transcription runs on it: a
meeting's final pass is stopped once its audio is on disk and queued, a running job goes back to the queue
front, and nothing starts until GPU_CLEAR_S after that program was last seen. A call still records (it can't wait),
and there is no CPU fallback: large-v3 on the CPU would take far longer and load the CPU that program needs too.
"""
from __future__ import annotations

import json
import logging
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from . import sessions
from .diarize import gpu_room as _gpu_room  # platform/*/speakers.py: room for the speakers pass
from .ipc import PidProc, StopEvent as _StopEvent, attach_pid  # noqa: F401  (platform/*/procs.py)

log = logging.getLogger(__name__)
STATE = "meetings.json"
STOP_EVENT = "Local\\EcoscribeMeetingStop"
ROOM_EVERY_S = 30
QUIT_WAIT_S = 30  # Quit while a call records: how long it may wait for the audio files (dictado-7n9r)
LATER_IDLE_S = 120  # a save the user put off runs once nobody has touched the PC for this long (dictado-gzc3)
GPU_CLEAR_S = 120  # after a heavy program was last seen on the GPU, wait this long: an alt-tab doesn't restart a job


def _idle_seconds() -> float:
    from .winutil import idle_seconds  # platform/*/sysutil.py
    return idle_seconds()


def _gpu_taken(pids=()) -> str | None:
    from .winutil import gpu_taken_by  # platform/*/sysutil.py
    return gpu_taken_by(pids)


ACTIVE = {"new", "queued", "recording", "finalizing", "running", "downloading"}


def read_state(data_dir: Path) -> dict:
    try:
        return json.loads((Path(data_dir) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"meeting": None, "job": None, "queue": []}


def _default_spawn(args):
    from . import ipc
    return ipc.spawn(args)


class Controller:
    def __init__(self, data_dir: Path, cfg, spawn=_default_spawn, clock=time.time, on_change=None,
                 stop_event=None, attach=attach_pid, speakers_ok=None, speakers_room=_gpu_room,
                 idle=_idle_seconds, gpu_taken=_gpu_taken):
        self.data = Path(data_dir)
        self.data.mkdir(parents=True, exist_ok=True)
        self.root = sessions.root_dir(cfg.transcribe.root)
        self.spawn, self.clock, self.on_change = spawn, clock, on_change
        if speakers_ok is None:
            from . import diarize
            speakers_ok = lambda: diarize.available(cfg)  # noqa: E731  (checked each time: the add-on may be installed later)
        self.speakers_ok = speakers_ok
        self.speakers_room = speakers_room  # () -> bool: GPU room for the pass next to a call
        self._room_at: tuple[float, bool] | None = None  # (when, answer): nvidia-smi at most every ROOM_EVERY_S
        self.idle = idle  # () -> seconds since the last key or mouse input
        self.later: list[Path] = []  # saves the user put off: they run when the PC is idle (dictado-gzc3)
        self._idle_at: tuple[float, bool] | None = None  # (when, idle enough): asked at most every ROOM_EVERY_S
        self.gpu_taken = gpu_taken  # (skip pids) -> why a heavy program holds the GPU, or None (dictado-e3mn)
        self._gpu_at: float | None = None  # when it was last asked: at most every ROOM_EVERY_S
        self._gpu_why: str | None = None  # the heavy program's reason, kept until GPU_CLEAR_S after the last sighting
        self._gpu_seen = 0.0
        self._final_asked: Path | None = None  # the final pass already given its fresh check
        self._waiting: set[Path] = set()  # sessions whose meta says waits: gpu
        self.calendar = None  # calendar_ics.CalendarFeed: names a meeting from the event happening now (t0u.35)
        self.name_now = None  # () -> str | None: the Meet tab's event name, when the calendar has none (dictado-4ar)
        self._stop_ev = stop_event if stop_event is not None else _StopEvent()
        self._lock = threading.RLock()
        self.meeting: dict | None = None  # dir, app, lang, started, proc, stopping
        self.job: dict | None = None  # dir, proc, kind (transcribe | speakers)
        # a call that starts while the last meeting is still saving: its session waits here and
        # records as soon as the old worker's audio is on disk (never two meeting workers at once)
        self.next_meeting: dict | None = None  # dir, app, lang
        self.queue: list[Path] = []
        self._last: dict | None = None
        self._closed = False  # set by shutdown(): no new worker starts
        self._restore(read_state(self.data), attach)
        with self._lock:
            self._next()
            self._publish()

    # -- restore after a restart ------------------------------------------------------------
    def _restore(self, st: dict, attach) -> None:
        self.queue = [Path(d) for d in st.get("queue") or [] if Path(d).is_dir()]
        self.later = [Path(d) for d in st.get("later") or []
                      if Path(d).is_dir() and Path(d) not in self.queue and self._meta_status(Path(d)) in ACTIVE]
        self._waiting = set(self.queue) | set(self.later)  # an old waits: gpu is asked again, not trusted
        self._set_waits(None)
        m = st.get("meeting")
        if m and Path(m["dir"]).is_dir():
            proc = attach(m.get("pid"))
            if proc is not None and proc.poll() is None:
                self.meeting = {"dir": Path(m["dir"]), "app": m.get("app"), "lang": m.get("lang"),
                                "started": m.get("started"), "proc": proc, "stopping": m.get("status") == "stopping"}
                log.info("adopted meeting worker pid=%s %s", proc.pid, m["dir"])
            else:  # killed mid-call (an install, a crash): transcribe what was recorded
                self._recover_or_fail(Path(m["dir"]), "Ecoscribe closed during the call")
        nm = st.get("next_meeting")
        if nm and Path(nm["dir"]).is_dir():
            if self.meeting is not None and self.meeting["stopping"]:  # still waiting its turn
                self.next_meeting = {"dir": Path(nm["dir"]), "app": nm.get("app"), "lang": nm.get("lang")}
            else:  # the old worker is gone and the call may be over: don't record a stale call
                self._mark_failed(Path(nm["dir"]), "Ecoscribe restarted before recording started")
        j = st.get("job")
        if j and Path(j["dir"]).is_dir():
            proc = attach(j.get("pid"))
            if proc is not None and proc.poll() is None:
                self.job = {"dir": Path(j["dir"]), "proc": proc, "kind": self._kind(Path(j["dir"]))}
                log.info("adopted job worker pid=%s %s", proc.pid, j["dir"])
            elif sessions.read_meta(j["dir"]).get("status") != "done" or self._kind(Path(j["dir"])) == "speakers":
                self._requeue_front(Path(j["dir"]))

    # -- public API (any thread) ------------------------------------------------------------
    def _event_now(self, app: str | None):
        """The calendar event this call belongs to, or None. Never fails a meeting."""
        if self.calendar is None:
            return None
        try:
            from datetime import timezone
            return self.calendar.lookup(datetime.fromtimestamp(self.clock(), timezone.utc), app)
        except Exception:
            log.exception("calendar lookup failed; default title")
            return None

    def _name_now(self, app: str | None) -> str | None:
        """A browser call's name from its Meet tab, or None. Never fails a meeting."""
        from .detect import BROWSERS
        if self.name_now is None or (app is not None and app not in BROWSERS):
            return None
        try:
            name = self.name_now()
        except Exception:
            log.exception("Meet tab name failed; default title")
            return None
        if name:
            log.info("meeting named from the Meet tab")
        return name or None

    def _create(self, title: str, lang: str, ev) -> Path:
        d = sessions.create(ev.title if ev is not None else title, lang, "meeting", self.root)
        if ev is not None:
            from .calendar_ics import meta_info
            sessions.write_meta(d, calendar=meta_info(ev))
            log.info("meeting named from the calendar (%d attendees)", len(ev.attendees))
            from . import autotags
            autotags.apply_one(d, self.data)  # dictado-fnnr: the user's auto-tag rules
        return d

    def start_meeting(self, lang: str, title: str = "Meeting", app: str | None = None) -> Path:
        ev = self._event_now(app) if title == "Meeting" else None  # outside the lock: reads a file
        if ev is None and title == "Meeting":
            title = self._name_now(app) or title
        with self._lock:
            if self.meeting is not None and not self.meeting["stopping"]:
                log.info("meeting already running: %s", self.meeting["dir"])
                return self.meeting["dir"]
            if self.meeting is not None:  # the last one is still saving: this call waits its turn
                if self.next_meeting is None:
                    d = self._create(title, lang, ev)
                    sessions.write_meta(d, status="queued")
                    self.next_meeting = {"dir": d, "app": app, "lang": lang}
                    log.info("meeting %s waits for %s to finish saving", d, self.meeting["dir"])
                    self._publish()
                d = self.next_meeting["dir"]
                self._hand_over()
                return d
            return self._spawn_meeting(self._create(title, lang, ev), lang, app)

    def _spawn_meeting(self, d: Path, lang: str, app: str | None) -> Path:
        """Lock held. Kill a running job (a call can't wait), then start recording into d. A speakers
        pass keeps running when the GPU has room for the call too (dictado-ngp)."""
        if self.job is not None and self.job.get("kind") == "speakers" and self._room(fresh=True):
            log.info("meeting starts next to the speakers pass of %s", self.job["dir"])
        elif self.job is not None:  # the job restarts after the meeting
            jd = self.job["dir"]
            log.info("meeting starts: killing %s job %s, back to the queue front", self.job.get("kind"), jd)
            self._kill(self.job["proc"])
            self.job = None
            self._requeue_front(jd)
        if app:
            try:
                sessions.write_meta(d, app=app)  # "App: Signal" in Copy for Claude, and findable later
            except Exception:
                log.exception("app not written for %s", d)
        self._stop_ev.reset()  # a set event left by the last meeting would stop this one at once
        try:
            proc = self.spawn(["--meeting", str(d)])
        except Exception as e:
            log.exception("meeting worker did not start")
            self._mark_failed(d, f"couldn't start: {e}")
            self._next()
            self._publish()
            return d
        self.meeting = {"dir": d, "app": app, "lang": lang,
                        "started": datetime.fromtimestamp(self.clock()).isoformat(timespec="seconds"),
                        "proc": proc, "stopping": False}
        log.info("meeting started lang=%s app=%s %s pid=%s", lang, app, d, getattr(proc, "pid", None))
        self._publish()
        return d

    def set_app(self, app: str) -> bool:
        """A meeting started by hand with no call app yet joins the call the detector just saw:
        the call's end stops it, like one started during the call."""
        with self._lock:
            if self.meeting is None or self.meeting["stopping"] or self.meeting["app"] or not app:
                return False
            sessions.write_meta(self.meeting["dir"], app=app)
            self.meeting["app"] = app
            log.info("meeting joins the %s call %s", app, self.meeting["dir"])
            self._publish()
            return True

    def set_lang(self, lang: str) -> bool:
        """Switch the recording meeting's language: live chunks from now on, and the final pass."""
        with self._lock:
            if self.meeting is None or self.meeting["stopping"]:
                return False
            sessions.write_meta(self.meeting["dir"], lang=lang)
            self.meeting["lang"] = lang
            log.info("meeting language -> %s %s", lang, self.meeting["dir"])
            self._publish()
            return True

    def stop_meeting(self) -> None:
        with self._lock:
            if self.next_meeting is not None and (self.meeting is None or self.meeting["stopping"]):
                d = self.next_meeting.pop("dir")
                self.next_meeting = None
                log.info("waiting meeting %s cancelled before it recorded", d)
                try:
                    sessions.delete(d)
                except OSError:
                    log.exception("could not remove %s", d)
                self._publish()
                return
            if self.meeting is None or self.meeting["stopping"]:
                return
            d = self.meeting["dir"]
            try:
                (d / "stop").write_text("", encoding="utf-8")
            except OSError:
                log.exception("stop file not written; the event still stops it")
            self._stop_ev.set()
            self.meeting["stopping"] = True
            log.info("meeting stop requested %s", d)
            self._publish()

    def discard_meeting(self, expected: Path | str | None = None) -> bool:
        """Never for <App> on the meeting chip (dictado-p49p.5): the recording meeting ends now and is thrown away,
        its worker killed, its session folder removed, no transcript. Only while it records, and only the meeting in
        `expected` (the one the chip showed) when given; a saving one keeps its save. The queue stays as it was.
        True when something was thrown away."""
        with self._lock:
            m = self.meeting
            if m is None or m["stopping"] or (expected is not None and Path(expected) != Path(m["dir"])):
                return False
            d = m["dir"]
            log.info("meeting thrown away by the user %s", d)
            self._kill(m["proc"])
            self.meeting = None
            self._stop_ev.reset()
            try:
                sessions.delete(d)
            except OSError:
                log.exception("could not remove %s", d)
                shutil.rmtree(d, ignore_errors=True)
            if self.next_meeting is not None:  # never while one records; kept as stop_meeting's reap would
                nm, self.next_meeting = self.next_meeting, None
                self._spawn_meeting(nm["dir"], nm["lang"], nm["app"])
            self._publish()
            return True

    def save_later(self) -> bool:
        """The user stops a meeting's save (dictado-gzc3): its final pass ends now and runs again on its own
        once the PC is idle; the live text stays readable meanwhile. False when no meeting is saving."""
        with self._lock:
            if self.meeting is None or not self.meeting["stopping"]:
                return False
            self.meeting["later"] = True
            log.info("save of %s put off until the PC is idle", self.meeting["dir"])
            self._defer()
            self._publish()
            return True

    def shutdown(self, wait_s: float = QUIT_WAIT_S, sleep=time.sleep) -> None:
        """Quit (dictado-7n9r): no worker outlives the app, so a quit frees the GPU at once. A call
        still recording first gets up to wait_s to finish its audio files; then every worker is
        killed and its session goes back to the queue front, so the next start transcribes it."""
        with self._lock:
            self._closed = True  # the 1 s poll may still fire: it starts nothing from now on
            self.stop_meeting()  # a waiting call is cancelled; a recording one starts saving
            m = self.meeting
        if m is not None:
            end = self.clock() + wait_s
            while (m["proc"].poll() is None and self._meta_status(m["dir"]) not in ("finalizing", "done", "failed")
                   and self.clock() < end):
                sleep(0.25)
        with self._lock:
            self.next_meeting = None
            if self.meeting is not None:
                d, proc, later = self.meeting["dir"], self.meeting["proc"], self.meeting.get("later")
                self.meeting = None
                if proc.poll() is None:
                    log.info("quit: stopping the meeting worker of %s", d)
                    self._kill(proc)
                # unfinished with audio: queued for the next start; nothing recorded: failed; done: left alone
                self._recover_or_fail(d, "Ecoscribe quit before the transcript was written")
                if later and d in self.queue:  # the user put this save off: it still waits for an idle PC
                    self.queue.remove(d)
                    self.later.append(d)
                self._after_done(d)
            if self.job is not None:
                jd, proc, kind = self.job["dir"], self.job["proc"], self.job.get("kind")
                self.job = None
                rc = proc.poll()
                if rc is None:
                    log.info("quit: stopping the %s job of %s", kind, jd)
                    self._kill(proc)
                    try:
                        m = sessions.read_meta(jd)
                    except Exception:
                        m = {}
                    if kind == "speakers" and m.get("speakers") in ("pending", "running"):
                        self._requeue_front(jd)
                    elif kind != "speakers" and m.get("status") in ACTIVE:
                        self._requeue_front(jd)
                    elif kind != "speakers":
                        self._after_done(jd)  # it finished as quit came: only its speakers pass is left
                elif kind == "speakers":
                    self._speakers_reaped(jd, rc)
                else:
                    self._reaped(jd, rc, "the transcription")
            self._publish()

    def enqueue_file(self, path: Path, lang: str, title: str | None = None) -> Path:
        d = sessions.import_file(Path(path), lang, self.root, title=title)  # copy outside the lock
        with self._lock:
            sessions.write_meta(d, status="queued")
            self.queue.append(d)
            log.info("queued %s lang=%s", d, lang)
            self._next()
            self._publish()
        return d

    def poll(self) -> None:
        """Call every second: reap finished or dead workers, start the next job."""
        with self._lock:
            if self._closed:  # quitting: shutdown() owns the workers now
                return
            self._hand_over()
            self._defer()
            self._gpu_wait()
            if self.meeting is not None:
                rc = self.meeting["proc"].poll()
                if rc is not None:
                    d = self.meeting["dir"]
                    log.info("worker for %s exited rc=%s status=%s", d, rc, self._meta_status(d))
                    self._recover_or_fail(d, f"the recording stopped unexpectedly (code {rc})")
                    self._after_done(d)
                    self.meeting = None
                    self._stop_ev.reset()
                    if self.next_meeting is not None:
                        nm, self.next_meeting = self.next_meeting, None
                        self._spawn_meeting(nm["dir"], nm["lang"], nm["app"])
            if self.job is not None:
                rc = self.job["proc"].poll()
                if rc is not None:
                    jd, kind = self.job["dir"], self.job.get("kind")
                    self.job = None
                    if kind == "speakers":
                        self._speakers_reaped(jd, rc)
                    else:
                        self._reaped(jd, rc, "the transcription")
                        self._after_done(jd)
            self._next()
            self._publish()

    def sweep(self, sweeper, also=(), reading=None) -> None:
        """Call after poll(): one short step of the keep times (keep.Sweeper, dictado-8db4), the only thing that deletes a
        meeting for its age. Under the lock, so no call starts and no job is queued in between; everything of ours in use
        is left alone, and the folders in `also` (the summary worker's) and the ones `reading` () names (the search
        index's) too. By folder name: a restored queue may spell the recordings folder another way."""
        with self._lock:
            if self._closed:
                return
            mine = [w["dir"] for w in (self.meeting, self.next_meeting, self.job) if w] + self.queue + self.later
            try:
                sweeper.tick({Path(d).name for d in [*mine, *also]}, reading)
            except Exception:
                log.exception("keep times: this step failed, nothing more is deleted in it")

    def levels(self) -> tuple[float, float] | None:
        """(mic, system) of the recording meeting from the worker's levels.json, or None
        when unknown (no meeting, no file yet, or stale: a stuck worker is not silence)."""
        with self._lock:
            d = self.meeting["dir"] if self.meeting else None
        if d is None:
            return None
        try:
            lv = json.loads((d / "levels.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if self.clock() - float(lv.get("t", 0)) > 10:
            return None
        return float(lv["mic"]), float(lv["system"])

    def state(self) -> dict:
        with self._lock:
            m = j = None
            if self.meeting is not None:
                d = self.meeting["dir"]
                meta_status = self._meta_status(d)
                status = ("finalizing" if meta_status == "finalizing" else
                          "stopping" if self.meeting["stopping"] else "recording")
                m = {"dir": str(d), "app": self.meeting["app"], "lang": self.meeting["lang"],
                     "started": self.meeting["started"], "status": status,
                     "pid": getattr(self.meeting["proc"], "pid", None)}
            nxt = None
            if self.next_meeting is not None:
                nxt = {"dir": str(self.next_meeting["dir"]), "app": self.next_meeting["app"],
                       "lang": self.next_meeting["lang"], "status": "waiting"}
            if self.job is not None:
                j = {"dir": str(self.job["dir"]), "pct": self._pct(self.job["dir"]),
                     "pid": getattr(self.job["proc"], "pid", None), "kind": self.job.get("kind", "transcribe")}
            return {"meeting": m, "job": j, "queue": [str(d) for d in self.queue], "next_meeting": nxt,
                    "later": [str(d) for d in self.later], "gpu_taken": self._gpu_why}

    # -- internals (lock held) --------------------------------------------------------------
    def _hand_over(self) -> None:
        """A call waits for a meeting that is saving: once the old worker's audio files are done
        (finalizing), kill its final pass, queue that pass at the front and record the new call."""
        if self.next_meeting is None or self.meeting is None or not self.meeting["stopping"]:
            return
        if self.meeting.get("later"):
            return  # put off by the user: _defer keeps it for an idle PC and starts the call
        old = self.meeting["dir"]
        if self._meta_status(old) != "finalizing" or self.meeting["proc"].poll() is not None:
            return  # still finishing its FLACs (or just exited: poll reaps it)
        log.info("a call waits: final pass of %s stopped, it reruns after the call", old)
        self._kill(self.meeting["proc"])
        self.meeting = None
        self._requeue_front(old)
        self._stop_ev.reset()
        nm, self.next_meeting = self.next_meeting, None
        self._spawn_meeting(nm["dir"], nm["lang"], nm["app"])

    def _defer(self) -> None:
        """Lock held. A save the user put off: once the worker's audio files are done (finalizing), kill its
        final pass and keep the meeting for later. A waiting call starts now."""
        if self.meeting is None or not self.meeting.get("later") or not self.meeting["stopping"]:
            return
        d = self.meeting["dir"]
        if self._meta_status(d) != "finalizing" or self.meeting["proc"].poll() is not None:
            return  # still finishing its FLACs (or just exited: poll reaps it)
        log.info("final pass of %s stopped by the user: it runs when the PC is idle", d)
        self._kill(self.meeting["proc"])
        self.meeting = None
        self._stop_ev.reset()
        self._requeue_front(d)  # queued, its progress cleared
        self.queue.remove(d)
        self.later.append(d)
        if self.next_meeting is not None:
            nm, self.next_meeting = self.next_meeting, None
            self._spawn_meeting(nm["dir"], nm["lang"], nm["app"])

    def _pc_idle(self) -> bool:
        now = self.clock()
        if self._idle_at is None or now - self._idle_at[0] >= ROOM_EVERY_S:
            try:
                ok = float(self.idle()) >= LATER_IDLE_S
            except Exception:
                log.exception("idle check failed: the put-off save runs now")
                ok = True
            self._idle_at = (now, ok)
        return self._idle_at[1]

    def _own_pids(self) -> set:
        """Our workers' pids: they never count as the program holding the GPU."""
        return {p for p in (getattr(w["proc"], "pid", None) for w in (self.meeting, self.job) if w) if p}

    def _gpu_held(self, fresh: bool = False) -> str | None:
        """Lock held. Why a heavy program holds the GPU, or None. Asked at most every ROOM_EVERY_S (or now, when fresh),
        and still held until GPU_CLEAR_S after it was last seen."""
        now = self.clock()
        if fresh or self._gpu_at is None or now - self._gpu_at >= ROOM_EVERY_S:
            self._gpu_at = now
            try:
                why = self.gpu_taken(self._own_pids())
            except Exception:
                log.exception("GPU check failed: transcriptions run as usual")
                why = None
            if why:
                if self._gpu_why is None:
                    log.info("the GPU is taken (%s): transcriptions wait until it is free", why)
                self._gpu_why, self._gpu_seen = why, now
            elif self._gpu_why is not None and now - self._gpu_seen >= GPU_CLEAR_S:
                log.info("the GPU is free again (%s is gone): waiting transcriptions start", self._gpu_why)
                self._gpu_why = None
                self._set_waits(None)
        return self._gpu_why

    def _set_waits(self, value: str | None) -> None:
        """Lock held. waits: gpu on every queued transcription (the window says why it waits), or clear it."""
        dirs = [d for d in self.queue + self.later if d not in self._waiting and self._kind(d) == "transcribe"] \
            if value else list(self._waiting)
        for d in dirs:
            try:
                if value or sessions.read_meta(d).get("waits") is not None:
                    sessions.write_meta(d, waits=value)
            except Exception:
                log.exception("could not mark %s waits=%s", d, value)
        self._waiting = self._waiting | set(dirs) if value else set()

    def _gpu_wait(self) -> None:
        """Lock held, each poll (dictado-e3mn). A heavy program holds the GPU: a meeting's final pass (its audio on disk)
        and a running job are stopped and queued at the front; they rerun from the saved audio once it's free.
        A recording call is never touched."""
        m = self.meeting
        final = (m is not None and m["stopping"] and not m.get("later") and m["proc"].poll() is None
                 and self._meta_status(m["dir"]) == "finalizing")
        job = self.job is not None and self.job["proc"].poll() is None
        if not final and not job:
            return
        fresh = final and self._final_asked != m["dir"]  # the moment the pass starts: ask now, not in 30 s
        if final:
            self._final_asked = m["dir"]
        why = self._gpu_held(fresh)
        if not why:
            return
        if final:
            d = m["dir"]
            log.info("final pass of %s put off: %s; it runs once the GPU is free", d, why)
            self._kill(m["proc"])
            self.meeting = None
            self._stop_ev.reset()
            self._requeue_front(d)
            if self.next_meeting is not None:
                nm, self.next_meeting = self.next_meeting, None
                self._spawn_meeting(nm["dir"], nm["lang"], nm["app"])
        if job:
            jd, kind = self.job["dir"], self.job.get("kind", "transcribe")
            log.info("%s job %s put off: %s; it reruns once the GPU is free", kind, jd, why)
            self._kill(self.job["proc"])
            self.job = None
            self._requeue_front(jd)
        self._set_waits("gpu")

    def _next(self) -> None:
        if (not self._closed and self.job is None and not self.queue and self.meeting is None and self.later
                and self._pc_idle() and not self._gpu_held()):
            d = self.later.pop(0)
            log.info("the PC is idle: the put-off save of %s runs", d)
            self.queue.append(d)
        while not self._closed and self.job is None and self.queue:
            if self.meeting is None:
                d = self.queue[0]
            else:  # a call records: only a speakers pass, and only with room on the GPU (dictado-ngp)
                d = next((q for q in self.queue if self._kind(q) == "speakers"), None)
                if d is None or not self._room():
                    return
            if self._gpu_held():  # a heavy program holds the GPU (dictado-e3mn): everything waits for it
                self._set_waits("gpu")
                return
            self.queue.remove(d)
            if d in self._waiting:
                self._waiting.discard(d)
                try:
                    sessions.write_meta(d, waits=None)
                except Exception:
                    log.exception("could not clear waits of %s", d)
            kind = self._kind(d)
            try:
                proc = self.spawn([f"--{kind}", str(d)])
            except Exception as e:
                log.exception("job worker did not start for %s", d)
                if kind == "speakers":
                    self._speakers_reaped(d, None, f"couldn't start: {e}")
                else:
                    self._mark_failed(d, f"couldn't start: {e}")
                continue
            self.job = {"dir": d, "proc": proc, "kind": kind}
            log.info("%s job started %s pid=%s", kind, d, getattr(proc, "pid", None))

    def _room(self, fresh: bool = False) -> bool:
        now = self.clock()
        if fresh or self._room_at is None or now - self._room_at[0] >= ROOM_EVERY_S:
            try:
                ok = bool(self.speakers_room())
            except Exception:
                log.exception("GPU room check failed")
                ok = False
            self._room_at = (now, ok)
        return self._room_at[1]

    def _reaped(self, d: Path, rc: int, what: str) -> None:
        status = self._meta_status(d)
        log.info("worker for %s exited rc=%s status=%s", d, rc, status)
        if status != "done":
            self._mark_failed(d, f"{what} ended before finishing (code {rc})")

    def _kind(self, d: Path) -> str:
        """speakers when the session is done and only its speakers pass is left, else transcribe."""
        try:
            m = sessions.read_meta(d)
        except Exception:
            return "transcribe"
        return "speakers" if m.get("status") == "done" and m.get("speakers") in ("pending", "running") else "transcribe"

    def _after_done(self, d: Path) -> None:
        """A transcript just finished: queue its speakers pass (front: it's short) if the add-on is there."""
        try:
            m = sessions.read_meta(d)
            if m.get("status") != "done" or m.get("speakers") is not None or not self.speakers_ok():
                return
            sessions.write_meta(d, speakers="pending")
        except Exception:
            log.exception("speakers pass not queued for %s", d)
            return
        if d not in self.queue:
            self.queue.insert(0, d)
        log.info("speakers pass queued %s", d)

    def _speakers_reaped(self, d: Path, rc, error: str | None = None) -> None:
        try:
            if sessions.read_meta(d).get("speakers") in ("pending", "running"):
                sessions.write_meta(d, speakers="failed", speakers_error=error or f"the speakers pass ended early (code {rc})")
        except Exception:
            log.exception("could not mark the speakers pass of %s", d)

    def _recover_or_fail(self, d: Path, why: str) -> None:
        """A meeting whose worker died before finishing: if it left audio, its final pass
        (transcript + Me / Others) runs as the next job; otherwise it is failed. A finished
        or already failed session is left alone, so a recovery that fails is not retried."""
        if self._meta_status(d) not in ACTIVE:
            return
        mix = d / "audio" / "mix.flac"
        try:
            has_audio = mix.stat().st_size > 0
        except OSError:
            has_audio = False
        if not has_audio:
            self._mark_failed(d, f"{why}, nothing was recorded")
            return
        try:
            sessions.write_meta(d, recovered=why)
        except Exception:
            log.exception("could not mark %s recovered", d)
        log.info("recovering %s (%s): final pass on what was recorded", d, why)
        self._requeue_front(d)

    def _requeue_front(self, d: Path) -> None:
        try:
            if self._kind(d) == "speakers":  # the transcript is done: only the pass goes back
                sessions.write_meta(d, speakers="pending")
            else:
                (d / "progress.json").unlink(missing_ok=True)
                sessions.write_meta(d, status="queued")
        except Exception:
            log.exception("could not mark %s queued", d)
        if d in self.queue:
            self.queue.remove(d)
        self.queue.insert(0, d)

    @staticmethod
    def _kill(proc) -> None:
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            log.exception("kill failed")

    @staticmethod
    def _mark_failed(d: Path, error: str) -> None:
        try:
            if Controller._meta_status(d) in ACTIVE:
                sessions.write_meta(d, status="failed", error=error)
        except Exception:
            log.exception("could not mark %s failed", d)

    @staticmethod
    def _meta_status(d: Path) -> str | None:
        try:
            return sessions.read_meta(d).get("status")
        except Exception:
            return None

    @staticmethod
    def _pct(d: Path) -> int:
        try:
            return int(json.loads((Path(d) / "progress.json").read_text(encoding="utf-8")).get("pct", 0))
        except (OSError, ValueError, TypeError):
            return 0

    def _publish(self) -> None:
        st = self.state()
        if st == self._last:
            return
        self._last = st
        try:
            path = self.data / STATE
            sessions._write_json(path, st)
        except OSError:
            log.exception("meetings.json not written")
        if self.on_change:
            try:
                self.on_change(st)
            except Exception:
                log.exception("on_change failed")
