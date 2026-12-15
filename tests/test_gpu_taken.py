"""Who holds the graphics card (dictado-e3mn): another heavy program or a full-screen app makes a meeting's transcription wait.
The decision is plain code; the Windows calls (shell32, PDH) are passed in, so this runs on every OS."""
import pytest

from ecoscribe.platform.windows import sysutil as win


def _row(pid: int, pct: float, eng: int = 0) -> tuple[str, float]:
    return f"pid_{pid}_luid_0x00000000_0x0000DD5D_phys_0_eng_{eng}_engtype_3D", pct


def test_a_heavy_program_drawing_hard_holds_the_gpu():
    rows = [_row(2040, 1.2), _row(4242, 87.5), _row(9796, 0.0)]
    names = {2040: "dwm.exe", 4242: "Render.exe", 9796: "Signal.exe"}.get
    assert win.busy_3d(rows, names) == "Render.exe uses the graphics card"


def test_a_quiet_desktop_does_not():
    rows = [_row(42572, 0.18), _row(27472, 0.02), _row(2040, 0.01)]  # the real desktop, 2026-12-08
    assert win.busy_3d(rows, lambda pid: "x.exe") is None


def test_engines_of_one_process_add_up():
    assert win.busy_3d([_row(7, 20.0, 0), _row(7, 15.0, 1)], lambda pid: "render.exe") == "render.exe uses the graphics card"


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
    assert win.gpu_taken_by(quns=lambda: 5, engines=lambda: rows, name=lambda pid: "render.exe") \
        == "render.exe uses the graphics card"


def test_a_failing_check_says_not_taken():
    def boom():
        raise OSError("no PDH")
    assert win.gpu_taken_by(quns=boom, engines=boom) is None


# The Mac half (dictado-qha4): Quartz's window list and ioreg's GPU time are passed in, so this runs on every OS
# where the module loads (it needs fcntl).

def _mac():
    pytest.importorskip("fcntl")
    from ecoscribe.platform.macos import sysutil as mac
    return mac


IOREG = """+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x1, !registered, !matched, active, busy 0, retain 6>
    {
      "AppUsage" = ({"API"="Metal","lastSubmittedTime"=10,"accumulatedGPUTime"=%d},{"API"="Metal","accumulatedGPUTime"=%d})
      "IOUserClientCreator" = "pid 411, WindowServer"
    }
+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x2, !registered, !matched, active, busy 0, retain 6>
    {
      "AppUsage" = ({"API"="Metal","lastSubmittedTime"=10,"accumulatedGPUTime"=%d})
      "IOUserClientCreator" = "pid 4242, SomeRenderer"
    }
+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x3, !registered, !matched, active, busy 0, retain 6>
    {
      "AppUsage" = ()
      "IOUserClientCreator" = "pid 700, Notes"
    }
"""


def test_mac_reads_gpu_time_per_process():
    t = _mac().gpu_times(IOREG % (5, 7, 100))
    assert t == {411: ("WindowServer", 12), 4242: ("SomeRenderer", 100), 700: ("Notes", 0)}


def test_mac_a_heavy_program_drawing_hard_holds_the_gpu():
    mac = _mac()
    before = mac.gpu_times(IOREG % (0, 0, 0))
    after = mac.gpu_times(IOREG % (900_000_000, 0, 800_000_000))  # in one second: compositor 90 %, renderer 80 %
    assert mac.busy_gpu(before, after, 1.0) == "SomeRenderer uses the graphics card"


def test_mac_a_quiet_desktop_does_not():
    mac = _mac()
    before = mac.gpu_times(IOREG % (0, 0, 0))
    after = mac.gpu_times(IOREG % (50_000_000, 0, 10_000_000))
    assert mac.busy_gpu(before, after, 1.0) is None


def test_mac_ecoscribe_itself_never_counts():
    mac = _mac()
    before = {100: ("Ecoscribe", 0), 200: ("ecoscribe", 0)}
    after = {100: ("Ecoscribe", 950_000_000), 200: ("ecoscribe", 900_000_000)}
    assert mac.busy_gpu(before, after, 1.0, skip_pids={100}, own_exe="Ecoscribe") is None


def test_mac_a_process_new_since_the_first_sample_has_no_rate():
    mac = _mac()
    assert mac.busy_gpu({}, {4242: ("SomeRenderer", 10**12)}, 1.0) is None


WIN = {"kCGWindowLayer": 0, "kCGWindowAlpha": 1.0, "kCGWindowOwnerPID": 4242}


def test_mac_a_window_covering_a_display_is_full_screen():
    mac = _mac()
    screens = [(0.0, 0.0, 1512.0, 982.0), (1512.0, 0.0, 1920.0, 1080.0)]
    menu = {"kCGWindowLayer": 25, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 1512, "Height": 982}}
    app = dict(WIN, kCGWindowBounds={"X": 1512, "Y": 0, "Width": 1920, "Height": 1080})
    assert mac.full_screen([menu, app], screens)


def test_mac_a_zoomed_window_is_not():
    mac = _mac()
    zoomed = dict(WIN, kCGWindowBounds={"X": 0, "Y": 33, "Width": 1512, "Height": 949})  # leaves the menu bar
    full_behind = dict(WIN, kCGWindowBounds={"X": 0, "Y": 0, "Width": 1512, "Height": 982})  # not in front
    assert not mac.full_screen([zoomed, full_behind], [(0.0, 0.0, 1512.0, 982.0)])
    assert not mac.full_screen([], [(0.0, 0.0, 1512.0, 982.0)])


def test_mac_gpu_taken_by_uses_both_signals():
    mac = _mac()
    screens = [(0.0, 0.0, 1512.0, 982.0)]
    full = dict(WIN, kCGWindowBounds={"X": 0, "Y": 0, "Width": 1512, "Height": 982})
    quiet = lambda: {}
    assert mac.gpu_taken_by(screen=lambda: ([full], screens), sample=quiet, wait=0) == "a full-screen app is in front"
    assert mac.gpu_taken_by(skip_pids={4242}, screen=lambda: ([full], screens), sample=quiet, wait=0) is None
    samples = iter([{4242: ("SomeRenderer", 0)}, {4242: ("SomeRenderer", 10**12)}])
    assert mac.gpu_taken_by(screen=lambda: ([], screens), sample=lambda: next(samples), wait=0) \
        == "SomeRenderer uses the graphics card"


def test_mac_a_failing_check_says_not_taken():
    mac = _mac()
    def boom():
        raise OSError("no Quartz")
    assert mac.gpu_taken_by(screen=boom, sample=boom, wait=0) is None


# The owner's choice (2026-12-08, dictado-qha4): a browser never makes transcription wait, on either platform.

@pytest.mark.parametrize("name", ["chrome.exe", "msedge.exe", "msedgewebview2.exe", "firefox.exe", "brave.exe",
                                  "opera.exe", "arc.exe", "Google Chrome He", "Microsoft Edge H", "com.apple.WebKit",
                                  "Safari", "Brave Browser He", "Browser Helper (GPU)", "firefox"])
def test_browsers_are_on_the_shared_list(name):
    from ecoscribe.platform.browsers import is_browser
    assert is_browser(name)


@pytest.mark.parametrize("name", ["Render.exe", "SomeRenderer", "dwm.exe", "Signal.exe", "archiver", "Chromatic", None])
def test_other_programs_are_not(name):
    from ecoscribe.platform.browsers import is_browser
    assert not is_browser(name)


def test_a_browser_at_55_percent_does_not_hold_the_gpu_on_windows():
    names = {1: "chrome.exe", 2: "msedgewebview2.exe", 3: "Render.exe"}.get
    assert win.busy_3d([_row(1, 55.0), _row(2, 40.0)], names) is None
    assert win.busy_3d([_row(1, 55.0), _row(3, 35.0)], names) == "Render.exe uses the graphics card"


def test_a_browser_at_55_percent_does_not_hold_the_gpu_on_the_mac():
    mac = _mac()
    before = {1: ("Google Chrome He", 0), 2: ("com.apple.WebKit", 0), 3: ("SomeRenderer", 0)}
    after = {1: ("Google Chrome He", 550_000_000), 2: ("com.apple.WebKit", 400_000_000), 3: ("SomeRenderer", 0)}
    assert mac.busy_gpu(before, after, 1.0) is None
    after[3] = ("SomeRenderer", 350_000_000)
    assert mac.busy_gpu(before, after, 1.0) == "SomeRenderer uses the graphics card"


# The speaker add-on is Ecoscribe's own program under another name (EcoscribeSpeakers; Linux's /proc comm cuts it to
# 15 characters): the speakers job it runs put itself off as "another program", again every few minutes, and held
# the queue and the update behind it (dictado-78f0, 2026-12-15).
def test_the_speaker_add_on_never_counts_on_windows():
    rows = [_row(300, 95.0)]
    assert win.busy_3d(rows, {300: "EcoscribeSpeakers.exe"}.get, own_exe="Ecoscribe.exe") is None


def test_the_speaker_add_on_never_counts_on_the_mac():
    mac = _mac()
    before, after = {300: ("EcoscribeSpeakers", 0)}, {300: ("EcoscribeSpeakers", 950_000_000)}
    assert mac.busy_gpu(before, after, 1.0, own_exe="Ecoscribe") is None


@pytest.mark.parametrize("name", ["Ecoscribe", "ecoscribe.exe", "EcoscribeSpeakers.exe", "EcoscribeSpeake",
                                  "Ecoscribe Speakers"])
def test_every_ecoscribe_program_is_its_own(name):
    from ecoscribe.platform.browsers import is_ecoscribe
    assert is_ecoscribe(name)


@pytest.mark.parametrize("name", ["", None, "Render.exe", "eco", "scribe", "game.x86_64"])
def test_other_programs_are_not_ecoscribe(name):
    from ecoscribe.platform.browsers import is_ecoscribe
    assert not is_ecoscribe(name)
