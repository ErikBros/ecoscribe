import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))


import os

import pytest

from tests.other_os import other_os_module, skip_on_linux

MAC = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")


def _config_without_after_hook() -> None:
    """Workers the tests start read the user's config (models, devices: what the GPU tests run on),
    never their [transcribe] after_transcribe: that is the user's own program, and it would run on
    test files and change them under the test. Windows: a copy of config.toml without that line,
    in APPDATA for this run and every process it starts. (macOS keeps config and models in one
    folder; ticket dictado-t6c.) The dictation timing tests pin their worker's [whisper] and [text]
    on top of this copy (tests/engine_cfg.py, dictado-i8bw): the user's languages pick the model."""
    if MAC or LINUX or os.environ.get("ECOSCRIBE_TEST_APPDATA"):
        return
    import re
    import tempfile
    real = Path(os.environ.get("APPDATA", Path.home())) / "ecoscribe" / "config.toml"
    roaming = Path(tempfile.mkdtemp(prefix="ecoscribe-test-appdata-"))
    (roaming / "ecoscribe").mkdir()
    if real.exists():
        text = real.read_text(encoding="utf-8")
        (roaming / "ecoscribe" / "config.toml").write_text(
            re.sub(r"(?ms)^\s*after_transcribe\s*=\s*(\[.*?\]|[^\n]*)$", "", text), encoding="utf-8")
    os.environ["APPDATA"] = os.environ["ECOSCRIBE_TEST_APPDATA"] = str(roaming)


_config_without_after_hook()


def _linux_folders_elsewhere() -> None:
    """Linux: the data and settings folders (XDG_DATA_HOME, XDG_CONFIG_HOME; paths.py) are temporary for this run and
    every process it starts, so no test writes into ~/.local/share/ecoscribe or ~/.config/ecoscribe. The user's
    config is copied without its after_transcribe line, as on Windows. /tmp is RAM on many Linux systems: the user's
    finished speech models are linked in, never copied (a run left a 2.9 GB copy there), and the folder goes when
    the run ends (pytest_unconfigure; dictado-y76q)."""
    if not LINUX or os.environ.get("ECOSCRIBE_TEST_XDG"):
        return
    import re
    import tempfile
    home = Path.home()
    real = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "ecoscribe" / "config.toml"
    real_models = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share") / "ecoscribe" / "models"
    root = Path(tempfile.mkdtemp(prefix="ecoscribe-test-xdg-"))
    _MADE.append(root)
    (root / "config" / "ecoscribe").mkdir(parents=True)
    models = root / "data" / "ecoscribe" / "models"
    models.mkdir(parents=True)
    if real_models.is_dir():
        for m in real_models.iterdir():  # only finished mirrors (models.is_local), linked read-only by intent
            if (m / ".complete").exists() and (m / "model.bin").exists():
                (models / m.name).symlink_to(m, target_is_directory=True)
    if real.exists():
        text = real.read_text(encoding="utf-8")
        (root / "config" / "ecoscribe" / "config.toml").write_text(
            re.sub(r"(?ms)^\s*after_transcribe\s*=\s*(\[.*?\]|[^\n]*)$", "", text), encoding="utf-8")
    os.environ["XDG_CONFIG_HOME"] = str(root / "config")
    os.environ["XDG_DATA_HOME"] = str(root / "data")
    os.environ["ECOSCRIBE_TEST_XDG"] = str(root)


_MADE: list[Path] = []  # temporary folders this process made (a child run inherits them and makes none)
_linux_folders_elsewhere()


def _downloads_elsewhere() -> None:
    """An export a test makes lands in a temporary folder, never in the user's Downloads
    (paths.downloads_dir; a test that exported a transcript left a file there on every run)."""
    if not os.environ.get("ECOSCRIBE_DOWNLOADS"):
        import tempfile
        os.environ["ECOSCRIBE_DOWNLOADS"] = tempfile.mkdtemp(prefix="ecoscribe-test-downloads-")
        _MADE.append(Path(os.environ["ECOSCRIBE_DOWNLOADS"]))


_downloads_elsewhere()


def pytest_unconfigure(config):
    """The run's temporary folders go when it ends; rmtree removes the model links, never what they point to."""
    import shutil
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)

# Windows-only modules (SendInput, the LL hook): run on the PC; macOS has its own tests for its versions, Linux
# gets them with dictado-dbae.3 and dictado-dbae.5
collect_ignore = ["test_deliver_win.py", "test_hook_win.py", "test_hook_process.py"] if MAC or LINUX else []

# Linux (dictado-hx6s): a test that reaches a Windows- or macOS-only module skips, named (tests/other_os.py).


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    """Linux: a test file whose import reaches a Windows- or macOS-only module is skipped, not an error."""
    outcome = yield
    rep = outcome.get_result()
    skip_on_linux(rep, str(collector.path), 0, str(rep.longrepr), LINUX)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Linux: a test that fails on a Windows- or macOS-only import (in setup or the test) is skipped, named."""
    outcome = yield
    rep = outcome.get_result()
    exc = call.excinfo.value if call.excinfo is not None else None
    if isinstance(exc, (ImportError, AttributeError)):
        skip_on_linux(rep, str(item.path), (item.location[1] or 0) + 1, f"{exc}", LINUX)


def pytest_collection_modifyitems(config, items):
    if not (MAC or LINUX):
        return
    skip = pytest.mark.skip(reason="Windows desktop / win32 API: runs on the PC")
    for item in items:
        if item.get_closest_marker("win") or item.get_closest_marker("win32_api"):
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _desktop_tests_only_when_idle(request):
    """Tests marked `win` inject keys / use the clipboard / open windows: never while the user works.
    Before the first one: wait for 45 s of idle. Then a hook watches for REAL input (ours is
    flagged as injected); if the user touches anything, the next desktop test waits again.
    `gpu` tests are heavy runs and wait the same way (2026-11-09: a GPU run while the user worked)."""
    global _GUARD
    from tests.idle import RealInputGuard, _can_read_idle, wait_idle
    heavy = request.node.get_closest_marker("win") or request.node.get_closest_marker("gpu")
    if (heavy is None or not _can_read_idle() or os.environ.get("ECOSCRIBE_FORCE_DESKTOP")
            or os.environ.get("ECOSCRIBE_FORCE_HEAVY")):
        yield
        return
    max_wait = float(os.environ.get("ECOSCRIBE_IDLE_WAIT", "600"))
    if _GUARD is None or _GUARD.tripped.is_set():
        if not wait_idle(45, max_wait):
            pytest.skip("someone is using the PC: desktop test skipped")
        if _GUARD is None:
            _GUARD = RealInputGuard()
        _GUARD.tripped.clear()
    yield
    if _GUARD.tripped.is_set():
        pytest.fail(f"real {_GUARD.what} input during a desktop test: result not trustworthy, rerun when idle")


_GUARD = None


@pytest.fixture(autouse=True)
def _no_real_screen_read(request, monkeypatch):
    """Unit tests never read the real foreground window (t0u.27 screen names). Tests marked
    `real_window_texts` keep the real function but must fake `_read` themselves (t0u.37)."""
    if request.node.get_closest_marker("real_window_texts"):
        return
    from ecoscribe import context
    monkeypatch.setattr(context, "window_texts", lambda *a, **k: [])


@pytest.fixture(autouse=True)
def _never_restart_eriks_ecoscribe(monkeypatch):
    """Tests must never signal the REAL background app: a save_settings() without a fake
    signal_reload restarted the developer's running Ecoscribe on every test run (found 2026-10-06,
    t0u.37). Named test events (anything but the real one) still go through.
    Linux, until ipc.py has a Linux half (dictado-dbae.7): no Ecoscribe runs there to signal, and a test that
    reaches ipc.py skips by itself (pytest_runtest_makereport above)."""
    try:
        from ecoscribe import ipc
    except ImportError as e:
        if LINUX and other_os_module(f"{e}"):
            return
        raise
    real = ipc.signal_reload

    def guarded(name=ipc.RELOAD_EVENT):
        if name == ipc.RELOAD_EVENT:
            return True  # pretend it was delivered; nothing reaches the running app
        return real(name)
    monkeypatch.setattr(ipc, "signal_reload", guarded)
