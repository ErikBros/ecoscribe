"""What Copy debug info, Copy crash report and the give-up report leave out of a meeting: its title, wherever it got
into a log, and the folder named after it. The dates, times, errors and versions around it stay. Titles are invented."""
import json
import time
import unicodedata
from datetime import datetime

import pytest

from ecoscribe import crash, debug_privacy, sessions, supervise
from ecoscribe.window import Api

TITLES = ["Kundmöte Åkerlund & Zimbrell", 'Budget "Plonkwist" review', "Vexlorian", "Ana's Fjordby handover",
          "Ζωγραφική Παρασκευή"]
WORDS = ["Åkerlund", "akerlund", "Zimbrell", "Plonkwist", "Vexlorian", "Fjordby", "Ζωγραφική", "kundmote", "kundm"]


def gone(text: str, words=WORDS) -> None:
    low = unicodedata.normalize("NFC", text).casefold()
    assert [w for w in words if w.casefold() in low] == []


def session(root, title, minute=0, audio=("mix.flac",), **meta):
    d = sessions.create(title, "sv", "meeting", root, now=datetime(2026, 10, 5, 14, minute))
    if meta:
        sessions.write_meta(d, **meta)
    for name in audio:
        (d / "audio" / name).write_bytes(b"x")
    return d


@pytest.fixture(params=["inside", "picked"])
def world(tmp_path, request):
    """A data folder with invented meetings whose titles are in every file the copy reads; the recordings in the
    usual place, and in a folder the user picked."""
    data, cfg, copied = tmp_path / "data", tmp_path / "config.toml", []
    root = data / "transcripts" if request.param == "inside" else tmp_path / "Disk Qwermont" / "calls"
    data.mkdir()
    cfg.write_text(f'[transcribe]\nroot = "{root.as_posix()}"\n' if request.param == "picked" else "", encoding="utf-8")
    dirs = [session(root, t, i) for i, t in enumerate(TITLES)]
    api = Api(data_dir=data, config_path=cfg, signal_reload=lambda: True, copy=copied.append)
    return data, root, dirs, api, copied


def test_no_title_in_the_copied_debug_info(world):
    data, root, dirs, api, copied = world
    stamp = "2026-10-05 14:00:07,123 INFO ecoscribe.meetings:"
    lines = [f"{stamp} meeting started lang=sv app=slack {d} pid=4242" for d in dirs]
    lines += [f"{stamp} opened the page of {t}" for t in TITLES]
    lines += [f"{stamp} opened the page of {TITLES[0].upper()}",
              f"{stamp} opened the page of {unicodedata.normalize('NFD', TITLES[0])}",
              f"FileNotFoundError: [Errno 2] No such file or directory: {str(dirs[3] / 'meta.json')!r}",
              f"ValueError: bad name {TITLES[3]!r} in {json.dumps(TITLES[1])}",
              f"{stamp} saved {dirs[0].name[:16]}_{sessions.slug(TITLES[0])}.md"]
    (data / "ecoscribe.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (data / "status.json").write_text(json.dumps({"state": "error", "error": f"stopped at {TITLES[1]}", "device": "cuda",
                                                  "dir": str(dirs[2])}, ensure_ascii=False), encoding="utf-8")
    (data / "detect.log").write_text(f"2026-10-05T14:00:01 signal mic=chrome title={TITLES[0]} - Google Chrome\n",
                                     encoding="utf-8")
    (data / "supervisor.log").write_text(f"watching {dirs[1]}\n", encoding="utf-8")
    (data / "engine-worker.log").write_text(f"next to {dirs[4]}\n", encoding="utf-8")
    (data / "stderr.log").write_text(f"[flac @ 0x55] {dirs[2]}/audio/mix.flac: end of file\n", encoding="utf-8")
    live = data / "crashes" / "live"
    live.mkdir(parents=True)
    (live / "freeze-9-1.log").write_text(f"Main thread not answering for 4.0 s\n{dirs[0]} {TITLES[2]}\n", encoding="utf-8")
    api.copy_debug_info()
    text = copied[-1]
    gone(text)
    assert "Qwermont" not in text
    for d in dirs:
        assert f"{d.name[:15]}_<title>" in text  # when it was stays
    for useful in ("2026-10-05 14:00:07,123 INFO ecoscribe.meetings: meeting started lang=sv app=slack", "pid=4242",
                   "FileNotFoundError: [Errno 2] No such file or directory", "ValueError: bad name", "Version: ",
                   '"device": "cuda"', "mix.flac: end of file", "Main thread not answering for 4.0 s"):
        assert useful in text


def test_no_title_in_a_copied_crash_report(world):
    data, root, dirs, api, copied = world
    log = data / "ecoscribe.log"
    pad = "x" * (299 - len("INFO saving "))
    # the log's last 8000 characters start in the middle of a folder name, and its last line is cut in report.md
    # in the middle of a title
    tail = "\n".join([f"INFO line {i} of {dirs[0]}" for i in range(290)] + [f"INFO {TITLES[2]} {pad[:270]} {TITLES[0]}"])
    log.write_text(tail + "\n", encoding="utf-8")
    for cut in range(0, 60, 7):  # wherever the cut falls
        log.write_text(tail + " " + "y" * cut + "\n", encoding="utf-8")
        d = crash.make_report(data, 9, 0xC0000005, log, version="1.4.1", now=time.time() + cut)
        assert api.copy_crash_report(d.name)["ok"]
        gone(copied[-1])
        assert "access violation" in copied[-1] and "1.4.1" in copied[-1] and "INFO line 289 of" in copied[-1]


def test_no_title_in_the_give_up_report(world):
    data, root, dirs, api, copied = world
    rep = data / "crashes" / "2026-10-05_140500"
    rep.mkdir(parents=True)
    (rep / "fault.log").write_text(f'Current thread 0x1 (most recent call first):\n  File "ecoscribe/app.py", line 5 in go\n'
                                   f"{dirs[0]}\nwhile saving {TITLES[2]}\n", encoding="utf-8")
    p = crash.claude_report(rep, "1.4.1", [{"t": 1000.0, "code": 0xC0000005, "frozen": False, "report": rep}],
                            {"crashes": 1}, root=root)
    text = p.read_text(encoding="utf-8")
    gone(text)
    assert "app.py:5 in go" in text and "2026-10-05_1400_<title>" in text


def test_the_watchdog_knows_the_recordings_folder_the_user_picked(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(crash, "claude_report", lambda *a, **k: seen.append(k.get("root")) or a[0])
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'[transcribe]\nroot = "{(tmp_path / "calls").as_posix()}"\n', encoding="utf-8")
    sup = supervise.Supervisor(tmp_path, spawn=None, proc=None, log_path=tmp_path / "x.log", config_path=cfg)
    sup._tell(tmp_path / "rep")
    cfg.write_text("not toml [", encoding="utf-8")
    sup._tell(tmp_path / "rep")  # a broken config never stops the report
    assert seen == [tmp_path / "calls", None]


def test_a_renamed_meeting_an_event_and_an_imported_file(tmp_path):
    """The folder keeps the first title, the calendar has its own, and an imported file keeps its name."""
    data = tmp_path / "data"
    d = session(data / "transcripts", "Vexlorian kickoff", audio=("Plonkwist interview.m4a",),
                calendar={"title": "Zimbrell sync"})
    sessions.rename(d, "Fjordby")
    text = debug_privacy.scrub(f"{d.name} | Fjordby | Zimbrell sync | could not decode 'Plonkwist interview' | vexlorian-kickoff",
                               data, names=())
    gone(text)
    assert text.startswith("2026-10-05_1400_<title> | <title> | <title> | could not decode '<title>'")


def test_a_deleted_meeting_and_a_failed_import_leave_no_name(tmp_path):
    """No meta.json to learn the title from: the folder's shape and an audio file's path are enough."""
    text = debug_privacy.scrub(
        "meeting started /mnt/x/2026-10-05_1400_vexlorian-kickoff-2 pid=7\n"
        "import of /mnt/x/Films/Ana's Plonkwist: part 2.M4A failed\n"
        "cannot open '/mnt/x/Zimbrell call.mp4'\n"
        "/mnt/x/2026-10-05_1400_vexlorian/audio/mix.flac and /mnt/x/recent/20261005140000123.wav\n"
        "report /mnt/x/crashes/2026-10-06_140312-2 made", names=())
    gone(text)
    assert text == ("meeting started /mnt/x/2026-10-05_1400_<title> pid=7\n"
                    "import of /mnt/x/Films/<file>.M4A failed\n"
                    "cannot open '/mnt/x/<file>.mp4'\n"
                    "/mnt/x/2026-10-05_1400_<title>/audio/mix.flac and /mnt/x/recent/20261005140000123.wav\n"
                    "report /mnt/x/crashes/2026-10-06_140312-2 made")


def test_a_title_with_the_users_own_name_goes_whole(tmp_path):
    data = tmp_path / "data"
    session(data / "transcripts", "Zorbalinsky / Vexlorian weekly")
    text = debug_privacy.scrub("INFO saved Zorbalinsky / Vexlorian weekly for zorbalinsky", data, names={"zorbalinsky"})
    assert text == "INFO saved <title> for <user>"


def test_everyday_titles_leave_the_log_readable(tmp_path):
    data = tmp_path / "data"
    log = ("2026-10-05 14:00:07 ERROR ecoscribe.engine: meeting worker failed: Model error 12 in window, HR 2026\n"
           "INFO signal call started, main thread ready")
    for i, t in enumerate(["Meeting", "Error", "HR", "2026", "12", "Model", "Signal call", "INFO", "window", "..."]):
        session(data / "transcripts", t, i)
    assert debug_privacy.scrub(log, data, names=()) == log


def test_a_title_inside_a_longer_word_changes_nothing(tmp_path):
    data = tmp_path / "data"
    session(data / "transcripts", "Plan")
    assert debug_privacy.scrub("planned an explanation; the PLAN is set", data, names=()) \
        == "planned an explanation; the <title> is set"


def test_many_meetings_stay_quick(tmp_path):
    data = tmp_path / "data"
    for i in range(400):
        d = data / "transcripts" / f"2026-10-05_1400_vexlorian-{i}"
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"title": f"Vexlorian weekly number {i}"}), encoding="utf-8")
    log = "\n".join(f"2026-10-05 14:00:07 INFO ecoscribe.meetings: line {i} vexlorian weekly number {i % 400}" for i in range(1500))
    t = time.monotonic()
    gone(debug_privacy.scrub(log, data, names=()))
    assert time.monotonic() - t < 2.0


def test_an_imported_files_name_stays_hidden_once_its_audio_is_gone(tmp_path):
    """dictado-8db4: a keep time removed the audio, and with it the file the name was read from."""
    from ecoscribe import keep
    data = tmp_path / "data"
    d = session(data / "transcripts", "Fjordby", audio=("Plonkwist interview.m4a",))
    line = "could not decode 'Plonkwist interview' at 12 s"
    assert keep.remove_audio(d) and not list((d / "audio").iterdir())
    assert debug_privacy.scrub(line, data, names=()) == "could not decode '<title>' at 12 s"
    sessions.write_meta(d, audio_files=3)  # a meta edited by hand never stops the copy
    assert "at 12 s" in debug_privacy.scrub(line, data, names=())
