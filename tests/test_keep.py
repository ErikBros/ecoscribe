"""How long meetings are kept (dictado-8db4): what goes, what never goes, and the yes without which nothing goes.

Temporary folders and invented meetings only. `Home` is a data folder with its settings, its recordings and the background
app's sweeper on a pretend clock; `tests/test_meetings.py` has the same sweep through the real controller."""
import hashlib
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ecoscribe import config, keep, sessions, tomlw

NOW = datetime(2026, 6, 15, 12, 0, 0)
WORDS = {"segments": [{"t0": 0.0, "t1": 2.0, "text": "An invented line", "speaker": "Me"}], "lang": "en"}
links = pytest.mark.skipif(sys.platform == "win32", reason="links need a right on Windows")


class Home:
    def __init__(self, tmp_path):
        self.data, self.root = tmp_path / "data", tmp_path / "recordings"
        self.data.mkdir()
        self.root.mkdir()
        self.config = self.data / "config.toml"
        self.t = NOW.timestamp()
        self.save()
        self.sweeper = self.start()

    def start(self):
        return keep.Sweeper(self.data, self.config, self.root, clock=lambda: self.t)

    def save(self, audio=0, transcripts=0, root=None):
        """The settings file, as if typed by hand: no yes goes with it."""
        c = config.Config()
        c.transcribe.root = str(root or self.root)
        c.meetings.keep_audio_days, c.meetings.keep_transcripts_days = audio, transcripts
        tomlw.save(c, self.config)
        return c

    def agree(self, audio=0, transcripts=0):
        """The settings and the yes for exactly these days, as Settings saves them."""
        keep.write_yes(self.data, self.save(audio, transcripts), self.root, [k for k in keep.KINDS])

    def yes(self, **kinds):
        rec = {k: {"days": d, "folder": keep.folder_id(self.root), "when": "2026-06-01T10:00:00"} for k, d in kinds.items()}
        (self.data / keep.FILE).write_text(json.dumps(rec), encoding="utf-8")

    def meeting(self, name, days=None, *, created=None, audio=("mic.flac", "system.flac", "mix.flac"), words=WORDS, **meta):
        d = sessions.create(name, "en", "meeting", self.root, now=NOW - timedelta(days=days or 0))
        for a in audio:
            (d / "audio" / a).write_bytes(b"sound" * 100)
        if words is not None:
            (d / "transcript.json").write_text(json.dumps(words), encoding="utf-8")
        for f in ("transcript.txt", "transcript.md", "transcript.srt", "notes.md", "summary.json", "summary.md", "voices.json"):
            (d / f).write_text(f"invented {f}", encoding="utf-8")
        sessions.write_meta(d, **{"status": "done", "speaker_names": {"Speaker 1": "Ana"}, "tags": ["Team"],
                                  **({"created": created} if created is not None else {}), **meta})
        return d

    def sweep(self, busy=(), reading=None):
        """Lets the next run come due and lets it finish."""
        n = self.sweeper.runs
        self.t += keep.EVERY_S + 1
        for _ in range(500):
            self.sweeper.tick(busy, reading)
            if self.sweeper.runs > n:
                return self.sweeper.last
        raise AssertionError("the sweep never finished")

    def due(self, audio=0, transcripts=0, **kw):
        return [(x["kind"], x["title"]) for x in keep.due(self.root, audio, transcripts, now=self.t, **kw)]


@pytest.fixture
def home(tmp_path):
    return Home(tmp_path)


def files(top) -> dict:
    return {str(p.relative_to(top)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path(top).rglob("*") if p.is_file()}


def has_audio(d):
    return bool(list((d / "audio").iterdir()))


# ---------------- audio ----------------
def test_audio_is_listed_then_removed_only_after_the_yes(home):
    call = home.meeting("Old call", 15)
    song = home.meeting("Old file", 15, audio=("interview.m4a",), source="import")
    was = files(home.root)
    assert home.due(audio=14) == [("audio", "Old call"), ("audio", "Old file")]
    home.save(audio=14)  # the days alone, without the yes
    assert home.sweep()["looked"] == 2 and files(home.root) == was
    home.agree(audio=14)
    assert home.sweep()["audio"] == 2
    assert not has_audio(call) and not has_audio(song) and (call / "audio").is_dir()
    assert home.due(audio=14) == []


def test_transcripts_stay_when_audio_goes(home):
    d = home.meeting("Old call", 15, title="Kept title")
    (d / keep.STRAY_AUDIO).write_bytes(b"left by a stopped pass")
    was, meta = files(d), sessions.read_meta(d)
    home.agree(audio=14)
    home.sweep()
    now = files(d)
    assert {k: v for k, v in was.items() if "flac" not in k and k != "meta.json"} == \
        {k: v for k, v in now.items() if k != "meta.json"}
    after = sessions.read_meta(d)
    assert {k: after[k] for k in meta} == meta
    assert set(after) - set(meta) == {"audio_files", "audio_removed"}
    assert datetime.fromisoformat(after["audio_removed"]) == datetime.fromtimestamp(int(home.t))


def test_day_13_and_14_stay_day_15_goes(home):
    d13, d14, d15 = (home.meeting(f"Day {n}", n) for n in (13, 14, 15))
    assert home.due(audio=14) == [("audio", "Day 15")]
    assert [x["title"] for x in keep.due(home.root, 14, 0, now=NOW.timestamp())] == ["Day 15"]  # exactly 14 days: stays
    assert [x["title"] for x in keep.due(home.root, 14, 0, now=NOW.timestamp() + 1)] == ["Day 15", "Day 14"]
    home.agree(audio=14)
    home.t -= keep.EVERY_S + 1  # home.sweep() moves the clock on: back to NOW exactly
    home.sweeper = home.start()
    home.sweep()
    assert has_audio(d13) and has_audio(d14) and not has_audio(d15)


def test_later_ones_go_without_asking(home):
    d = home.meeting("Nearly", 13)
    home.agree(audio=14)
    home.sweep()
    assert has_audio(d)
    home.t += 2 * keep.DAY_S
    home.sweep()
    assert not has_audio(d)


# ---------------- transcripts ----------------
def test_audio_14_days_and_transcripts_a_year(home):
    d15, d365, d366 = (home.meeting(f"Day {n}", n) for n in (15, 364, 366))
    home.agree(audio=14, transcripts=365)
    assert home.due(14, 365) == [("transcripts", "Day 366"), ("audio", "Day 364"), ("audio", "Day 15")]  # once each
    assert home.sweep() == {"looked": 3, "audio": 2, "meetings": 1, "failed": 0}
    assert (d15 / "transcript.json").exists() and not has_audio(d15)
    assert (d365 / "transcript.json").exists() and not d366.exists()
    home.t = NOW.timestamp() + keep.DAY_S - keep.EVERY_S - 1  # the next run: exactly 365 days old, still there
    home.sweep()
    assert d365.exists()
    home.sweep()
    assert not d365.exists()


def test_an_expired_meeting_is_found_nowhere(home):
    from ecoscribe import mcp_server, search
    home.meeting("Harbour plan", 400)
    home.meeting("Fresh", 1, words={"segments": [{"t0": 0, "t1": 1, "text": "Something else", "speaker": "Me"}]})
    idx = search.open_index(home.root)
    assert len(idx.session_ids("invented")) == 1
    home.agree(transcripts=365)
    home.sweep()
    assert idx.session_ids("invented") == set()
    idx.close()
    assert [m["title"] for m in sessions.list_sessions(home.root)] == ["Fresh"]
    assert "Harbour" not in json.dumps(mcp_server.list_meetings(home.root))
    assert "Harbour" not in json.dumps(mcp_server.search_meetings(home.root, "invented"))


def test_a_yes_for_audio_deletes_no_transcript(home):
    d = home.meeting("Old call", 400)
    home.save(audio=14, transcripts=30)  # transcripts typed by hand
    home.yes(audio=14)
    home.sweep()
    assert (d / "transcript.json").exists() and not has_audio(d)


def test_dictations_keep_their_own_rule(home):
    (home.data / "recent").mkdir()
    (home.data / "recent" / "a1.wav").write_bytes(b"x")
    (home.data / "history.jsonl").write_text('{"ts": "2020-01-01T10:00:00", "text": "old words"}\n', encoding="utf-8")
    old = NOW.timestamp() - 900 * keep.DAY_S
    for f in ("recent/a1.wav", "history.jsonl"):
        os.utime(home.data / f, (old, old))
    home.meeting("Old", 400)
    home.agree(audio=7, transcripts=30)
    assert home.sweep()["meetings"] == 1
    assert (home.data / "recent" / "a1.wav").exists() and (home.data / "history.jsonl").exists()


# ---------------- without a matching yes nothing goes ----------------
def folder_elsewhere(home):
    home.save(audio=14)
    rec = {"audio": {"days": 14, "folder": keep.folder_id(home.data / "another"), "when": "2026-06-01T10:00:00"}}
    (home.data / keep.FILE).write_text(json.dumps(rec), encoding="utf-8")


def forever_then_typed_back(home):
    home.agree(audio=14)
    home.save(audio=0)
    home.sweeper.tick()  # the running app sees Forever within a second
    home.save(audio=14)


def forever_in_settings_then_typed_back(home):
    home.agree(audio=14)
    keep.write_yes(home.data, home.save(audio=0), home.root, ())
    home.save(audio=14)


NO_YES = {
    "no yes": lambda h: h.save(audio=14, transcripts=30),
    "a yes for fewer days": lambda h: (h.save(audio=14), h.yes(audio=7)),
    "a yes for more days": lambda h: (h.save(audio=14), h.yes(audio=30)),
    "a yes for the other kind": lambda h: (h.save(audio=14), h.yes(transcripts=14)),
    "a damaged keep.json": lambda h: (h.save(audio=14), (h.data / keep.FILE).write_text('{"audio": {"da')),
    "a keep.json that is a list": lambda h: (h.save(audio=14), (h.data / keep.FILE).write_text("[14]")),
    "days that aren't a number": lambda h: (h.save(audio=14), (h.data / keep.FILE).write_text(
        json.dumps({"audio": {"days": True, "folder": keep.folder_id(h.root)}}))),
    "a yes without its folder": lambda h: (h.save(audio=14), (h.data / keep.FILE).write_text('{"audio": {"days": 14}}')),
    "a yes for another folder": folder_elsewhere,
    "the file points at another folder now": lambda h: (h.agree(audio=14), h.save(audio=14, root=h.data / "x")),
    "Forever by hand, then typed back": forever_then_typed_back,
    "Forever in Settings, then typed back": forever_in_settings_then_typed_back,
    "a settings file that can't be read": lambda h: (h.agree(audio=14), h.config.write_text("not toml [")),
}


@pytest.mark.parametrize("case", NO_YES)
def test_nothing_goes_without_a_matching_yes(home, case):
    home.meeting("Old call", 400)
    was = files(home.root)
    NO_YES[case](home)
    if "can't be read" in case:
        for _ in range(3):
            home.t += keep.EVERY_S
            home.sweeper.tick()
    else:
        assert home.sweep()["looked"] == 1  # it ran, and looked at the meeting
    assert files(home.root) == was
    home.agree(audio=14)  # the same sweeper with the right yes: the meeting was due all along
    assert home.sweep()["audio"] == 1


@pytest.mark.parametrize("raw", ['"14"', "true", "14.5", "-14", "99999999999"])
def test_junk_days_are_forever(home, raw):
    home.meeting("Old call", 400)
    was = files(home.root)
    home.agree(audio=14)
    home.config.write_text(home.config.read_text().replace("keep_audio_days = 14", f"keep_audio_days = {raw}"))
    assert home.sweep()["looked"] == 1 and files(home.root) == was


def test_days_changed_on_disk_count_at_once(home):
    """The settings the app started with don't matter: each step of a run reads the file again."""
    ds = [home.meeting(f"Old {i}", 400) for i in range(4)]
    home.agree(audio=14)
    home.t += keep.EVERY_S
    keep_s, keep.TICK_S = keep.TICK_S, 0  # one meeting per tick
    try:
        home.sweeper.tick()
        assert [has_audio(d) for d in ds].count(False) == 1
        home.save(audio=0)
        for _ in range(10):
            home.sweeper.tick()
    finally:
        keep.TICK_S = keep_s
    assert [has_audio(d) for d in ds].count(False) == 1


def test_the_yes_is_what_holds_it_back(home, monkeypatch):
    """The checks above are worth something: with the yes taken out, the same meeting goes."""
    d = home.meeting("Old call", 400)
    home.save(audio=14)
    monkeypatch.setattr(keep, "agreed", lambda *a: {"audio": 14})
    home.sweep()
    assert not has_audio(d)


# ---------------- in use or unclear: never ----------------
UNTOUCHED = {
    **{f"status {s}": {"status": s} for s in ("new", "queued", "recording", "finalizing", "running", "downloading",
                                              "failed", None)},
    "speakers pending": {"speakers": "pending"}, "speakers running": {"speakers": "running"},
    "summary running": {"summary": "running"},
    **{f"created {c!r}": {"created": c} for c in ("", "yesterday", "2027-01-01T10:00:00", "2026-13-40T10:00:00")},
    "created a number": {"created": 20200101}, "no created": {"created": "none"},
    "no transcript": {"words": None}, "an empty transcript": {"words": {"segments": []}},
    "only blank lines": {"words": {"segments": [{"t0": 0, "t1": 1, "text": " "}]}},
    "a transcript that isn't one": {"words": ["x"]},
}


@pytest.mark.parametrize("case", UNTOUCHED)
def test_in_use_or_unclear_is_never_touched(home, case):
    d = home.meeting("Unclear", 400, **UNTOUCHED[case])
    if case == "no created":
        m = sessions.read_meta(d)
        del m["created"]
        (d / "meta.json").write_text(json.dumps(m), encoding="utf-8")
    control = home.meeting("Control", 400)
    was = files(d)
    home.agree(audio=7, transcripts=30)
    assert home.due(7, 30) == [("transcripts", "Control")]
    home.sweep()
    assert files(d) == was and not control.exists()


@pytest.mark.parametrize("break_it", ["missing", "not json", "a list", "not ours"])
def test_a_folder_that_is_not_a_readable_session_is_left_alone(home, break_it):
    d = home.meeting("Broken", 400)
    f = d / "meta.json"
    f.unlink() if break_it == "missing" else f.write_text({"not json": "{", "a list": "[]", "not ours": '{"a": 1}'}[break_it])
    mine = home.root / "My own things"
    mine.mkdir()
    (mine / "photo.flac").write_bytes(b"x")
    (home.root / "loose.flac").write_bytes(b"x")
    control, was = home.meeting("Control", 400), files(d)
    home.agree(audio=7, transcripts=30)
    home.sweep()
    assert files(d) == was and (mine / "photo.flac").exists() and (home.root / "loose.flac").exists()
    assert not control.exists()


def test_busy_and_being_read_are_left_alone(home):
    a, b, c = (home.meeting(n, 400) for n in ("Busy", "Read", "Control"))
    home.agree(audio=7, transcripts=30)
    home.sweep({a.name}, lambda: {b.name})
    assert a.exists() and b.exists() and not c.exists()


def test_nothing_goes_while_the_readers_are_unknown(home):
    d = home.meeting("Old", 400)
    home.agree(audio=7)
    home.t += keep.EVERY_S
    for _ in range(3):
        home.sweeper.tick((), lambda: None)
    assert has_audio(d)
    home.sweeper.tick((), lambda: set())
    assert not has_audio(d)


def test_busy_between_the_list_and_the_removal(home, monkeypatch):
    a, b = home.meeting("A", 400), home.meeting("B", 400)
    home.agree(audio=7)
    monkeypatch.setattr(keep, "TICK_S", 0)
    home.t += keep.EVERY_S
    home.sweeper.tick()  # A goes; B waits for the next tick
    sessions.write_meta(b, speakers="pending")
    for _ in range(3):
        home.sweeper.tick()
    assert not has_audio(a) and has_audio(b)


def test_a_created_time_with_a_zone(home):
    zone = timezone(timedelta(hours=9))
    made = datetime.fromtimestamp(home.t, zone) - timedelta(days=14)
    old = home.meeting("Old", created=(made - timedelta(hours=1)).isoformat())
    new = home.meeting("New", created=(made + timedelta(hours=1)).isoformat())
    assert [x["name"] for x in keep.due(home.root, 14, 0, now=home.t)] == [old.name] and new.exists()


# ---------------- removing is safe ----------------
@links
def test_links_are_skipped_and_nothing_outside_goes(home, tmp_path):
    out = tmp_path / "outside"
    out.mkdir()
    (out / "song.flac").write_bytes(b"mine")
    real = home.meeting("Linked", 400)
    moved = out / real.name
    real.rename(moved)
    real.symlink_to(moved, target_is_directory=True)
    folder = home.meeting("Audio elsewhere", 400, audio=())
    (folder / "audio").rmdir()
    (folder / "audio").symlink_to(out, target_is_directory=True)
    one = home.meeting("One link", 400, audio=("mix.flac",))
    (one / "audio" / "linked.flac").symlink_to(out / "song.flac")
    whole = home.meeting("Whole", 800)
    (whole / "extra").symlink_to(out, target_is_directory=True)
    was = files(out)
    home.agree(audio=7, transcripts=500)
    assert home.sweep() == {"looked": 3, "audio": 1, "meetings": 1, "failed": 0}
    assert files(out) == was and real.is_symlink() and (folder / "audio").is_symlink()
    assert not has_audio(one) and not whole.exists()


@links
def test_a_recordings_folder_reached_through_a_link(home, tmp_path):
    d = home.meeting("Old", 400)
    door = tmp_path / "door"
    door.symlink_to(home.root, target_is_directory=True)
    keep.write_yes(home.data, home.save(audio=14, root=door), door, ["audio"])
    home.sweep()
    assert not has_audio(d)


def locked_file(monkeypatch, name):
    real = os.unlink

    def unlink(p, *a, **k):
        if Path(p).name == name and stuck[0]:
            raise PermissionError(name)
        return real(p, *a, **k)
    stuck = [True]
    monkeypatch.setattr(os, "unlink", unlink)
    return stuck


def test_audio_that_cannot_be_deleted(home, monkeypatch, caplog):
    a, b = home.meeting("Stuck secret title", 400), home.meeting("Free", 400)
    (a / "audio" / "stuck.flac").write_bytes(b"x")
    home.agree(audio=7)
    stuck = locked_file(monkeypatch, "stuck.flac")
    with caplog.at_level(logging.INFO):
        assert home.sweep() == {"looked": 2, "audio": 1, "meetings": 0, "failed": 1}
    assert not has_audio(b) and [p.name for p in (a / "audio").iterdir()] == ["stuck.flac"]
    assert "audio_removed" not in sessions.read_meta(a)  # the page claims nothing
    assert a.name in caplog.text and "Stuck secret title" not in caplog.text
    stuck[0] = False
    assert home.sweep()["audio"] == 1
    assert sessions.read_meta(a)["audio_removed"] and not has_audio(a)


@pytest.mark.parametrize("name", ["mix.flac", "transcript.json", "notes.md"])
def test_a_meeting_whose_removal_stops_halfway_is_finished_later(home, monkeypatch, name):
    d = home.meeting("Old", 400)
    home.agree(transcripts=30)
    stuck = locked_file(monkeypatch, name)
    assert home.sweep()["failed"] == 1
    assert (d / "meta.json").exists() and [m["title"] for m in sessions.list_sessions(home.root)] == ["Old"]
    assert (d / name if name != "mix.flac" else d / "audio" / name).exists()
    if name == "mix.flac":
        assert (d / "transcript.json").exists()  # the audio goes first, the rest waits for it
    stuck[0] = False
    assert home.sweep()["meetings"] == 1 and not d.exists()


def test_the_app_killed_after_the_audio_went_but_before_it_was_noted(home, monkeypatch):
    d = home.meeting("Old", 20)
    home.agree(audio=7)
    write = sessions.write_meta

    def dies(d, **changes):
        if "audio_removed" in changes:
            raise KeyboardInterrupt
        return write(d, **changes)
    monkeypatch.setattr(sessions, "write_meta", dies)
    with pytest.raises(KeyboardInterrupt):
        home.sweep()
    assert not has_audio(d) and "audio_removed" not in sessions.read_meta(d)
    monkeypatch.setattr(sessions, "write_meta", write)
    home.sweeper = home.start()  # the next start
    home.sweep()
    assert sessions.read_meta(d)["audio_removed"]


@pytest.mark.parametrize("nth", range(1, 12))
def test_the_app_killed_anywhere_in_a_whole_meeting(home, monkeypatch, nth):
    d = home.meeting("Old", 400)
    home.agree(transcripts=30)
    real, n = os.unlink, [0]

    def dies(p, *x, **k):
        if "recordings" in str(p):
            n[0] += 1
            if n[0] == nth:
                raise KeyboardInterrupt
        return real(p, *x, **k)
    monkeypatch.setattr(os, "unlink", dies)
    with pytest.raises(KeyboardInterrupt):
        home.sweep()
    monkeypatch.setattr(os, "unlink", real)
    assert (d / "meta.json").exists()  # still a meeting the app shows: no audio is left behind unseen
    home.sweeper = home.start()
    home.sweep()
    assert not d.exists()


def test_a_second_run_changes_nothing(home):
    home.meeting("Old", 20)
    home.meeting("Older", 400)
    home.agree(audio=7, transcripts=30)
    home.sweep()
    was = files(home.root)
    assert home.sweep() == {"looked": 1, "audio": 0, "meetings": 0, "failed": 0} and files(home.root) == was


def test_an_empty_or_missing_audio_folder_says_nothing(home):
    a, b = home.meeting("Empty", 400, audio=()), home.meeting("Gone", 400, audio=())
    (b / "audio").rmdir()
    home.agree(audio=7)
    assert home.due(audio=7) == []
    home.sweep()
    assert all("audio_removed" not in sessions.read_meta(d) and "audio_files" not in sessions.read_meta(d) for d in (a, b))


# ---------------- when it runs, and the yes ----------------
def test_a_run_a_minute_after_start_then_every_hour_and_after_a_yes(home):
    a = home.meeting("Old", 400)
    home.agree(audio=7)
    home.sweeper = home.start()
    home.t += keep.FIRST_S - 1
    home.sweeper.tick()
    assert home.sweeper.runs == 0 and has_audio(a)
    home.t += 1
    home.sweeper.tick()
    assert home.sweeper.runs == 1 and not has_audio(a)
    b = home.meeting("Older", 400)
    home.t += keep.EVERY_S - 1
    home.sweeper.tick()
    assert home.sweeper.runs == 1 and has_audio(b)
    home.t += 1
    home.sweeper.tick()
    assert home.sweeper.runs == 2 and not has_audio(b)
    c = home.meeting("Third", 6)
    home.agree(audio=5)
    home.t += 1
    home.sweeper.tick()  # a new yes: no hour's wait
    assert not has_audio(c)


def test_asks(home):
    def asks(**new):
        return keep.asks(home.data, config.load(home.config), home.root, new)
    assert asks(audio=14) == ["audio"] and asks(audio=0, transcripts=0) == []
    home.agree(audio=14)
    assert asks(audio=14) == [] and asks(audio=30) == [] and asks(audio=7) == ["audio"] and asks(audio=0) == []
    assert asks(audio=30, transcripts=365) == ["transcripts"]
    home.save(audio=20)  # by hand
    assert asks(audio=30) == ["audio"] and asks(audio=7) == ["audio"]


def test_the_lock_of_a_dead_process_is_taken_over(home):
    (home.data / keep.LOCK).write_text("")
    with pytest.raises(TimeoutError):
        with keep.locked(home.data, 0.05):
            pass
    os.utime(home.data / keep.LOCK, (1, 1))
    with keep.locked(home.data, 0.05):
        pass
    assert not (home.data / keep.LOCK).exists()


def test_the_list_has_title_date_and_size_oldest_first(home):
    home.meeting("Newer", 20, audio=("mix.flac",))
    home.meeting("Older", 30, audio=("mix.flac",))
    got = keep.due(home.root, 14, 0, now=home.t)
    assert [(x["title"], x["bytes"]) for x in got] == [("Older", 500), ("Newer", 500)]
    assert got[0]["created"].startswith("2026-05-16")


def test_a_meeting_without_its_audio_still_works_everywhere(home):
    from ecoscribe import mcp_server, search, summary, todos
    from ecoscribe.window import Api
    day = datetime(2026, 5, 6, 10, 0)
    d = home.meeting("Harbour call", (NOW - day).days, app="signal", duration_s=60.0)
    (d / "summary.json").write_text(json.dumps({"todos": [{"text": "Book the boat", "checked": True}], "decisions": []}),
                                    encoding="utf-8")
    home.agree(audio=7)
    assert home.sweep()["audio"] == 1
    cfg = config.load(home.config)
    api = Api(data_dir=home.data, config_path=home.config, signal_reload=lambda: True, copy=lambda s: None,
              downloads=home.data / "dl")
    assert api.get_session(d.name)["segments"] and api.list_sessions("invented")["items"][0]["name"] == d.name
    assert api.copy_transcript(d.name, "claude")["ok"] and api.save_export(d.name, "srt")["ok"]
    assert api.rename_session(d.name, "New title")["ok"] and api.rename_speaker(d.name, "Me", "Ana")["ok"]
    idx = search.open_index(home.root)
    assert idx.session_ids("invented") == {d.name}
    idx.close()
    assert "invented" in mcp_server.read_meeting(home.root, d.name)
    assert todos.week(home.root, cfg, day.date())["count"] == 1
    assert summary.summarize(d, cfg, ask=lambda *a, **k: '{"summary": "short"}')["total"] == 0
    assert "Version:" in api.debug_info()
    assert api.delete_session(d.name)["ok"] and not d.exists()
