"""Meeting/job controller: one worker at a time, with a fake spawn."""
import json
from pathlib import Path
from types import SimpleNamespace

from ecoscribe import meetings, sessions
from ecoscribe.config import Config


class FakeProc:
    _pid = 1000

    def __init__(self, args):
        FakeProc._pid += 1
        self.pid, self.args, self.rc, self.killed = FakeProc._pid, list(args), None, False

    def poll(self):
        return self.rc

    def kill(self):
        self.killed, self.rc = True, -9

    def wait(self, timeout=None):
        return self.rc


class Spawner:
    def __init__(self):
        self.procs = []

    def __call__(self, args):
        p = FakeProc(args)
        self.procs.append(p)
        return p

    def alive(self):
        return [p for p in self.procs if p.rc is None]


class Event:
    def __init__(self):
        self.set_n, self.reset_n = 0, 0

    def set(self):
        self.set_n += 1

    def reset(self):
        self.reset_n += 1


def make(tmp_path, attach=None, speakers=False, room=False, idle=None, clock=None, gpu=None):
    cfg = Config()
    cfg.transcribe.root = str(tmp_path / "tr")
    sp, ev = Spawner(), Event()
    changes = []
    extra = {"clock": clock} if clock else {}
    c = meetings.Controller(tmp_path / "data", cfg, spawn=sp, on_change=changes.append, stop_event=ev,
                            attach=attach or (lambda pid: None), speakers_ok=lambda: speakers,
                            speakers_room=room if callable(room) else (lambda: room),
                            idle=idle or (lambda: 0.0), gpu_taken=gpu or (lambda pids=(): None), **extra)
    return c, sp, ev, changes


def audio(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"x")
    return p


def finish(proc, d, status="done"):
    sessions.write_meta(d, status=status)
    proc.rc = 0


def test_jobs_run_one_at_a_time_fifo(tmp_path):
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    b = c.enqueue_file(audio(tmp_path, "b.m4a"), "en", title="Bee")
    assert sessions.read_meta(b)["title"] == "Bee"
    assert [p.args for p in sp.procs] == [["--transcribe", str(a)]]
    assert sessions.read_meta(b)["status"] == "queued"
    assert c.state()["queue"] == [str(b)]
    c.poll()
    assert len(sp.procs) == 1  # a still runs
    finish(sp.procs[0], a)
    c.poll()
    assert [p.args for p in sp.procs][-1] == ["--transcribe", str(b)]
    assert len(sp.alive()) == 1
    finish(sp.procs[1], b)
    c.poll()
    assert c.state()["job"] is None and c.state()["queue"] == []


def test_meeting_while_job_runs_kills_and_requeues_job_at_front(tmp_path):
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    b = c.enqueue_file(audio(tmp_path, "b.m4a"), "sv")
    (a / "progress.json").write_text('{"pct": 40}', encoding="utf-8")
    m = c.start_meeting("sv", app="msteams")
    job = sp.procs[0]
    assert job.killed
    assert sp.procs[-1].args == ["--meeting", str(m)]
    assert len(sp.alive()) == 1
    assert c.state()["queue"] == [str(a), str(b)]
    assert sessions.read_meta(a)["status"] == "queued"
    assert not (a / "progress.json").exists()  # restarts from scratch
    st = c.state()["meeting"]
    assert st["dir"] == str(m) and st["app"] == "msteams" and st["lang"] == "sv"
    assert sessions.read_meta(m)["source"] == "meeting"
    c.poll()
    assert len(sp.procs) == 2  # no job while the meeting records
    finish(sp.procs[-1], m)
    c.poll()
    assert sp.procs[-1].args == ["--transcribe", str(a)]
    assert len(sp.alive()) == 1


def test_second_meeting_returns_running_dir(tmp_path):
    c, sp, _, _ = make(tmp_path)
    m = c.start_meeting("sv")
    assert c.start_meeting("en") == m
    assert len(sp.procs) == 1


def test_dead_worker_marks_failed_and_next_job_starts(tmp_path):
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    b = c.enqueue_file(audio(tmp_path, "b.m4a"), "sv")
    sp.procs[0].rc = 3  # crashed, meta still says running
    sessions.write_meta(a, status="running")
    c.poll()
    m = sessions.read_meta(a)
    assert m["status"] == "failed" and "3" in m["error"]
    assert sp.procs[-1].args == ["--transcribe", str(b)]


def test_dead_meeting_worker_marked_failed(tmp_path):
    c, sp, ev, _ = make(tmp_path)
    m = c.start_meeting("sv")
    sessions.write_meta(m, status="recording")
    sp.procs[0].rc = 1
    c.poll()
    assert sessions.read_meta(m)["status"] == "failed"
    assert c.state()["meeting"] is None


def test_stop_meeting_writes_stop_file_and_sets_event(tmp_path):
    c, sp, ev, _ = make(tmp_path)
    m = c.start_meeting("sv")
    assert ev.reset_n == 1  # a stale set event from the last meeting must not stop this one
    c.stop_meeting()
    assert (m / "stop").exists() and ev.set_n == 1
    assert c.state()["meeting"]["status"] == "stopping"
    c.stop_meeting()  # idempotent
    assert ev.set_n == 1
    finish(sp.procs[0], m)
    c.poll()
    assert c.state()["meeting"] is None


def test_stop_without_meeting_is_noop(tmp_path):
    c, _, ev, _ = make(tmp_path)
    c.stop_meeting()
    assert ev.set_n == 0


def test_state_file_round_trips_and_on_change(tmp_path):
    c, sp, _, changes = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    (a / "progress.json").write_text('{"pct": 42}', encoding="utf-8")
    c.poll()
    st = json.loads((tmp_path / "data" / "meetings.json").read_text(encoding="utf-8"))
    assert st["job"] == {"dir": str(a), "pct": 42, "pid": sp.procs[0].pid, "kind": "transcribe"}
    assert st == c.state()
    assert changes and changes[-1] == st
    assert meetings.read_state(tmp_path / "data") == st


def test_restart_adopts_running_worker_and_queue(tmp_path):
    """Saving Ajustes restarts the background app; the detached worker keeps going."""
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    b = c.enqueue_file(audio(tmp_path, "b.m4a"), "sv")
    m = c.start_meeting("sv", app="slack")
    meeting_proc = sp.procs[-1]
    c2, sp2, _, _ = make(tmp_path, attach=lambda pid: meeting_proc if pid == meeting_proc.pid else None)
    st = c2.state()
    assert st["meeting"]["dir"] == str(m) and st["meeting"]["app"] == "slack"
    assert st["queue"] == [str(a), str(b)]
    assert sp2.procs == []
    finish(meeting_proc, m)
    c2.poll()
    assert sp2.procs[-1].args == ["--transcribe", str(a)]


def test_restart_with_dead_pid_requeues_job(tmp_path):
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    c2, sp2, _, _ = make(tmp_path)  # attach finds nothing: the job's process is gone
    assert [p.args for p in sp2.procs] == [["--transcribe", str(a)]]


def test_spawn_failure_marks_failed_and_moves_on(tmp_path):
    cfg = Config()
    cfg.transcribe.root = str(tmp_path / "tr")
    calls = []

    def spawn(args):
        calls.append(args)
        if len(calls) == 1:
            raise OSError("no exe")
        return FakeProc(args)
    c = meetings.Controller(tmp_path / "data", cfg, spawn=spawn, stop_event=Event(), attach=lambda pid: None,
                            gpu_taken=lambda pids=(): None)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    b = c.enqueue_file(audio(tmp_path, "b.m4a"), "sv")
    assert sessions.read_meta(a)["status"] == "failed"
    assert c.state()["job"]["dir"] == str(b)


def test_a_call_while_the_last_meeting_saves_waits_then_records(tmp_path):
    c, sp, ev, _ = make(tmp_path)
    d1 = c.start_meeting("sv", app="msteams")
    c.stop_meeting()  # saving: the worker runs its final pass
    d2 = c.start_meeting("en", app="slack")
    assert d2 != d1 and len(sp.alive()) == 1  # never two meeting workers
    st = c.state()
    assert st["next_meeting"]["dir"] == str(d2) and st["next_meeting"]["status"] == "waiting"
    assert c.start_meeting("en", app="slack") == d2  # asking again doesn't stack a third
    finish(sp.procs[0], d1)
    c.poll()
    assert c.state()["meeting"]["dir"] == str(d2) and c.state()["meeting"]["status"] == "recording"
    assert sp.procs[-1].args == ["--meeting", str(d2)] and c.state()["next_meeting"] is None


def test_a_call_records_as_soon_as_the_last_meeting_has_its_audio(tmp_path):
    c, sp, ev, _ = make(tmp_path)
    d1 = c.start_meeting("sv", app="msteams")
    c.stop_meeting()
    d2 = c.start_meeting("en", app="slack")  # old worker still finishing its FLACs: wait
    assert c.state()["next_meeting"]["dir"] == str(d2) and len(sp.procs) == 1
    sessions.write_meta(d1, status="finalizing")  # audio on disk, the final pass runs
    c.poll()
    assert sp.procs[0].killed  # the old final pass stops: the call can't wait
    st = c.state()
    assert st["meeting"]["dir"] == str(d2) and st["meeting"]["status"] == "recording"
    assert st["next_meeting"] is None and st["queue"] == [str(d1)] and st["job"] is None
    assert sessions.read_meta(d1)["status"] == "queued"
    finish(sp.procs[-1], d2)
    c.poll()  # call over: the old meeting's final pass reruns from its audio
    assert sp.procs[-1].args == ["--transcribe", str(d1)]


def test_a_call_after_the_last_meeting_has_its_audio_records_at_once(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d1 = c.start_meeting("sv")
    c.stop_meeting()
    sessions.write_meta(d1, status="finalizing")
    d2 = c.start_meeting("en", app="slack")
    assert c.state()["meeting"]["dir"] == str(d2) and sp.procs[0].killed
    assert sp.procs[-1].args == ["--meeting", str(d2)]


def test_stopping_a_waiting_meeting_cancels_it(tmp_path):
    c, sp, ev, _ = make(tmp_path)
    d1 = c.start_meeting("sv")
    c.stop_meeting()
    d2 = c.start_meeting("sv")
    c.stop_meeting()  # the second call ended before the first finished saving
    assert not d2.exists() and c.state()["next_meeting"] is None
    finish(sp.procs[0], d1)
    c.poll()
    assert c.state()["meeting"] is None and len(sp.procs) == 1


def test_restart_keeps_or_fails_a_waiting_meeting(tmp_path):
    c, sp, _, _ = make(tmp_path)
    m1 = c.start_meeting("sv")
    c.stop_meeting()
    m2 = c.start_meeting("en", app="slack")
    proc = sp.procs[-1]
    c2, sp2, _, _ = make(tmp_path, attach=lambda pid: proc if pid == proc.pid else None)
    assert c2.state()["next_meeting"]["dir"] == str(m2)  # old worker still saving: m2 keeps waiting
    finish(proc, m1)
    c2.poll()
    assert sp2.procs[-1].args == ["--meeting", str(m2)]


def test_restart_after_the_old_worker_died_fails_the_waiting_meeting(tmp_path):
    c, sp, _, _ = make(tmp_path)
    c.start_meeting("sv")
    c.stop_meeting()
    m2 = c.start_meeting("en")
    c2, sp2, _, _ = make(tmp_path)  # nothing to adopt
    assert c2.state()["next_meeting"] is None and sessions.read_meta(m2)["status"] == "failed"
    assert not any(p.args == ["--meeting", str(m2)] for p in sp2.procs)


def test_switch_language_while_recording(tmp_path):
    c, sp, _, _ = make(tmp_path)
    assert not c.set_lang("en")  # nothing records
    d = c.start_meeting("sv")
    assert c.set_lang("en") and sessions.read_meta(d)["lang"] == "en" and c.state()["meeting"]["lang"] == "en"
    c.stop_meeting()
    assert not c.set_lang("el")  # saving: too late, the final pass already has its language


def killed_meeting(tmp_path, with_audio=True):
    """A meeting whose worker was killed mid-call (installer taskkill, crash): meta still
    says recording, the FLACs hold what was flushed."""
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("es", app="signal")
    sessions.write_meta(d, status="recording")
    if with_audio:
        (d / "audio" / "mix.flac").write_bytes(b"fLaC" + b"\0" * 64)
    return c, sp, d


def test_restart_recovers_a_killed_meeting_with_audio(tmp_path):
    _, _, d = killed_meeting(tmp_path)
    c2, sp2, _, _ = make(tmp_path)  # the worker is gone
    assert sp2.procs[-1].args == ["--transcribe", str(d)]  # final pass on what was recorded
    meta = sessions.read_meta(d)
    assert meta["recovered"] and meta["status"] == "queued"
    assert c2.state()["meeting"] is None and c2.state()["job"]["dir"] == str(d)


def test_restart_fails_a_killed_meeting_without_audio(tmp_path):
    _, _, d = killed_meeting(tmp_path, with_audio=False)
    c2, sp2, _, _ = make(tmp_path)
    assert sessions.read_meta(d)["status"] == "failed" and sp2.procs == []


def test_a_meeting_worker_that_dies_mid_call_is_recovered(tmp_path):
    c, sp, d = killed_meeting(tmp_path)
    sp.procs[0].rc = 1
    c.poll()
    assert sp.procs[-1].args == ["--transcribe", str(d)] and sessions.read_meta(d)["recovered"]
    assert c.state()["meeting"] is None


def test_a_failed_recovery_is_not_retried(tmp_path):
    c, sp, d = killed_meeting(tmp_path)
    sp.procs[0].rc = 1
    c.poll()
    finish(sp.procs[-1], d, status="failed")
    c.poll()
    assert len(sp.procs) == 2 and sessions.read_meta(d)["status"] == "failed"



# -- speakers pass (t0u.22) -------------------------------------------------------------------
def test_a_finished_meeting_gets_a_speakers_pass(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True)
    d = c.start_meeting("es", app="signal")
    c.stop_meeting()
    finish(sp.procs[0], d)
    c.poll()
    assert sp.procs[-1].args == ["--speakers", str(d)]
    meta = sessions.read_meta(d)
    assert meta["speakers"] == "pending" and meta["status"] == "done"  # the transcript is usable meanwhile
    assert c.state()["job"]["kind"] == "speakers"
    sessions.write_meta(d, speakers="done")
    sp.procs[-1].rc = 0
    c.poll()
    assert len(sp.procs) == 2 and c.state()["job"] is None  # once


def test_no_addon_no_speakers_pass(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=False)
    d = c.start_meeting("es")
    finish(sp.procs[0], d)
    c.poll()
    assert len(sp.procs) == 1 and "speakers" not in sessions.read_meta(d)


def test_an_import_gets_one_too_after_its_transcript(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    finish(sp.procs[0], a)
    c.poll()
    assert sp.procs[-1].args == ["--speakers", str(a)]


def test_a_call_kills_the_speakers_pass_which_reruns_after_without_touching_status(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    finish(sp.procs[0], a)
    c.poll()
    pass_proc = sp.procs[-1]
    m = c.start_meeting("en")
    assert pass_proc.killed and sessions.read_meta(a)["status"] == "done"
    assert sessions.read_meta(a)["speakers"] == "pending" and c.state()["queue"][0] == str(a)
    finish(sp.procs[-1], m)
    c.poll()
    assert sp.procs[-1].args == ["--speakers", str(m)]  # the call that just ended first, then the interrupted one
    sessions.write_meta(m, speakers="done")
    sp.procs[-1].rc = 0
    c.poll()
    assert sp.procs[-1].args == ["--speakers", str(a)]


# -- speakers pass during a call (dictado-ngp) ------------------------------------------------
def test_back_to_back_calls_get_their_speakers_pass_during_the_next_call(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True, room=True)
    a = c.start_meeting("en")
    c.stop_meeting()
    b = c.start_meeting("sv")  # the next call starts while the first one saves
    finish(sp.procs[0], a)
    c.poll()
    st = c.state()
    assert st["meeting"]["dir"] == str(b) and st["meeting"]["status"] == "recording"
    assert st["job"]["kind"] == "speakers" and sp.procs[-1].args == ["--speakers", str(a)]


def test_no_gpu_room_the_pass_waits_for_the_call(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True, room=False)
    a = c.start_meeting("en")
    c.stop_meeting()
    b = c.start_meeting("sv")
    finish(sp.procs[0], a)
    c.poll()
    assert c.state()["job"] is None and c.state()["queue"] == [str(a)]
    assert sessions.read_meta(a)["speakers"] == "pending"
    finish(sp.procs[-1], b)
    c.poll()  # the call that just ended goes first, then the one that waited
    assert sp.procs[-1].args == ["--speakers", str(b)] and c.state()["queue"] == [str(a)]


def test_a_transcription_job_still_waits_for_the_call(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True, room=True)
    m = c.start_meeting("en")
    f = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    c.poll()
    assert c.state()["job"] is None and c.state()["queue"] == [str(f)] and len(sp.procs) == 1


def test_a_call_leaves_a_running_speakers_pass_alone_when_there_is_room(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True, room=True)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    finish(sp.procs[0], a)
    c.poll()
    pass_proc = sp.procs[-1]
    c.start_meeting("en")
    assert not pass_proc.killed and c.state()["job"]["dir"] == str(a) and c.state()["meeting"]


def test_the_gpu_is_asked_at_most_every_30_s(tmp_path):
    asked = []
    c, sp, _, _ = make(tmp_path, speakers=True, room=lambda: asked.append(1) or False)
    t = [1000.0]
    c.clock = lambda: t[0]
    a = c.start_meeting("en")
    c.stop_meeting()
    c.start_meeting("sv")
    finish(sp.procs[0], a)
    for _ in range(10):
        c.poll()
    assert len(asked) == 1
    t[0] += meetings.ROOM_EVERY_S
    c.poll()
    assert len(asked) == 2


def test_a_failing_gpu_check_means_no_room(tmp_path):
    def boom():
        raise OSError("no nvidia-smi")
    c, sp, _, _ = make(tmp_path, speakers=True, room=boom)
    a = c.start_meeting("en")
    c.stop_meeting()
    c.start_meeting("sv")
    finish(sp.procs[0], a)
    c.poll()
    assert c.state()["job"] is None


def test_windows_gpu_room_reads_nvidia_smi_free_memory():
    from ecoscribe.platform.windows.speakers import gpu_room
    run = lambda free: (lambda *a, **k: SimpleNamespace(stdout=f"{free}\n"))  # noqa: E731
    assert gpu_room(run=run(4200)) is True
    assert gpu_room(run=run(1800)) is False

    def missing(*a, **k):
        raise FileNotFoundError("nvidia-smi")
    assert gpu_room(run=missing) is False


def test_a_speakers_worker_that_dies_marks_only_the_pass_failed(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    finish(sp.procs[0], a)
    c.poll()
    sp.procs[-1].rc = 1  # died with the pass still running
    c.poll()
    meta = sessions.read_meta(a)
    assert meta["status"] == "done" and meta["speakers"] == "failed" and len(sp.procs) == 2


def test_restart_requeues_a_pending_speakers_pass(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    finish(sp.procs[0], a)
    c.poll()
    c2, sp2, _, _ = make(tmp_path, speakers=True)  # the pass's process is gone
    assert sp2.procs[-1].args == ["--speakers", str(a)] and sessions.read_meta(a)["status"] == "done"


def test_the_call_app_is_written_into_the_session(tmp_path):
    """Copy for Claude said "App: Meeting" for a Signal call: meta never had the app (deep dive 2026-10-05)."""
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("es", app="signal")
    assert sessions.read_meta(d)["app"] == "signal"


def test_a_meeting_started_by_hand_takes_the_call_app_once(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("sv")
    assert c.set_app("chrome") and c.state()["meeting"]["app"] == "chrome"
    assert sessions.read_meta(d)["app"] == "chrome"
    assert not c.set_app("slack")  # it already belongs to a call
    c.stop_meeting()
    assert not c.set_app("zoom")


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def test_finish_later_stops_the_save_and_runs_it_when_the_pc_is_idle(tmp_path):
    """dictado-gzc3: the Saving card's Finish later. The final pass stops once the audio is on disk, the
    meeting waits (live text readable), and the pass reruns only after 2 minutes without input."""
    idle, clock = {"s": 5.0}, Clock()
    c, sp, _, _ = make(tmp_path, idle=lambda: idle["s"], clock=clock)
    assert c.save_later() is False  # nothing saving
    d = c.start_meeting("sv")
    assert c.save_later() is False  # still recording: Stop, not Finish later
    c.stop_meeting()
    assert c.save_later() is True
    c.poll()
    assert not sp.procs[0].killed  # its FLACs aren't written yet: the audio is never cut
    sessions.write_meta(d, status="finalizing")
    c.poll()
    assert sp.procs[0].killed and len(sp.procs) == 1  # the pass stopped, nothing restarted it
    st = c.state()
    assert st["meeting"] is None and st["job"] is None and st["queue"] == [] and st["later"] == [str(d)]
    assert sessions.read_meta(d)["status"] == "queued"
    clock.t += 60
    c.poll()
    assert len(sp.procs) == 1  # the user is at the PC: still waiting
    idle["s"] = meetings.LATER_IDLE_S + 1
    clock.t += meetings.ROOM_EVERY_S
    c.poll()
    assert sp.procs[-1].args == ["--transcribe", str(d)] and c.state()["later"] == []


def test_finish_later_with_a_call_waiting_records_the_call_and_keeps_the_save_for_later(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d1 = c.start_meeting("sv")
    c.stop_meeting()
    c.save_later()
    d2 = c.start_meeting("en", app="slack")
    sessions.write_meta(d1, status="finalizing")
    c.poll()
    st = c.state()
    assert st["meeting"]["dir"] == str(d2) and st["later"] == [str(d1)] and st["queue"] == []
    finish(sp.procs[-1], d2)
    c.poll()  # call over, but the user is active (idle 0 s): the put-off save still waits
    assert c.state()["later"] == [str(d1)] and c.state()["job"] is None


def test_a_put_off_save_survives_a_restart(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("sv")
    c.stop_meeting()
    c.save_later()
    sessions.write_meta(d, status="finalizing")
    c.poll()
    c2, sp2, _, _ = make(tmp_path)
    assert c2.state()["later"] == [str(d)] and sp2.procs == []


HEAVY = "Render.exe uses the graphics card"


class Heavy:
    """Who holds the GPU, as winutil.gpu_taken_by answers; records the pids it was told to skip."""
    def __init__(self, why=None):
        self.why, self.asked = why, []

    def __call__(self, pids=()):
        self.asked.append(set(pids))
        return self.why


def test_a_finished_call_waits_while_a_heavy_program_holds_the_gpu(tmp_path):
    """dictado-e3mn: a heavy program right after a call. The final pass is stopped once the audio is on disk, the
    meeting waits queued (that program keeps its video memory) and its transcript is made after it ends."""
    heavy, clock = Heavy(), Clock()
    c, sp, _, _ = make(tmp_path, gpu=heavy, clock=clock)
    d = c.start_meeting("sv")
    c.poll()
    assert heavy.asked == []  # a recording call is never checked or stopped: the call can't wait
    c.stop_meeting()
    heavy.why = HEAVY
    c.poll()
    assert not sp.procs[0].killed  # its FLACs aren't written yet: the audio is never cut
    sessions.write_meta(d, status="finalizing")
    c.poll()
    assert sp.procs[0].killed and len(sp.procs) == 1  # stopped at once (a fresh check), nothing restarted it
    assert sp.procs[0].pid in heavy.asked[-1]  # the meeting's own worker never counts as the heavy program
    st = c.state()
    assert st["meeting"] is None and st["job"] is None and st["queue"] == [str(d)] and st["gpu_taken"] == HEAVY
    m = sessions.read_meta(d)
    assert m["status"] == "queued" and m["waits"] == "gpu"
    clock.t += 600
    c.poll()
    assert len(sp.procs) == 1  # still gaming: still waiting
    heavy.why = None
    clock.t += meetings.ROOM_EVERY_S
    c.poll()
    assert len(sp.procs) == 1  # just ended (or an alt-tab): wait GPU_CLEAR_S after the last sighting
    clock.t += meetings.GPU_CLEAR_S
    c.poll()
    assert sp.procs[-1].args == ["--transcribe", str(d)]
    assert sessions.read_meta(d).get("waits") is None and c.state()["gpu_taken"] is None


def test_without_a_heavy_program_the_final_pass_runs_on(tmp_path):
    heavy = Heavy()
    c, sp, _, _ = make(tmp_path, gpu=heavy)
    d = c.start_meeting("sv")
    c.stop_meeting()
    sessions.write_meta(d, status="finalizing")
    c.poll()
    assert not sp.procs[0].killed and len(heavy.asked) == 1 and c.state()["meeting"]["dir"] == str(d)


def test_a_heavy_program_that_starts_during_the_final_pass_stops_it(tmp_path):
    heavy, clock = Heavy(), Clock()
    c, sp, _, _ = make(tmp_path, gpu=heavy, clock=clock)
    d = c.start_meeting("sv")
    c.stop_meeting()
    sessions.write_meta(d, status="finalizing")
    c.poll()
    heavy.why = HEAVY
    clock.t += 5
    c.poll()
    assert not sp.procs[0].killed  # asked at most every ROOM_EVERY_S
    clock.t += meetings.ROOM_EVERY_S
    c.poll()
    assert sp.procs[0].killed and c.state()["queue"] == [str(d)]


def test_a_file_job_waits_for_the_heavy_program_and_a_running_one_is_put_back(tmp_path):
    heavy, clock = Heavy(HEAVY), Clock()
    c, sp, _, _ = make(tmp_path, gpu=heavy, clock=clock)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    assert sp.procs == [] and sessions.read_meta(a)["waits"] == "gpu"
    heavy.why = None
    clock.t += meetings.GPU_CLEAR_S + meetings.ROOM_EVERY_S
    c.poll()
    assert sp.procs[-1].args == ["--transcribe", str(a)] and sessions.read_meta(a).get("waits") is None
    heavy.why = HEAVY
    clock.t += meetings.ROOM_EVERY_S
    c.poll()
    assert sp.procs[-1].killed and c.state()["job"] is None and c.state()["queue"] == [str(a)]
    assert sessions.read_meta(a)["status"] == "queued" and sessions.read_meta(a)["waits"] == "gpu"


def test_a_put_off_save_and_the_speakers_pass_wait_for_the_heavy_program_too(tmp_path):
    heavy, clock = Heavy(HEAVY), Clock()
    c, sp, _, _ = make(tmp_path, gpu=heavy, clock=clock, speakers=True, room=True, idle=lambda: 10_000.0)
    d = c.start_meeting("sv")
    c.stop_meeting()
    c.save_later()
    sessions.write_meta(d, status="finalizing")
    c.poll()
    assert c.state()["later"] == [str(d)] and len(sp.procs) == 1  # idle PC (a controller isn't input), heavy program on
    s = sessions.create("Done one", "sv", "meeting", tmp_path / "tr")
    sessions.write_meta(s, status="done", speakers="pending")
    c.queue.append(s)
    clock.t += meetings.ROOM_EVERY_S
    c.poll()
    assert len(sp.procs) == 1 and sessions.read_meta(s).get("waits") is None  # speakers: its own line says it waits


def test_a_broken_gpu_check_runs_the_transcription_as_before(tmp_path):
    def boom(pids=()):
        raise OSError("no counters")
    c, sp, _, _ = make(tmp_path, gpu=boom)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    assert sp.procs[-1].args == ["--transcribe", str(a)]


# -- Quit (dictado-7n9r): no worker keeps the GPU busy after Ecoscribe quits ------------------

def test_quit_stops_a_running_job_and_the_next_start_transcribes_it(tmp_path):
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    b = c.enqueue_file(audio(tmp_path, "b.m4a"), "sv")
    c.shutdown()
    assert sp.procs[0].killed and sp.alive() == []
    assert sessions.read_meta(a)["status"] == "queued"
    st = meetings.read_state(tmp_path / "data")
    assert st["job"] is None and st["queue"] == [str(a), str(b)]
    c.poll()  # the 1 s poll may still fire before the app is gone: nothing new starts
    assert sp.alive() == []
    c2, sp2, _, _ = make(tmp_path)
    assert [p.args for p in sp2.procs] == [["--transcribe", str(a)]]


def test_quit_stops_a_meetings_final_pass_and_the_next_start_reruns_it(tmp_path):
    c, sp, _, _ = make(tmp_path)
    q = c.enqueue_file(audio(tmp_path, "q.m4a"), "sv")
    c.start_meeting("sv", app="msteams")  # the queued file's job is killed and waits
    d = c.state()["meeting"]["dir"]
    c.stop_meeting()
    (Path(d) / "audio" / "mix.flac").write_bytes(b"fLaC" + b"\0" * 64)
    sessions.write_meta(Path(d), status="finalizing")  # call over: the worker transcribes on the GPU
    c.shutdown()
    assert sp.alive() == []
    st = meetings.read_state(tmp_path / "data")
    assert st["meeting"] is None and st["queue"] == [d, str(q)]
    assert sessions.read_meta(Path(d))["status"] == "queued"
    c2, sp2, _, _ = make(tmp_path)
    assert [p.args for p in sp2.procs] == [["--transcribe", d]]


def test_quit_while_recording_saves_the_audio_first_then_stops_the_worker(tmp_path):
    c, sp, ev, _ = make(tmp_path)
    d = c.start_meeting("sv", app="msteams")
    waits = []

    def sleep(s):  # the worker finishes its audio files while quit waits
        waits.append(s)
        (d / "audio" / "mix.flac").write_bytes(b"fLaC" + b"\0" * 64)
        sessions.write_meta(d, status="finalizing")
    c.shutdown(sleep=sleep)
    assert (d / "stop").exists() and ev.set_n == 1 and waits
    assert sp.procs[0].killed and sp.alive() == []
    assert meetings.read_state(tmp_path / "data")["queue"] == [str(d)]
    assert sessions.read_meta(d)["status"] == "queued"


def test_quit_while_recording_gives_up_waiting_and_still_stops_the_worker(tmp_path):
    c, sp, _, _ = make(tmp_path)
    t = [0.0]
    c.clock = lambda: t[0]
    d = c.start_meeting("sv")
    (d / "audio" / "mix.flac").write_bytes(b"fLaC" + b"\0" * 64)  # flushed so far

    def sleep(s):  # the worker never reports its audio done
        t[0] += s
    c.shutdown(wait_s=10, sleep=sleep)
    assert 10 <= t[0] < 12
    assert sp.procs[0].killed and sp.alive() == []
    assert meetings.read_state(tmp_path / "data")["queue"] == [str(d)]


def test_quit_stops_a_speakers_pass_and_the_next_start_runs_it_again(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    finish(sp.procs[0], a)
    c.poll()
    assert sp.procs[-1].args == ["--speakers", str(a)]
    c.shutdown()
    assert sp.alive() == []
    assert sessions.read_meta(a)["speakers"] == "pending" and sessions.read_meta(a)["status"] == "done"
    c2, sp2, _, _ = make(tmp_path, speakers=True)
    assert [p.args for p in sp2.procs] == [["--speakers", str(a)]]


def test_quit_with_nothing_running_changes_nothing(tmp_path):
    c, sp, _, _ = make(tmp_path)
    c.shutdown()
    assert sp.procs == [] and meetings.read_state(tmp_path / "data")["queue"] == []


def test_quit_while_recording_with_nothing_recorded_fails_the_meeting(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("sv")
    c.shutdown(wait_s=0)
    assert sp.alive() == []
    assert meetings.read_state(tmp_path / "data")["queue"] == []
    assert sessions.read_meta(d)["status"] == "failed"


def test_quit_leaves_a_finished_transcript_alone(tmp_path):
    """The worker wrote done and is still running its after-steps: stop it, never rerun the transcript."""
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("sv")
    c.stop_meeting()
    (d / "audio" / "mix.flac").write_bytes(b"fLaC" + b"\0" * 64)
    sessions.write_meta(d, status="done")
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    c.shutdown()
    assert sp.alive() == []
    assert sessions.read_meta(d)["status"] == "done"
    assert meetings.read_state(tmp_path / "data")["queue"] == [str(a)]


def test_quit_leaves_a_finished_file_job_alone(tmp_path):
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    sessions.write_meta(a, status="done")  # done, the worker still finishing up
    c.shutdown()
    assert sp.procs[0].killed and sessions.read_meta(a)["status"] == "done"
    assert meetings.read_state(tmp_path / "data")["queue"] == []


def test_quit_leaves_a_finished_speakers_pass_alone(tmp_path):
    c, sp, _, _ = make(tmp_path, speakers=True)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")
    finish(sp.procs[0], a)
    c.poll()
    sessions.write_meta(a, speakers="done")
    c.shutdown()
    assert sp.alive() == [] and sessions.read_meta(a)["speakers"] == "done"
    assert sessions.read_meta(a)["status"] == "done"
    assert meetings.read_state(tmp_path / "data")["queue"] == []


def test_quit_keeps_a_put_off_save_waiting_for_an_idle_pc(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("sv")
    c.stop_meeting()
    assert c.save_later() is True  # Finish later, before its audio files are done
    (d / "audio" / "mix.flac").write_bytes(b"fLaC" + b"\0" * 64)
    sessions.write_meta(d, status="finalizing")
    c.shutdown()
    assert sp.alive() == []
    st = meetings.read_state(tmp_path / "data")
    assert st["queue"] == [] and st["later"] == [str(d)]


# ---------- dictado-p49p.5: Never for <App> on the meeting chip throws the recording away ----------
def test_discard_meeting_throws_the_recording_away(tmp_path):
    c, sp, ev, _ = make(tmp_path)
    d = c.start_meeting("sv", app="signal")
    proc = sp.procs[-1]
    (d / "audio").mkdir(exist_ok=True)
    (d / "audio" / "mix.flac").write_bytes(b"x" * 10)  # something recorded already
    assert c.discard_meeting(d) is True
    assert proc.killed and proc.poll() is not None  # ended and reaped
    assert not d.exists()
    st = c.state()
    assert st["meeting"] is None and st["job"] is None and st["queue"] == [] and st["next_meeting"] is None
    for _ in range(3):
        c.poll()
    assert not d.exists() and len(sp.procs) == 1  # no transcript job, nothing came back
    again = meetings.Controller(tmp_path / "data", c_cfg(tmp_path), spawn=sp, stop_event=Event(),
                                attach=lambda pid: None, speakers_ok=lambda: False, gpu_taken=lambda pids=(): None)
    assert again.state()["meeting"] is None and again.state()["queue"] == [] and len(sp.procs) == 1


def c_cfg(tmp_path):
    cfg = Config()
    cfg.transcribe.root = str(tmp_path / "tr")
    return cfg


def test_discard_meeting_leaves_a_saving_meeting_alone(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("sv", app="signal")
    c.stop_meeting()
    assert c.discard_meeting(d) is False
    assert d.exists() and not sp.procs[-1].killed and c.state()["meeting"]["status"] == "stopping"


def test_discard_meeting_only_the_one_the_chip_showed(tmp_path):
    c, sp, _, _ = make(tmp_path)
    d = c.start_meeting("sv", app="slack")
    assert c.discard_meeting(tmp_path / "tr" / "another-meeting") is False
    assert d.exists() and not sp.procs[-1].killed and c.state()["meeting"]["status"] == "recording"
    c.stop_meeting()
    finish(sp.procs[-1], d)
    c.poll()
    assert c.discard_meeting(d) is False  # nothing records now


def test_discard_meeting_keeps_the_queue_as_it_was(tmp_path):
    c, sp, _, _ = make(tmp_path)
    a = c.enqueue_file(audio(tmp_path, "a.m4a"), "sv")  # a file job runs ...
    d = c.start_meeting("sv", app="signal")  # ... the call kills it and puts it back at the front
    assert c.state()["queue"] == [str(a)]
    assert c.discard_meeting(d) is True
    assert c.state()["queue"] == [str(a)] and a.exists()
    c.poll()  # the job runs again, as after any meeting
    assert c.state()["job"]["dir"] == str(a) and not d.exists()


# ---------- dictado-8db4: the keep times, through the controller ----------
class Clock:
    def __init__(self):
        from datetime import datetime
        self.t = datetime(2026, 6, 15, 12, 0).timestamp()

    def __call__(self):
        return self.t


def old_call(tmp_path, name, days=400, **meta):
    from datetime import datetime, timedelta
    d = sessions.create(name, "en", "meeting", tmp_path / "tr", now=datetime(2026, 6, 15, 12, 0) - timedelta(days=days))
    for f in ("mic", "system", "mix"):
        (d / "audio" / f"{f}.flac").write_bytes(b"x")
    (d / "transcript.json").write_text('{"segments": [{"t0": 0, "t1": 1, "text": "invented words", "speaker": "Me"}]}',
                                       encoding="utf-8")
    sessions.write_meta(d, **{"status": "done", **meta})
    return d


def keeping(tmp_path, clock, audio=0, transcripts=0):
    """The settings file with keep times and the yes for them, and the app's sweeper."""
    from ecoscribe import keep, tomlw
    cfg, path = c_cfg(tmp_path), tmp_path / "config.toml"
    cfg.meetings.keep_audio_days, cfg.meetings.keep_transcripts_days = audio, transcripts
    tomlw.save(cfg, path)
    (tmp_path / "data").mkdir(exist_ok=True)
    keep.write_yes(tmp_path / "data", cfg, tmp_path / "tr", list(keep.KINDS))
    return keep.Sweeper(tmp_path / "data", path, tmp_path / "tr", clock=clock)


def swept(c, sweeper, clock, **kw):
    n = sweeper.runs
    clock.t += 3601
    for _ in range(300):
        c.sweep(sweeper, **kw)
        if sweeper.runs > n:
            return sweeper.last
    raise AssertionError("the sweep never finished")


def all_files(d):
    return sorted(p.name for p in d.rglob("*") if p.is_file())


def test_a_sweep_leaves_everything_in_use_alone(tmp_path):
    """The recording, waiting, saving, running, queued and put-off ones, whatever their meta says, next to an idle old
    call that does go."""
    clock = Clock()
    sweeper = keeping(tmp_path, clock, audio=7, transcripts=30)
    c, _, _, _ = make(tmp_path, clock=clock, speakers=True)
    used = {n: old_call(tmp_path, n) for n in ("recording", "waiting", "job", "queued", "later")}
    proc = FakeProc([])
    c.meeting = {"dir": used["recording"], "app": None, "lang": "en", "started": None, "proc": proc, "stopping": False}
    c.next_meeting = {"dir": used["waiting"], "app": None, "lang": "en"}
    c.job = {"dir": used["job"], "proc": proc, "kind": "speakers"}
    c.queue, c.later = [used["queued"]], [used["later"]]
    control, was = old_call(tmp_path, "control"), {n: all_files(d) for n, d in used.items()}
    assert swept(c, sweeper, clock)["meetings"] == 1
    assert not control.exists() and {n: all_files(d) for n, d in used.items()} == was
    c.meeting["stopping"] = True  # saving
    swept(c, sweeper, clock)
    assert all_files(used["recording"]) == was["recording"]
    c.meeting = c.next_meeting = c.job = None
    c.queue, c.later = [], []
    assert swept(c, sweeper, clock)["meetings"] == 5  # idle again: all of them were due


def test_a_sweep_leaves_the_summary_and_search_workers_calls_alone(tmp_path):
    from ecoscribe import meaning
    from tests.test_meaning import FakeEmbedder
    clock = Clock()
    sweeper = keeping(tmp_path, clock, transcripts=30)
    c, _, _, _ = make(tmp_path, clock=clock)
    indexed = old_call(tmp_path, "indexed")
    idx = meaning.Index(tmp_path / "tr")
    idx.refresh(FakeEmbedder())
    idx.close()
    summarized, unread = old_call(tmp_path, "summarized"), old_call(tmp_path, "unread")
    ms = meaning.Sweeper(Config(), tmp_path / "tr", None)
    assert ms.reading() == set()  # no worker runs
    ms.proc = FakeProc([])
    assert ms.reading() == {summarized.name, unread.name}
    swept(c, sweeper, clock, also=[summarized], reading=ms.reading)
    assert not indexed.exists() and summarized.exists() and unread.exists()
    (tmp_path / "tr" / meaning.FILE).write_bytes(b"not an index")
    assert ms.reading() is None
    ms.proc.rc = 0
    swept(c, sweeper, clock, also=[summarized], reading=ms.reading)
    assert summarized.exists() and not unread.exists()


def test_no_sweep_once_the_app_quits(tmp_path):
    clock = Clock()
    sweeper = keeping(tmp_path, clock, audio=7)
    c, _, _, _ = make(tmp_path, clock=clock)
    d = old_call(tmp_path, "old")
    c.shutdown(sleep=lambda s: None)
    clock.t += 7200
    c.sweep(sweeper)
    assert len(all_files(d)) == 5 and sweeper.runs == 0


def test_a_broken_sweep_never_stops_the_poll(tmp_path, caplog):
    c, _, _, _ = make(tmp_path)

    class Broken:
        def tick(self, busy, reading):
            raise RuntimeError("no")
    c.sweep(Broken())
    assert "keep times" in caplog.text


def test_two_hundred_due_meetings_never_hold_up_the_poll(tmp_path):
    import time
    clock = Clock()
    sweeper = keeping(tmp_path, clock, audio=7, transcripts=390)
    c, _, _, _ = make(tmp_path, clock=clock)
    for i in range(200):
        old_call(tmp_path, f"call {i}", days=400 if i % 2 else 30)
    clock.t += 3601
    longest = 0.0
    while not sweeper.runs:
        t = time.perf_counter()
        c.sweep(sweeper)
        longest = max(longest, time.perf_counter() - t)
    assert sweeper.last == {"looked": 200, "audio": 100, "meetings": 100, "failed": 0}
    assert longest < 0.2


def test_the_background_app_runs_the_keep_times_in_its_poll(tmp_path, monkeypatch):
    """The real wiring in __main__: without the sweep in the poll the audio would stay for ever."""
    import sys
    import types

    from ecoscribe import __main__ as main
    from ecoscribe import commands, keep, meetings as m
    clock = Clock()
    keeping(tmp_path, clock, audio=14)
    d, fresh = old_call(tmp_path, "old", days=15), old_call(tmp_path, "fresh", days=3)
    side = "macos" if sys.platform == "darwin" else "linux" if sys.platform.startswith("linux") else "windows"
    shell = types.ModuleType("shell")
    shell.PromptWindow = lambda *a: None
    monkeypatch.setitem(sys.modules, f"ecoscribe.platform.{side}.shell", shell)
    monkeypatch.setattr(commands, "Watcher", lambda *a: SimpleNamespace(start=lambda: None))
    monkeypatch.setattr(m, "Controller", lambda data, cfg, real=m.Controller: real(
        data, cfg, spawn=Spawner(), stop_event=Event(), attach=lambda pid: None, speakers_ok=lambda: False,
        idle=lambda: 0.0, gpu_taken=lambda pids=(): None))
    monkeypatch.setattr(keep, "Sweeper", lambda *a, real=keep.Sweeper: real(*a, clock=clock))
    polls = []
    ui = SimpleNamespace(overlay=None, prompt=lambda *a: None, flash=lambda *a: None, set_meeting=lambda *a: None)
    root = SimpleNamespace(after=lambda ms, fn: polls.append(fn))
    cfg = c_cfg(tmp_path)
    cfg.meetings.mode = "off"
    main._start_meetings(cfg, tmp_path / "data", ui, root, main_log(), config_path=tmp_path / "config.toml")
    for _ in range(120):  # two minutes of polls
        clock.t += 1
        polls.pop()()
    assert all_files(d) == ["meta.json", "transcript.json"] and len(all_files(fresh)) == 5


def main_log():
    import logging
    return logging.getLogger("test")
