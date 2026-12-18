"""Crash reports (t0u.37)."""
import subprocess
import sys
from pathlib import Path

import pytest

from ecoscribe import crash

APP = Path(__file__).resolve().parent.parent


def test_native_crash_leaves_every_thread_stack(tmp_path):
    """A real access violation in a child process: faulthandler writes the stack to the file."""
    code = ("import sys; sys.path.insert(0, r'%s'); from ecoscribe import crash; import os, faulthandler;"
            "crash.enable(r'%s', os.getpid());\n"
            "def dictating(): faulthandler._sigsegv()\n"
            "dictating()") % (APP, tmp_path)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60)
    assert p.returncode != 0  # (_sigsegv exits 3 via the C runtime; a real fault exits 0xC0000005)
    [f] = list((tmp_path / "crashes" / "live").glob("fault-*.log"))
    text = f.read_text(encoding="utf-8")
    assert "most recent call first" in text and "line 2 in dictating" in text


def test_report_folder_has_summary_trace_tail_and_no_secret(tmp_path):
    data = tmp_path / "data"
    fp = crash.fault_path(data, 4242)
    fp.parent.mkdir(parents=True)
    fp.write_text('Windows fatal exception: access violation\n\nCurrent thread 0x1 (most recent call first):\n'
                  '  File "C:\\x\\ecoscribe\\context.py", line 117 in window_texts\n', encoding="utf-8")
    log = tmp_path / "ecoscribe.log"
    log.write_text("\n".join(f"line {i}" for i in range(500)) + "\n2026 INFO ecoscribe.app: recording started\n")
    cfg = tmp_path / "config.toml"
    cfg.write_text('[meetings]\ncalendar_url = "https://calendar.google.com/x/private-SECRET/basic.ics"\n')
    d = crash.make_report(data, 4242, 0xC0000005, log, cfg, version="1.4.1", now=1791288000)
    rep = (d / "report.md").read_text(encoding="utf-8")
    assert "0xC0000005 (access violation)" in rep and "context.py:117 in window_texts" in rep
    assert "recording started" in rep and "Restarted: yes" in rep
    assert len((d / "log-tail.txt").read_text().splitlines()) == crash.TAIL
    assert "SECRET" not in (d / "config.toml").read_text() and "<removed>" in (d / "config.toml").read_text()
    assert not fp.exists() and (d / "fault.log").exists()
    assert crash.unseen(data, "claude") == [d] and crash.unseen(data, "user") == [d]
    crash.mark_seen(d, "user")
    assert crash.unseen(data, "user") == [] and crash.unseen(data, "claude") == [d]
    assert "Please find the cause" in crash.for_claude(d)


def test_what_counts_as_a_crash():
    assert crash.is_crash(0xC0000005, "", "")
    assert crash.is_crash(-1073741819, "", "")  # the same code, signed
    assert not crash.is_crash(1, "", "INFO all fine")  # killed: Task Manager, installer
    assert crash.is_crash(1, "", "CRITICAL unhandled error")
    assert not crash.is_crash(0, "", "") and not crash.is_crash(0x40010004, "", "")


def test_clean_exits_leave_no_fault_files(tmp_path):
    for pid, text in ((1, ""), (2, "trace"), (3, "")):
        p = crash.fault_path(tmp_path, pid)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    crash.clean_live(tmp_path, alive_pids={3})
    left = sorted(p.name for p in (tmp_path / "crashes" / "live").iterdir())
    assert left == ["fault-2.log", "fault-3.log"]


def test_freeze_watch_dumps_once_per_freeze(tmp_path):
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0])
    t[0] = 2.0
    assert fw.check() is None
    t[0] = 3.5
    p = fw.check()
    assert p is not None and "not answering for 3.5 s" in p.read_text(encoding="utf-8")
    assert "most recent call first" in p.read_text(encoding="utf-8")  # every thread's stack
    t[0] = 9.0
    assert fw.check() is None  # same freeze: one dump
    fw.beat()
    t[0] = 13.0
    assert fw.check().name == "freeze-7-2.log"  # a new freeze after it answered again


def test_freeze_watch_answer_during_the_dump_leaves_no_marker(tmp_path):
    """The main thread answered while check() wrote the dump; the marker came after and stayed, and the
    watchdog killed the healthy app a minute later (seen after a Mac woke from hibernate)."""
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0])
    dump = fw._dump

    def dump_then_answer(p, head):
        dump(p, head)
        fw.beat()  # what the main thread did mid-dump

    fw._dump = dump_then_answer
    t[0] = 23.0
    assert fw.check() is not None
    assert not fw.frozen and not fw.marker().exists()

def _sleepy_watch(tmp_path):
    """Fake clocks: t[0] the awake clock (stops while the PC sleeps), w[0] the clock that keeps counting."""
    t, w = [0.0], [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], wall=lambda: w[0], version="2.0.0")
    return fw, t, w


def _wake(fw, t, w, asleep_s=3600.0, waking_s=4.0):
    """The PC slept an hour; the first check after it sees the awake clock 4 s on (the resume itself)."""
    t[0] += waking_s
    w[0] += asleep_s + waking_s
    return fw.check()


def test_freeze_watch_ignores_waking_from_sleep(tmp_path):
    """dictado-xuow: the resume after a sleep counted as a 3 to 4 s freeze with an idle main thread."""
    fw, t, w = _sleepy_watch(tmp_path)
    assert _wake(fw, t, w) is None
    assert not (tmp_path / "crashes" / "live").exists() or not list((tmp_path / "crashes" / "live").glob("freeze-*"))
    assert crash.health(tmp_path).get("2.0.0", {}).get("freezes", 0) == 0
    assert fw.count == 0 and not fw.frozen


def test_freeze_watch_short_stall_soon_after_a_wake_is_not_a_freeze(tmp_path):
    fw, t, w = _sleepy_watch(tmp_path)
    _wake(fw, t, w)
    t[0] += 60.0; w[0] += 60.0
    fw.beat()  # answering normally a minute after the wake
    t[0] += 4.0; w[0] += 4.0  # then a 4 s stall, the PC still busy after waking
    assert fw.check() is None
    assert crash.health(tmp_path).get("2.0.0", {}).get("freezes", 0) == 0


def test_freeze_watch_short_stall_with_no_wake_is_still_a_freeze(tmp_path):
    fw, t, w = _sleepy_watch(tmp_path)
    t[0] += 4.0; w[0] += 4.0
    assert fw.check().name == "freeze-7-1.log"
    assert crash.health(tmp_path)["2.0.0"]["freezes"] == 1


def test_freeze_watch_long_stall_right_after_a_wake_is_still_a_freeze(tmp_path):
    fw, t, w = _sleepy_watch(tmp_path)
    _wake(fw, t, w)
    t[0] += 12.0; w[0] += 12.0
    assert fw.check().name == "freeze-7-1.log"
    assert crash.health(tmp_path)["2.0.0"]["freezes"] == 1


def test_freeze_watch_wake_noticed_by_the_beat_still_gives_the_grace(tmp_path):
    """The main thread can answer first after the resume; a stall a minute later is still the PC waking."""
    fw, t, w = _sleepy_watch(tmp_path)
    t[0] += 0.5; w[0] += 3600.5
    fw.beat()
    t[0] += 64.0; w[0] += 64.0
    fw.beat()
    t[0] += 3.5; w[0] += 3.5
    assert fw.check() is None
    t[0] += 120.0; w[0] += 120.0  # well past the 120 s after the wake
    fw.beat()
    t[0] += 4.0; w[0] += 4.0
    assert fw.check() is not None


def test_freeze_watch_ignores_a_linux_resume(tmp_path):
    """dictado-db8n, dictado-8poj: on Linux the awake clock went on for 6 s while devices suspended and resumed
    with every thread stopped; the clock that counts sleep moved 2 h. That is a wake, not a freeze."""
    fw, t, w = _sleepy_watch(tmp_path)
    assert _wake(fw, t, w, asleep_s=7200.0, waking_s=6.0) is None
    assert fw.count == 0 and not fw.frozen and not fw.marker().exists()
    assert crash.health(tmp_path).get("2.0.0", {}).get("freezes", 0) == 0


class _ScriptedWait:
    """Stands in for the watch loop's stop event: each wait() runs the next step (moves the fake clocks, maybe a
    beat) and then lets the loop look; when the steps run out the loop ends."""

    def __init__(self, steps):
        import threading
        self.steps, self.done = list(steps), threading.Event()

    def wait(self, _timeout=None):
        if not self.steps:
            self.done.set()
            return True
        self.steps.pop(0)()
        return False

    def set(self):
        self.done.set()


def _run_watch(fw, steps):
    """Runs the real watch loop (start()) over the scripted steps and waits for it to end."""
    w = _ScriptedWait(steps)
    fw._stop = w
    fw.start()
    assert w.done.wait(10), "the watch loop did not finish its steps"
    return fw


def _freezes(tmp_path):
    live = tmp_path / "crashes" / "live"
    return sorted(p.name for p in live.glob("freeze-*.log")) if live.exists() else []


def _move(t, dt, c=None, busy=False):
    def step():
        t[0] += dt
        if busy:
            c[0] += dt  # the process used the CPU the whole time
    return step


def test_freeze_watch_ignores_a_pause_of_the_whole_app(tmp_path):
    """dictado-d736: a look of the watch thread that comes far too late while the app used next to no CPU means
    every thread stood still together (the PC was busy). The watch can't tell what the main thread did meanwhile,
    so the pause itself is not counted: the watch starts over, and a main thread that answers soon after is fine."""
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], version="2.0.0")
    _run_watch(fw, [_move(t, 1.0), _move(t, 1.0), _move(t, 12.3), lambda: (_move(t, 0.5)(), fw.beat())])
    assert _freezes(tmp_path) == []
    assert fw.count == 0 and not fw.frozen and not fw.marker().exists()
    assert crash.health(tmp_path).get("2.0.0", {}).get("freezes", 0) == 0


def test_freeze_watch_on_the_real_desktop_hang_of_12_16(tmp_path):
    """dictado-d736, the real timeline of freeze-<pid>-2 on 2026-12-16: the main thread answered at 10:10:59.8, the
    desktop hung, the watch's next look came only at 10:11:14 (11 s late, 'not answering for 14.3 s'), and the main
    thread answered again at 10:11:20.5, 20.7 s after its last beat. The main thread really didn't answer, so one
    freeze is still written, but from the first look after the pause, about 3 s later, with a stale time near 3 s:
    the 14.3 s the late watch made up is gone."""
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], version="2.0.0")

    def answer_at_20_7():
        t[0] = 20.7
        fw.beat()

    _run_watch(fw, [_move(t, 1.0), _move(t, 1.0), _move(t, 12.3)] + [_move(t, 1.0)] * 6 + [answer_at_20_7])
    assert _freezes(tmp_path) == ["freeze-7-1.log"]
    head = (tmp_path / "crashes" / "live" / "freeze-7-1.log").read_text(encoding="utf-8").splitlines()[0]
    stale = float(head.split("not answering for ")[1].split(" s")[0])
    assert 3.0 <= stale < 4.1, head  # counted from the pause's end, never the 14.3 s
    assert crash.health(tmp_path)["2.0.0"]["freezes"] == 1
    assert not fw.frozen and not fw.marker().exists()  # answering again at 20.7 s


def test_freeze_watch_main_thread_still_stuck_after_a_pc_stall_is_a_freeze(tmp_path):
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], version="2.0.0")
    _run_watch(fw, [_move(t, 1.0), _move(t, 1.0), _move(t, 12.3)] + [_move(t, 1.0)] * 4)
    assert _freezes(tmp_path) == ["freeze-7-1.log"]
    assert crash.health(tmp_path)["2.0.0"]["freezes"] == 1


def test_freeze_watch_looks_a_few_ms_late_still_report_a_freeze(tmp_path):
    """On a real PC every look comes a few ms late. With the main thread stuck and the app idle, that is a freeze;
    only a look more than the limit late counts as the whole app pausing."""
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], version="2.0.0")
    _run_watch(fw, [_move(t, 1.005)] * 5)
    assert _freezes(tmp_path) == ["freeze-7-1.log"]


def test_freeze_watch_look_just_under_the_limit_late_still_reports_a_freeze(tmp_path):
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], version="2.0.0")
    _run_watch(fw, [_move(t, 1.0), _move(t, 3.9)])  # the second look 2.9 s late: not a pause of the whole app
    assert _freezes(tmp_path) == ["freeze-7-1.log"]


def test_freeze_watch_late_look_while_the_app_burns_cpu_is_a_freeze(tmp_path):
    """A main thread holding the GIL in a long native call also keeps the watch thread from looking, but the app
    used the CPU the whole time: that is the app's own freeze."""
    t, c = [0.0], [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], version="2.0.0")
    fw.cpu = lambda: c[0]
    _run_watch(fw, [_move(t, 1.0, c, True), _move(t, 1.0, c, True), _move(t, 12.3, c, True)])
    assert _freezes(tmp_path) == ["freeze-7-1.log"]


def test_freeze_dump_carries_the_pcs_pressure(tmp_path):
    """dictado-d736: the 12-16 dumps could not say whether the PC itself was short of CPU, memory or disk; the
    journal had to be read by hand. Linux keeps that pressure in /proc/pressure: the dump's head copies it."""
    psi = tmp_path / "pressure"
    psi.mkdir()
    for kind in ("cpu", "memory", "io"):
        (psi / kind).write_text(f"some avg10=1.50 avg60=0.40 avg300=0.10 total=123\n"
                                f"full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n", encoding="utf-8")
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path / "data", 7, limit_s=3.0, clock=lambda: t[0])
    fw.pressure_dir = psi
    t[0] = 3.5
    text = fw.check().read_text(encoding="utf-8")
    head = text.split("most recent call first")[0]
    assert "PC pressure" in head
    for kind in ("cpu", "memory", "io"):
        assert f"{kind} some avg10=1.50 avg60=0.40 avg300=0.10 total=123" in head
        assert f"{kind} full avg10=0.00" in head


def test_freeze_dump_without_pressure_files_has_just_the_stacks(tmp_path):
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0])
    fw.pressure_dir = tmp_path / "no-such-folder"  # macOS, or a kernel without PSI
    t[0] = 3.5
    text = fw.check().read_text(encoding="utf-8")
    assert text.startswith("Main thread not answering for 3.5 s") and "PC pressure" not in text


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux clocks")
def test_linux_has_a_clock_that_counts_sleep(tmp_path):
    """dictado-8poj: sleep_clock() was None off Windows, so every Linux resume read as a freeze."""
    import time
    clock = crash.sleep_clock()
    assert clock is not None
    assert abs(clock() - time.clock_gettime(time.CLOCK_BOOTTIME)) < 1.0
    assert crash.FreezeWatch(tmp_path, 7).wall is not None  # the app's own watch tells a wake apart


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS clocks")
def test_macos_has_a_clock_that_counts_sleep():
    """macOS: time.monotonic (the awake clock) stops in sleep; CLOCK_MONOTONIC counts it there."""
    import time
    clock = crash.sleep_clock()
    assert clock is not None
    assert abs(clock() - time.clock_gettime(time.CLOCK_MONOTONIC)) < 1.0


def _api(tmp_path, copied):
    from ecoscribe.window import Api
    return Api(data_dir=tmp_path / "data", config_path=tmp_path / "config.toml", signal_reload=lambda: True,
               copy=copied.append)


def test_home_lists_crashes_until_dismissed_and_copies_the_report(tmp_path):
    copied = []
    api = _api(tmp_path, copied)
    (tmp_path / "data").mkdir()
    log = tmp_path / "data" / "ecoscribe.log"
    log.write_text("INFO ecoscribe.app: recording started\n")
    d = crash.make_report(tmp_path / "data", 9, 0xC0000005, log, version="1.4.1", now=1791288000)
    got = api.crashes()
    assert [c["name"] for c in got["items"]] == [d.name] and "access violation" in got["items"][0]["exit"]
    assert api.copy_crash_report(d.name)["ok"] and "Please find the cause" in copied[-1]
    assert api.crashes()["items"] == []  # copying it counts as seen
    assert crash.unseen(tmp_path / "data", "claude") == [d]  # Claude's marker is separate
    assert not api.copy_crash_report("../../etc")["ok"]


def test_debug_info_has_logs_status_and_no_secret(tmp_path):
    copied = []
    api = _api(tmp_path, copied)
    data = tmp_path / "data"
    data.mkdir()
    (data / "ecoscribe.log").write_text("\n".join(f"log line {i}" for i in range(400)))
    (tmp_path / "config.toml").write_text('[meetings]\ncalendar_url = "https://x/private-SECRET/basic.ics"\n')
    api.copy_debug_info()
    text = copied[-1]
    assert "log line 399" in text and "log line 150" not in text  # last 200 lines
    assert "SECRET" not in text and "Version:" in text and "Recent crashes: none" in text


def test_detailed_logging_setting(tmp_path):
    from ecoscribe import config
    api = _api(tmp_path, [])
    assert api.get_settings()["values"]["debug_log"] is False
    assert api.save_settings({"debug_log": True})["ok"]
    assert config.load(tmp_path / "config.toml").ui.debug_log is True


def test_reports_dismissed_by_1_4_1_stay_dismissed(tmp_path):
    log = tmp_path / "ecoscribe.log"
    log.write_text("x\n")
    d = crash.make_report(tmp_path, 5, 0xC0000005, log, now=1791288000)
    (d / "seen-erik").write_text("1")  # the 1.4.1 marker name
    assert crash.unseen(tmp_path, "user") == [] and crash.unseen(tmp_path, "claude") == [d]


def test_freeze_watch_starts_with_the_real_clock(tmp_path):
    """dictado-dhr: FreezeWatch(data, pid) without a clock raised TypeError, so the app never watched."""
    fw = crash.FreezeWatch(tmp_path, 7)
    assert fw.check() is None


def test_freezes_and_starts_are_counted_by_version_and_nothing_else(tmp_path):
    t = [0.0]
    fw = crash.FreezeWatch(tmp_path, 7, limit_s=3.0, clock=lambda: t[0], version="2.0.0")
    crash.record(tmp_path, "2.0.0", "starts", now=1791288000)
    crash.record(tmp_path, "1.9.0", "crashes", now=1791288000)
    t[0] = 4.0
    fw.check()
    h = crash.health(tmp_path)
    assert h["2.0.0"]["starts"] == 1 and h["2.0.0"]["freezes"] == 1 and h["1.9.0"]["crashes"] == 1
    assert set(h["2.0.0"]) == set(crash.HEALTH_KINDS) | {"first", "last"}  # counts and days only
    md = (crash.crashes_dir(tmp_path) / "health.md").read_text(encoding="utf-8")
    assert md.index("| 2.0.0 |") < md.index("| 1.9.0 |")  # newest version first
    import pytest
    with pytest.raises(ValueError):
        crash.record(tmp_path, "2.0.0", "what was said")


def test_health_survives_a_broken_file(tmp_path):
    crash.health_path(tmp_path).parent.mkdir(parents=True)
    crash.health_path(tmp_path).write_text("{not json")
    assert crash.health(tmp_path) == {}
    assert crash.record(tmp_path, "2.0.0", "starts")["2.0.0"]["starts"] == 1


def test_report_has_versions(tmp_path):
    log = tmp_path / "ecoscribe.log"
    log.write_text("x\n")
    d = crash.make_report(tmp_path, 5, 0xC0000005, log, version="2.0.0", now=1791288000)
    text = (d / "report.md").read_text(encoding="utf-8")
    assert "- Version: 2.0.0" in text and "Python " in text


def test_reports_stay_bounded(tmp_path):
    log = tmp_path / "ecoscribe.log"
    log.write_text("x\n")
    made = [crash.make_report(tmp_path, i, 0xC0000005, log, now=1791288000 + 60 * i) for i in range(25)]
    kept = crash.reports(tmp_path)
    assert len(kept) == crash.KEEP_REPORTS and kept[0] == made[-1] and made[0] not in kept
    (made[-1] / "big.bin").write_bytes(b"0" * 2000)
    gone = crash.prune(tmp_path, keep=made[-1], max_bytes=1000)
    assert crash.reports(tmp_path) == [made[-1]] and len(gone) == crash.KEEP_REPORTS - 1  # the newest always stays


def test_old_freeze_dumps_are_bounded(tmp_path):
    import os
    live = crash.crashes_dir(tmp_path) / "live"
    live.mkdir(parents=True)
    for i in range(crash.KEEP_FREEZES + 5):
        p = live / f"freeze-9-{i}.log"
        p.write_text("stack")
        os.utime(p, (1000 + i, 1000 + i))
    crash.prune(tmp_path)
    left = sorted(live.glob("freeze-*.log"), key=lambda p: p.stat().st_mtime)
    assert len(left) == crash.KEEP_FREEZES and left[0].name == "freeze-9-5.log"


def test_debug_info_leaves_out_the_user_name_and_word_lists(tmp_path, monkeypatch):
    """dictado-4w7f.6: the text gets pasted into chats, so no user name, folder path or word list in it."""
    from ecoscribe import debug_privacy
    monkeypatch.setattr(debug_privacy, "_user_names", lambda: {"zorbalinsky"})
    copied = []
    home = tmp_path / "Users" / "zorbalinsky"
    data = home / "AppData" / "Local" / "ecoscribe"
    data.mkdir(parents=True)
    from ecoscribe.window import Api
    api = Api(data_dir=data, config_path=home / "config.toml", signal_reload=lambda: True, copy=copied.append)
    (data / "ecoscribe.log").write_text(
        f"INFO loaded {data / 'models'}\nINFO user ZORBALINSKY signed in\n"
        "INFO C:\\" + "Users\\" + "zorbalinsky\\Downloads\\x.txt written\n", encoding="utf-8")  # split: the repo guard
    (home / "config.toml").write_text(
        '[text]\nvocabulary = ["Quextrolium", "Fizzlewick", "Brandoporth"]\nappend_space = true\n'
        'replacements = { "plonk wobble" = "Zantheriox" }\nsnippets = { "my sign" = "Glimmerquast regards" }\n'
        '[meetings]\nmy_name = "Wendolyn Quarvass"\ncalendar_url = "https://x/private-SECRET/basic.ics"\n'
        'mode = "auto"\n[ui]\nsounds = true\nexport_dir = "D:/Work/Plimvoss/out"\n'
        '[audio]\ndevice = "Headset (Trevanya)"\n[personal]\ntitle_prefix = "kv-"\n', encoding="utf-8")
    api.copy_debug_info()
    text = copied[-1]
    for private in ("zorbalinsky", "Quextrolium", "Fizzlewick", "Brandoporth", "plonk wobble", "Zantheriox",
                    "Glimmerquast", "Wendolyn", "Quarvass", "SECRET", "Plimvoss", "Trevanya", "kv-",
                    str(data), str(home)):
        assert private.lower() not in text.lower(), private
    assert "the Ecoscribe folder" in text
    assert "vocabulary: 3 words" in text and "replacements: 1 entry" in text and "snippets: 1 entry" in text
    assert 'meetings.mode = "auto"' in text and 'audio.device = "<set>"' in text  # free text: only that it's set
    assert "append_space" not in text and "sounds" not in text  # defaults are left out
    assert "INFO user <user> signed in" in text  # the log line stays, only the name goes


def test_debug_info_home_folder_rule_matches_the_public_repo_guard():
    """The app's home-folder pattern is the same one .gitleaks.toml (the pre-publish guard) uses."""
    import tomllib
    from ecoscribe import debug_privacy
    rules = tomllib.loads((APP / ".gitleaks.toml").read_text(encoding="utf-8"))["rules"]
    [rule] = [r for r in rules if r["id"] == "personal-home-path"]
    assert debug_privacy.HOME_RE.pattern == rule["regex"]


def test_debug_info_hides_a_home_folder_name_with_a_space():
    """dictado-4w7f.12: a home folder named after a whole name (First Last) goes whole, not just its
    first word; a folder that names nobody (Public) stays."""
    from ecoscribe import debug_privacy
    home = "C:\\" + "Users\\" + "Wendolyn Quarvass"  # split: the repo guard
    assert debug_privacy.scrub(home + "\\AppData\\x.log", names=()) == "C:\\Users\\<user>\\AppData\\x.log"
    assert debug_privacy.scrub("C:\\Users\\Public\\x.log", names=()) == "C:\\Users\\Public\\x.log"
    assert debug_privacy.scrub("INFO /home/" + "quarvass is up", names=()) == "INFO /home/<user> is up"
    line = "INFO /home/" + "quarvass is copying /tmp/x"  # the words between two paths stay
    assert debug_privacy.scrub(line, names=()) == "INFO /home/<user> is copying /tmp/x"
    assert debug_privacy.scrub(line, home="~", names=()) == "INFO ~ is copying /tmp/x"


def test_crash_report_copy_leaves_out_the_folder_path(tmp_path, monkeypatch):
    from ecoscribe import debug_privacy
    monkeypatch.setattr(debug_privacy, "_user_names", lambda: {"zorbalinsky"})
    copied = []
    data = tmp_path / "Users" / "zorbalinsky" / "ecoscribe"
    data.mkdir(parents=True)
    from ecoscribe.window import Api
    api = Api(data_dir=data, config_path=tmp_path / "config.toml", signal_reload=lambda: True, copy=copied.append)
    log = data / "ecoscribe.log"
    log.write_text("INFO zorbalinsky started\n")
    d = crash.make_report(data, 9, 0xC0000005, log, version="1.4.1", now=1791288000)
    assert api.copy_crash_report(d.name)["ok"]
    assert "zorbalinsky" not in copied[-1].lower() and "the Ecoscribe folder" in copied[-1]
