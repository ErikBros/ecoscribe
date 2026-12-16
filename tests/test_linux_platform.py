"""The Linux half of the basic contract (dictado-dbae.7): lock, idle clock, processes, sockets, desktop helpers,
autostart, the Claude app's config, the XDG folders. Fakes only: no real input device, D-Bus or file manager."""
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("ECOSCRIBE_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


def test_single_instance_is_one_holder_and_frees_on_release(data):
    from ecoscribe.platform.linux import sysutil
    name = "Local\\EcoscribeTestLock"
    assert not sysutil.held(name)
    assert sysutil.single_instance(name) is True
    assert sysutil.held(name) and sysutil.holds(name)
    assert sysutil.single_instance(name) is False  # a second try in the same process, like the named mutex
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from ecoscribe.platform.linux import sysutil; "
            "print(sysutil.single_instance(sys.argv[2]), sysutil.held(sys.argv[2]))")
    repo = str(Path(__file__).resolve().parent.parent)
    out = subprocess.run([sys.executable, "-c", code, repo, name], capture_output=True, text=True, timeout=30).stdout
    assert out.split() == ["False", "True"]  # another process sees it held and can't take it
    sysutil.release_instance(name)
    assert not sysutil.holds(name)
    out = subprocess.run([sys.executable, "-c", code, repo, name], capture_output=True, text=True, timeout=30).stdout
    assert out.split()[0] == "True"


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_input_activity_moves_on_any_event_and_counts_idle_otherwise(tmp_path):
    from ecoscribe.platform.linux.sysutil import InputActivity
    fifo = tmp_path / "event0"
    os.mkfifo(fifo)
    writer = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)  # keeps the fifo open, so the reader never sees EOF
    clock = Clock()
    a = InputActivity(pattern=str(tmp_path / "event*"), clock=clock)
    a.rescan()
    assert a.readable()
    clock.t = 160.0
    a.step(0.01)  # nothing happened
    assert a.idle() == 60.0
    os.write(writer, b"\0" * 24)  # one input_event
    a.step(0.5)
    assert a.idle() == 0.0
    clock.t = 175.0
    assert a.idle() == 15.0
    os.close(writer)
    for p in list(a.fds):
        a._close(p)


def test_input_activity_without_devices_is_unreadable(tmp_path):
    from ecoscribe.platform.linux.sysutil import InputActivity
    a = InputActivity(pattern=str(tmp_path / "none*"))
    a.rescan()
    assert not a.readable()


def test_logind_idle_hint(monkeypatch):
    from ecoscribe.platform.linux import sysutil
    now_us = int(time.clock_gettime(time.CLOCK_MONOTONIC) * 1e6)

    def run(out):
        return lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=out, stderr="")
    assert sysutil._logind_idle(run("IdleHint=no\nIdleSinceHintMonotonic=0\n")) == 0.0
    idle = sysutil._logind_idle(run(f"IdleHint=yes\nIdleSinceHintMonotonic={now_us - 90_000_000}\n"))
    assert 89 <= idle <= 95


def fake_proc(tmp_path, pid, comm, state="S", exe=None):
    d = tmp_path / "proc" / str(pid)
    d.mkdir(parents=True)
    (d / "comm").write_text(comm + "\n")
    (d / "stat").write_text(f"{pid} ({comm} (x)) {state} 1 2 3\n")
    if exe:
        os.symlink(exe, d / "exe")
    return tmp_path / "proc"


def test_procs_reads_proc(tmp_path):
    from ecoscribe.platform.linux import procs
    proc = fake_proc(tmp_path, os.getpid(), "python3.12")
    assert procs.exe_of_pid(os.getpid(), proc) == "python"
    assert procs.alive(os.getpid(), proc)
    assert procs.exe_of_pid(999999999, proc) == ""
    assert not procs.alive(0)


def test_procs_zombie_counts_as_gone(tmp_path):
    from ecoscribe.platform.linux import procs
    proc = fake_proc(tmp_path, os.getpid(), "Ecoscribe", state="Z")
    assert not procs.alive(os.getpid(), proc)


def test_end_stale_ui_only_ends_a_copy_of_this_program(tmp_path):
    from ecoscribe.platform.linux import ipc
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        killed = []
        proc = fake_proc(tmp_path, p.pid, "other", exe="/usr/bin/other-program")
        assert ipc.end_stale_ui(p.pid, exe=sys.executable, proc=proc, kill=lambda *a: killed.append(a)) is False
        assert killed == []
        assert ipc.end_stale_ui(p.pid, exe=sys.executable, kill=lambda pid, sig: p.kill()) is True  # the real /proc
        assert ipc.end_stale_ui(os.getpid(), exe=sys.executable) is False  # never itself
    finally:
        p.kill()
        p.wait()


def test_signals_reach_a_listener(data):
    from ecoscribe.platform.linux import signals
    lst = signals.Listener("Local\\EcoscribeTestSignal")
    got = []
    t = threading.Thread(target=lambda: got.append(lst.wait(5)))
    t.start()
    assert signals.signal("Local\\EcoscribeTestSignal", b"page:meetings")
    t.join(5)
    lst.close()
    assert got == [b"page:meetings"]
    assert not signals.signal("Local\\EcoscribeTestSignal")  # nobody listens any more


def run_ok(out="", code=0, calls=None):
    def run(cmd, **k):
        if calls is not None:
            calls.append(cmd)
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr="")
    return run


def test_system_dark_reads_the_portal_then_kde():
    from ecoscribe.platform.linux import desktop
    assert desktop.system_dark(run_ok("(<uint32 1>,)\n")) is True
    assert desktop.system_dark(run_ok("(<uint32 2>,)\n")) is False
    calls = []

    def run(cmd, **k):
        calls.append(cmd[0])
        if cmd[0] == "gdbus":
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="no portal")
        return subprocess.CompletedProcess(cmd, 0, stdout="BreezeDark\n", stderr="")
    assert desktop.system_dark(run) is True and calls == ["gdbus", "kreadconfig6"]


def test_reveal_asks_the_file_manager_with_the_file_uri(tmp_path):
    from ecoscribe.platform.linux import desktop
    f = tmp_path / "it's here.txt"
    f.write_text("x")
    calls, opened = [], []
    desktop.reveal(str(f), run=run_ok(calls=calls), popen=lambda *a, **k: opened.append(a))
    assert calls[0][:3] == ["gdbus", "call", "--session"] and "org.freedesktop.FileManager1.ShowItems" in calls[0]
    assert "%27" in calls[0][-2] or "\\'" in calls[0][-2]  # the quote can't end the GVariant string
    assert opened == []
    desktop.reveal(str(f), run=run_ok(code=1), popen=lambda cmd, **k: opened.append(cmd))
    assert opened == [["xdg-open", str(tmp_path)]]


def test_gave_up_notice_uses_the_first_dialog_there(monkeypatch, tmp_path):
    from ecoscribe.platform.linux import desktop
    monkeypatch.setattr(desktop, "reveal", lambda p: None)
    calls = []
    desktop.gave_up_notice("stopped", str(tmp_path), which=lambda n: n != "kdialog", run=run_ok(calls=calls))
    assert calls == [["zenity", "--warning", "--title", "Ecoscribe", "--text", "stopped"]]


def test_autostart_file_round_trip(tmp_path, monkeypatch):
    from ecoscribe.platform.linux import startup
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    assert not startup.is_enabled()
    cmd = "/opt/my apps/Ecoscribe"
    startup.enable(cmd)
    f = tmp_path / "cfg" / "autostart" / "ecoscribe.desktop"
    assert 'Exec="/opt/my apps/Ecoscribe"' in f.read_text()
    assert startup.get() == cmd and startup.is_enabled()
    f.write_text(f.read_text() + "Hidden=true\n")  # switched off in the system settings
    assert not startup.is_enabled()
    startup.disable()
    assert not f.exists()


def test_autostart_runs_through_the_current_link(tmp_path):
    from ecoscribe.platform.linux import startup
    ver = tmp_path / "app" / "1.40.0"
    ver.mkdir(parents=True)
    os.symlink(ver, tmp_path / "app" / "current")
    assert startup.app_command(str(ver / "Ecoscribe"), frozen=True) == str(tmp_path / "app" / "current" / "Ecoscribe")
    assert startup.app_command(str(ver / "Ecoscribe"), frozen=False) is None


def test_claude_app_config_is_in_xdg_config(tmp_path, monkeypatch):
    from ecoscribe.platform.linux import claude_link
    assert claude_link.config_files(tmp_path) == [tmp_path / ".config" / "Claude" / "claude_desktop_config.json"]
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "x"))
    assert claude_link.config_files() == [tmp_path / "x" / "Claude" / "claude_desktop_config.json"]


def test_xdg_folders(tmp_path, monkeypatch):
    from ecoscribe import paths
    monkeypatch.delenv("ECOSCRIBE_DATA_DIR", raising=False)
    monkeypatch.delenv("ECOSCRIBE_DOWNLOADS", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    assert paths.data_dir() == tmp_path / "share" / "ecoscribe"
    assert paths.config_path() == tmp_path / "cfg" / "ecoscribe" / "config.toml"
    (tmp_path / "cfg").mkdir(exist_ok=True)
    (tmp_path / "cfg" / "user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME/Hämtningar"\n', encoding="utf-8")
    assert paths.downloads_dir() == Path.home() / "Hämtningar"
    (tmp_path / "cfg" / "user-dirs.dirs").unlink()
    assert paths.downloads_dir() == Path.home() / "Downloads"
    assert paths.renamed_dirs() == [] and paths.old_app_running() is False


def test_watchdog_uses_pids_on_linux():
    from ecoscribe import supervise
    p = supervise.LinuxProc()
    assert p.open(os.getpid()) == os.getpid() and p.alive(os.getpid()) and p.exit_code(os.getpid()) is None
    assert "app menu" in supervise.gave_up_text("linux")


def test_dispatchers_pick_linux():
    from ecoscribe import claude_link, commands, ipc, startup, winutil
    assert winutil.single_instance.__module__ == "ecoscribe.platform.linux.sysutil"
    assert ipc.spawn.__module__ == "ecoscribe.platform.linux.ipc" and ipc.attach_pid.__module__.endswith("linux.procs")
    assert commands.Watcher.__module__ == "ecoscribe.platform.linux.commands"
    assert startup.enable.__module__ == "ecoscribe.platform.linux.startup"
    assert claude_link.config_files.__module__ == "ecoscribe.platform.linux.claude_link"


def test_window_app_identity():
    """dictado-dbae.6: the window's Qt app is named before pywebview makes it, so the task bar says Ecoscribe."""
    from ecoscribe.platform.linux import desktop
    argv = ["/x/ecoscribe/__main__.py", "--ui"]
    desktop.app_identity(argv)
    assert argv == ["ecoscribe", "--ui"]
    QtGui = pytest.importorskip("PySide6.QtGui")
    assert QtGui.QGuiApplication.desktopFileName() == "ecoscribe"
    assert QtGui.QGuiApplication.applicationName() == "Ecoscribe"


@pytest.mark.skipif(not shutil.which("kwriteconfig6"), reason="KDE's kwriteconfig6")
def test_title_bar_rule_only_when_the_pick_differs_from_the_desktop(tmp_path, monkeypatch):
    """dictado-dbae.17: a KWin rule forces Breeze Dark/Light on Ecoscribe's window; picking the desktop's look removes it."""
    import subprocess
    from ecoscribe.platform.linux import desktop
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    sent = []

    def run(cmd, **kw):
        if cmd[0] == "dbus-send":  # never reconfigure the real KWin from a test
            sent.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.run(cmd, **kw)

    rc = tmp_path / "kwinrulesrc"
    rc.write_text("[General]\ncount=1\nrules=someone-else\n\n[someone-else]\nwmclass=other\n")
    assert desktop.dark_title_bar("Ecoscribe", True, run=run, system=False, installed=lambda n: True)
    text = rc.read_text()
    assert "rules=someone-else,ecoscribe-title-bar" in text and "count=2" in text
    assert "decocolor=BreezeDark" in text and "wmclass=ecoscribe" in text and "decocolorrule=2" in text
    assert desktop.dark_title_bar("Ecoscribe", False, run=run, system=False, installed=lambda n: True)  # the desktop's look
    text = rc.read_text()
    assert "ecoscribe-title-bar" not in text and "rules=someone-else" in text and "count=1" in text
    assert "wmclass=other" in text and len(sent) == 2
    assert not desktop.dark_title_bar("Ecoscribe", True, run=run, system=False, installed=lambda n: False)


# dictado-1iks: the frozen app's LD_LIBRARY_PATH (its own _internal) broke every KDE program it started: kde-open
# failed on the bundled libstdc++ and Qt, so "All release notes" and other links did nothing (2026-12-16).
def test_system_env_gives_back_the_systems_library_path():
    from ecoscribe.platform.linux import desktop
    frozen = {"LD_LIBRARY_PATH": "/app/_internal", "LD_LIBRARY_PATH_ORIG": "/opt/lib", "HOME": "/h"}
    assert desktop.system_env(frozen) == {"LD_LIBRARY_PATH": "/opt/lib", "HOME": "/h"}
    assert desktop.system_env({"LD_LIBRARY_PATH": "/app/_internal", "HOME": "/h"}, frozen=True) == {"HOME": "/h"}
    assert desktop.system_env({"LD_LIBRARY_PATH": "/dev/lib", "HOME": "/h"}, frozen=False) == {"LD_LIBRARY_PATH": "/dev/lib", "HOME": "/h"}


def test_desktop_programs_start_with_the_system_env(monkeypatch, tmp_path):
    from ecoscribe.platform.linux import access, desktop
    monkeypatch.setenv("LD_LIBRARY_PATH", "/app/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/opt/lib")
    seen = []
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda cmd, **k: seen.append((cmd[0], k.get("env"))))
    desktop.startfile("https://example.com/notes")
    f = tmp_path / "a.txt"; f.write_text("x")
    desktop.reveal(str(f), run=lambda cmd, **k: seen.append((cmd[0], k.get("env"))) or subprocess.CompletedProcess(cmd, 1),
                   popen=lambda cmd, **k: seen.append((cmd[0], k.get("env"))))
    runs = []
    def run(cmd, **k):
        runs.append((cmd[0], k.get("env")))
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
    desktop.system_dark(run=run)
    monkeypatch.setattr(access.shutil, "which", lambda n: "/usr/bin/" + n)
    access.fix("someone", run=run)
    for name, env in seen + runs:
        assert env is not None and env.get("LD_LIBRARY_PATH") == "/opt/lib", name
