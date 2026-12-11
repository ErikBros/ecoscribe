"""dictado-4w7f.8: when the watchdog stops restarting (3 crashes in 10 minutes) it says so.

One native message from the watchdog itself, on top of the report's folder, and a report for Claude in that
folder that is safe to send (allowlisted facts only). The `tell` here records its calls: no test opens a real
pop-up or Explorer."""
import getpass
import json
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path

import pytest

from ecoscribe import crash, debug_privacy, supervise, winutil
from ecoscribe.platform.macos import desktop as mac_desktop
from ecoscribe.platform.windows import desktop as win_desktop
from ecoscribe.supervise import Supervisor, gave_up_text

WIN = "Ecoscribe stopped after 3 crashes. Start it from the Start menu; a report for Claude is in this folder"
MAC = "Ecoscribe stopped after 3 crashes. Start it from Applications; a report for Claude is in this folder"
LINUX = "Ecoscribe stopped after 3 crashes. Start it from the app menu; a report for Claude is in this folder"
HERE = MAC if sys.platform == "darwin" else LINUX if sys.platform.startswith("linux") else WIN
# Invented people, put together at run time: the privacy guard refuses a home folder with a name in the source.
JANE, JANEDOE = "Jane Doe", "janedoe"
WIN_HOME, MAC_HOME, LINUX_HOME = "C:\\Users\\" + JANE, "/Users/" + JANEDOE, "/home/" + JANEDOE
TRACE = ('Windows fatal exception: access violation\n\nCurrent thread 0x00001a2c (most recent call first):\n'
         '  File "D:\\Jane Doe\\src\\ecoscribe\\engine.py", line 42 in run\n'
         '  File "' + WIN_HOME + '\\AppData\\Local\\Programs\\Python\\Python312\\Lib\\threading.py", line 1012 in _bootstrap_inner\n\n'
         'Thread 0x00002b3c (most recent call first):\n'
         '  File "' + MAC_HOME + '/Projects/tools/helper.py", line 7 in wait\n'
         '  File "' + LINUX_HOME + '/work/loop.py", line 3 in main\n')


class Procs:
    def __init__(self):
        self.live, self.codes, self.killed = set(), {}, []

    def open(self, pid):
        return pid if pid in self.live or pid in self.codes else None

    def alive(self, h):
        return h in self.live

    def exit_code(self, h):
        return self.codes.get(h, 0)

    def end(self, pid, code):
        self.live.discard(pid)
        self.codes[pid] = code

    def kill(self, h):
        self.killed.append(h)
        self.end(h, 0xDEAD)


def setup(tmp_path, tell=True, hang_s=None):
    data = tmp_path / "data"
    data.mkdir(parents=True)
    (data / "status.json").write_text(json.dumps({"pid": 100, "state": "ready", "mic": "Jane's AirPods"}))
    log = data / "ecoscribe.log"
    log.write_text("INFO ecoscribe.app: pasted: the purple giraffe meets us at noon\n")
    cfg = tmp_path / "config.toml"
    cfg.write_text('[meetings]\ncalendar_url = "https://calendar.example.com/ical/jane.doe/private-abc123/basic.ics"\n')
    procs, spawned, t, calls = Procs(), [], [1000.0], []
    procs.live.add(100)
    kw = {"tell": lambda text, path: calls.append((text, str(path)))} if tell else {}
    sup = Supervisor(data, spawn=spawned.append, proc=procs, log_path=log, config_path=cfg, version="1.4.1",
                     clock=lambda: t[0], hang_s=hang_s, **kw)
    assert sup.step() == "ok" and sup.pid == 100
    return sup, procs, spawned, data, t, calls


def status(data, **kw):
    st = json.loads((data / "status.json").read_text())
    st.update(kw)
    (data / "status.json").write_text(json.dumps(st))


def fault(data, pid, text=TRACE):
    fp = crash.fault_path(data, pid)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(text, encoding="utf-8")


def crash_n(sup, procs, data, t, pids, gap_s=60, last=None):
    """Each pid crashes in turn (an access violation with a trace); the next copy comes up in between."""
    r = None
    for i, pid in enumerate(pids):
        if i:
            status(data, pid=pid, state="ready")
            procs.live.add(pid)
            sup.step()
        fault(data, pid)
        procs.end(pid, 0xC0000005)
        r = sup.step() if (last is None or i < len(pids) - 1) else last()
        t[0] += gap_s
    return r


def test_third_crash_in_ten_minutes_tells_once(tmp_path):
    sup, procs, spawned, data, t, calls = setup(tmp_path)
    crash_n(sup, procs, data, t, (100, 201))
    assert calls == [] and len(spawned) == 2
    status(data, pid=202, state="ready")
    procs.live.add(202)
    sup.step()
    fault(data, 202)
    procs.end(202, 0xC0000005)

    def no_sleep(_):
        raise AssertionError("run() kept going after the give-up")
    assert sup.run(sleep=no_sleep) == "gave_up"
    assert len(calls) == 1
    text, path = calls[0]
    assert text == HERE
    if sys.platform == "win32":
        assert text == WIN
    p = Path(path)
    st = json.loads((data / "status.json").read_text())
    assert p.name == "report-for-claude.md" and p.exists() and p.parent == Path(st["crash"])
    assert st["state"] == "crashed"
    assert len(spawned) == 2 and all(s[:2] == ["--restarted", "--after-crash"] for s in spawned)


def test_two_crashes_restart_and_tell_nothing(tmp_path):
    sup, procs, spawned, data, t, calls = setup(tmp_path)
    assert crash_n(sup, procs, data, t, (100, 201)) == "ok"
    assert calls == [] and len(spawned) == 2 and spawned[1][:2] == ["--restarted", "--after-crash"]


def test_three_crashes_over_eleven_minutes_tell_nothing(tmp_path):
    sup, procs, spawned, data, t, calls = setup(tmp_path)
    assert crash_n(sup, procs, data, t, (100, 201, 202), gap_s=330) == "ok"
    assert calls == [] and len(spawned) == 3


def test_quit_settings_restart_and_kill_tell_nothing(tmp_path):
    sup, procs, spawned, data, t, calls = setup(tmp_path)
    status(data, state="restarting")
    procs.end(100, 0)
    assert sup.step() == "ok"
    status(data, pid=300, state="ready")
    procs.live.add(300)
    assert sup.step() == "ok" and sup.pid == 300
    procs.end(300, 1)  # Task Manager / taskkill
    assert sup.step() == "killed" and calls == []
    sup2, procs2, _, data2, _, calls2 = setup(tmp_path / "quit")
    status(data2, state="stopped")
    procs2.end(100, 0)
    assert sup2.step() == "quit" and calls2 == []


def test_frozen_third_event_tells_once(tmp_path):
    sup, procs, spawned, data, t, calls = setup(tmp_path, hang_s=60)
    crash_n(sup, procs, data, t, (100, 201))
    status(data, pid=202, state="ready")
    procs.live.add(202)
    sup.step()
    m = crash.crashes_dir(data) / "live" / "frozen-202"
    m.write_text("0")
    sup.step()  # first sighting
    t[0] += 61
    sup.step()  # asks for a last snapshot
    t[0] += 4
    assert sup.step() == "gave_up" and procs.killed == [202]
    assert len(calls) == 1
    report = Path(calls[0][1]).read_text(encoding="utf-8")
    assert "frozen" in report.lower()


def test_tell_that_raises_still_gives_up(tmp_path, caplog):
    sup, procs, spawned, data, t, calls = setup(tmp_path)

    def boom(text, path):
        raise RuntimeError("no desktop")
    sup.tell = boom
    with caplog.at_level(logging.ERROR, logger="ecoscribe.supervise"):
        assert crash_n(sup, procs, data, t, (100, 201, 202)) == "gave_up"
    st = json.loads((data / "status.json").read_text())
    assert st["state"] == "crashed" and st["error"] == "Ecoscribe crashed 3 times in 10 minutes"
    assert any(r.exc_info and "no desktop" in str(r.exc_info[1]) for r in caplog.records)


def test_report_writer_that_raises_still_tells_with_the_folder(tmp_path, caplog, monkeypatch):
    sup, procs, spawned, data, t, calls = setup(tmp_path)

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(crash, "claude_report", boom)
    with caplog.at_level(logging.ERROR, logger="ecoscribe.supervise"):
        assert crash_n(sup, procs, data, t, (100, 201, 202)) == "gave_up"
    st = json.loads((data / "status.json").read_text())
    assert st["state"] == "crashed" and st["error"] == "Ecoscribe crashed 3 times in 10 minutes"
    assert len(calls) == 1 and Path(calls[0][1]) == Path(st["crash"])
    assert any(r.exc_info and "disk full" in str(r.exc_info[1]) for r in caplog.records)


def test_no_tell_shows_nothing(tmp_path, monkeypatch):
    """A Supervisor built without tell (every other test) never opens a pop-up or Explorer."""
    shown = []

    def trap(name):
        def f(*a, **k):
            shown.append(name)
            raise AssertionError(f"{name} called from a test")
        return f
    for mod in (win_desktop, mac_desktop):
        for name in ("gave_up_notice", "reveal", "message_box"):
            monkeypatch.setattr(mod, name, trap(f"{mod.__name__}.{name}"), raising=False)
    monkeypatch.setattr(supervise, "tell_user", trap("tell_user"))
    monkeypatch.setattr(subprocess, "Popen", trap("Popen"))
    monkeypatch.setattr(subprocess, "run", trap("run"))
    sup, procs, spawned, data, t, calls = setup(tmp_path, tell=False)
    assert crash_n(sup, procs, data, t, (100, 201, 202)) == "gave_up"
    assert shown == []
    assert (Path(json.loads((data / "status.json").read_text())["crash"]) / "report-for-claude.md").exists()


def test_gave_up_text_per_platform():
    assert gave_up_text("win32") == WIN
    assert gave_up_text("darwin") == MAC
    assert "\u2014" not in WIN + MAC
    assert supervise.GAVE_UP_TITLE == "Ecoscribe"


def test_report_for_claude_is_useful(tmp_path):
    sup, procs, spawned, data, t, calls = setup(tmp_path)
    crash_n(sup, procs, data, t, (100, 201, 202))
    text = Path(calls[0][1]).read_text(encoding="utf-8")
    assert "1.4.1" in text
    assert "0xC0000005" in text and "access violation" in text
    assert "engine.py:42 in run" in text and "engine.py" in text
    assert text.count("0xC0000005 (access violation)") == 3  # three crash entries
    assert "crashes: 3" in text and "gave_up: 1" in text
    assert "Only this file is meant to be sent" in text
    assert "Python" in text


def test_report_for_claude_has_no_personal_data(tmp_path):
    sup, procs, spawned, data, t, calls = setup(tmp_path)
    crash_n(sup, procs, data, t, (100, 201, 202))
    text = Path(calls[0][1]).read_text(encoding="utf-8")
    planted = ["Jane Doe", "janedoe", "Jane's AirPods", "AirPods", "purple giraffe", "calendar.example.com",
               "private-abc123", "jane.doe", "Users\\", "/Users/", "/home/", "D:\\"]
    who = {os.environ.get("USERNAME", ""), os.environ.get("USER", ""), platform.node()}
    try:
        who.add(getpass.getuser())
    except Exception:
        pass
    planted += [w for w in who if len(w) >= 3]
    leaks = [s for s in planted if s.lower() in text.lower()]
    assert leaks == []
    assert "engine.py" in text and "threading.py" in text and "helper.py" in text


def test_report_for_claude_drops_this_pc_names(tmp_path):
    """The test PC's own user and machine name, planted in the trace, never reach the report."""
    user, node = "Quentinsky", "QUENTIN-PC-77"
    rep = tmp_path / "rep"
    rep.mkdir()
    (rep / "fault.log").write_text(
        f'Current thread 0x1 (most recent call first):\n  File "\\\\{node}\\share\\{user}\\ecoscribe\\app.py", '
        f'line 5 in go\nFatal Python error on {node} for {user}\n', encoding="utf-8")
    p = crash.claude_report(rep, "1.4.1", [{"t": 1000.0, "code": 0xC0000005, "frozen": False, "report": rep}],
                            {"crashes": 1}, names=(user, node))
    text = p.read_text(encoding="utf-8")
    assert user.lower() not in text.lower() and node.lower() not in text.lower()
    assert "app.py:5 in go" in text


@pytest.mark.parametrize("raw,want", [
    (WIN_HOME + "\\AppData\\x.py", "~\\AppData\\x.py"),
    ("c:/users/" + JANE + "/x.py", "~/x.py"),
    (MAC_HOME + "/Library/x.py", "~/Library/x.py"),
    (LINUX_HOME + "/src/x.py", "~/src/x.py"),
    ("/mnt/c/Users/" + JANEDOE + "/x.py", "~/x.py"),
    ("nothing to scrub here", "nothing to scrub here"),
])
def test_scrub_home(raw, want):
    """The report's home folders as ~, through the one scrubber Copy debug info also uses (dictado-4w7f.12)."""
    assert debug_privacy.scrub(raw, home="~", names=()) == want


def test_report_for_claude_uses_the_one_scrubber(tmp_path, monkeypatch):
    """dictado-4w7f.12: one owner of the home-folder and user-name rule; crash.py keeps no copy of it."""
    assert not hasattr(crash, "scrub_home") and not hasattr(crash, "_HOMES")
    seen = []
    real = debug_privacy.scrub
    monkeypatch.setattr(debug_privacy, "scrub", lambda text, *a, **k: seen.append(k) or real(text, *a, **k))
    rep = tmp_path / "rep"
    rep.mkdir()
    (rep / "fault.log").write_text(TRACE, encoding="utf-8")
    text = crash.claude_report(rep, "1.4.1", [{"t": 1000.0, "code": 0xC0000005, "frozen": False, "report": rep}],
                               {"crashes": 1}, names=("Quentinsky",)).read_text(encoding="utf-8")
    assert seen and all(k.get("home") == "~" for k in seen)
    assert JANE.lower() not in text.lower() and JANEDOE not in text.lower()


def test_tell_user_releases_the_lock_then_reveals_then_shows_the_box(monkeypatch):
    seen = []
    monkeypatch.setattr(winutil, "release_instance", lambda *a: seen.append("release"))
    monkeypatch.setattr(win_desktop, "reveal", lambda p: seen.append(("reveal", p)))
    monkeypatch.setattr(win_desktop, "message_box", lambda text, title, flags: seen.append(("box", text, title, flags)))
    supervise.tell_user(WIN, "X:\\data\\crashes\\1\\report-for-claude.md", plat="win32")
    flags = 0x0 | 0x30 | 0x10000 | 0x40000  # MB_OK | MB_ICONWARNING | MB_SETFOREGROUND | MB_TOPMOST
    assert seen == ["release", ("reveal", "X:\\data\\crashes\\1\\report-for-claude.md"),
                    ("box", WIN, "Ecoscribe", flags)]
    assert win_desktop.GAVE_UP_FLAGS == flags


def test_mac_notice_reveals_then_alerts_with_an_argument_list(monkeypatch):
    seen = []
    monkeypatch.setattr(winutil, "release_instance", lambda *a: seen.append("release"))

    class P:
        def __init__(self, args, *a, **k):
            seen.append(("popen", list(args)))

    def run(args, *a, **k):
        seen.append(("run", list(args)))
    monkeypatch.setattr(subprocess, "Popen", P)
    monkeypatch.setattr(subprocess, "run", run)
    supervise.tell_user(MAC, "/data/crashes/1/report-for-claude.md", plat="darwin")
    assert seen[0] == "release"
    assert seen[1] == ("popen", ["open", "-R", "/data/crashes/1/report-for-claude.md"])
    kind, args = seen[2]
    assert kind == "run" and args[0] == "osascript" and args[-1] == MAC
    script = " ".join(args[1:-1])
    assert 'display alert "Ecoscribe"' in script and "as warning" in script and MAC not in script


@pytest.mark.parametrize("mod", [win_desktop, mac_desktop])
def test_notice_errors_are_logged_not_raised(mod, monkeypatch, caplog):
    def boom(*a, **k):
        raise OSError("no shell")
    monkeypatch.setattr(mod, "reveal", boom)
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(mod, "message_box", boom, raising=False)
    with caplog.at_level(logging.ERROR):
        mod.gave_up_notice("text", "/x/report-for-claude.md")
    assert len([r for r in caplog.records if r.exc_info]) == 2


def test_windows_box_that_fails_is_logged(monkeypatch, caplog):
    """MessageBoxW returns 0 when Windows can't show the box: said in the log, never raised."""
    monkeypatch.setattr(win_desktop, "reveal", lambda p: None)
    monkeypatch.setattr(win_desktop, "message_box", lambda text, title, flags: 0)
    with caplog.at_level(logging.ERROR):
        win_desktop.gave_up_notice("text", "X:\\x\\report-for-claude.md")
    assert any("MessageBoxW returned 0" in r.getMessage() for r in caplog.records)


def test_mac_alert_that_fails_is_logged(monkeypatch, caplog):
    """osascript refusing the alert (exit 1) is said in the log with its error, never raised."""
    monkeypatch.setattr(mac_desktop, "reveal", lambda p: None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a[0], 1, "", "execution error: Not allowed to show UI (-1713)"))
    with caplog.at_level(logging.ERROR):
        mac_desktop.gave_up_notice("text", "/x/report-for-claude.md")
    assert any("osascript exit 1" in r.getMessage() and "-1713" in r.getMessage() for r in caplog.records)
