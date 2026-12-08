"""Who holds the graphics card (dictado-e3mn): a game or a full-screen app makes a meeting's transcription wait.
The decision is plain code; the Windows calls (shell32, PDH) are passed in, so this runs on every OS."""
import pytest

from ecoscribe.platform.windows import sysutil as win


def _row(pid: int, pct: float, eng: int = 0) -> tuple[str, float]:
    return f"pid_{pid}_luid_0x00000000_0x0000DD5D_phys_0_eng_{eng}_engtype_3D", pct


def test_a_game_drawing_hard_holds_the_gpu():
    rows = [_row(2040, 1.2), _row(4242, 87.5), _row(9796, 0.0)]
    names = {2040: "dwm.exe", 4242: "PassTheFear.exe", 9796: "Signal.exe"}.get
    assert win.busy_3d(rows, names) == "PassTheFear.exe uses the graphics card"


def test_a_quiet_desktop_does_not():
    rows = [_row(42572, 0.18), _row(27472, 0.02), _row(2040, 0.01)]  # the real desktop, 2026-12-08
    assert win.busy_3d(rows, lambda pid: "x.exe") is None


def test_engines_of_one_process_add_up():
    assert win.busy_3d([_row(7, 20.0, 0), _row(7, 15.0, 1)], lambda pid: "game.exe") == "game.exe uses the graphics card"


def test_ecoscribe_itself_never_counts():
    rows = [_row(100, 95.0), _row(200, 90.0)]
    names = {100: "Ecoscribe.exe", 200: "ecoscribe.exe"}.get
    assert win.busy_3d(rows, names, skip_pids={100}, own_exe="Ecoscribe.exe") is None


def test_unreadable_rows_are_skipped():
    rows = [("_Total", 99.0), ("pid_x_engtype_3D", 99.0), _row(5, 50.0)]
    assert win.busy_3d(rows, lambda pid: None) == "pid 5 uses the graphics card"


def test_full_screen_states_hold_the_gpu():
    for state in (2, 3):  # QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN
        assert win.gpu_taken_by(quns=lambda: state, engines=lambda: []) == "a full-screen app is in front"
    for state in (1, 4, 5, 6, 7, None):  # locked, presentation, normal, quiet time, app, unknown
        assert win.gpu_taken_by(quns=lambda: state, engines=lambda: []) is None


def test_gpu_taken_by_reads_the_engines():
    rows = [_row(4242, 60.0)]
    assert win.gpu_taken_by(quns=lambda: 5, engines=lambda: rows, name=lambda pid: "game.exe") \
        == "game.exe uses the graphics card"


def test_a_failing_check_says_not_taken():
    def boom():
        raise OSError("no PDH")
    assert win.gpu_taken_by(quns=boom, engines=boom) is None


def test_mac_never_says_taken_yet():
    pytest.importorskip("fcntl")  # the Mac module loads on macOS (and Linux) only
    from ecoscribe.platform.macos import sysutil as mac
    assert mac.gpu_taken_by() is None
