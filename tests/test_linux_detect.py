"""Linux meeting detection (dictado-dbae.10): PipeWire capture streams, browser titles from KWin, running apps.
Fakes only: no PipeWire or KWin needed."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")

SOURCES = [{"index": 1, "name": "alsa_output.usb.speaker.monitor", "properties": {"device.class": "monitor"}},
           {"index": 2, "name": "alsa_input.usb.mic", "properties": {}}]


def stream(binary, source=2, corked=False, name=None):
    props = {"application.process.binary": binary} if binary else {"application.name": name}
    return {"source": source, "corked": corked, "properties": props}


def fake_run(outs, inputs=()):
    def run(cmd, **kw):
        data = {"source-outputs": outs, "sources": SOURCES, "sink-inputs": list(inputs)}[cmd[3]]
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(data), stderr="")
    return run


@pytest.fixture
def det():
    from ecoscribe.platform.linux import detect
    detect._first_seen.clear()
    return detect


def test_app_names(det):
    assert det.app_name("/opt/google/chrome/chrome") == "chrome"
    assert det.app_name("Discord") == "discord"
    assert det.app_name("firefox-bin") == "firefox"
    assert det.app_name("teams-for-linux") == "teams"
    assert det.app_name("ZoomWebviewHost") == "zoom"


def test_capturing_apps_are_mic_uses(det):
    outs = [stream("zoom"), stream("chrome"), stream("pavucontrol", source=1),  # a level meter on a monitor
            stream("pw-record"), stream("firefox", corked=True)]  # our own recorder; a paused capture
    uses = det.read_consent(fake_run(outs, inputs=[stream("chrome")]), clock=lambda: 100.0)
    assert [(u.app, u.talking) for u in uses] == [("chrome", True), ("zoom", False)]
    assert all(u.in_use and u.start == 100000 for u in uses)
    again = det.read_consent(fake_run(outs), clock=lambda: 130.0)
    assert {u.start for u in again} == {100000}  # first seen, kept while it captures


def test_no_pactl_says_unavailable(det):
    def broken(cmd, **kw):
        raise FileNotFoundError("pactl")
    assert det.read_consent(broken) == []
    assert det.health()["mic_api"] == "unavailable"
    det.read_consent(fake_run([]))
    assert det.health()["mic_api"] == "ok"


def test_browser_titles_from_kwin(det, monkeypatch):
    from ecoscribe.platform.linux import kwin

    class B:
        ok, reason = True, ""
    monkeypatch.setattr(kwin, "bridge", lambda *a, **k: B())
    monkeypatch.setattr(kwin, "window_list", lambda: [
        {"app": "com.google.Chrome", "title": "Meet - Weekly sync - Google Chrome"},
        {"app": "org.kde.konsole", "title": "~ : bash"},
        {"app": "firefox", "title": ""}])
    assert det.window_titles() == [("Meet - Weekly sync - Google Chrome", "chrome")]
    B.ok, B.reason = False, "KWin not reachable"
    assert det.window_titles() == [] and det.health()["window_titles"] == "unavailable"


def test_running_apps_from_proc(det, tmp_path):
    for pid, comm in ((10, "slack\n"), (11, "Discord\n"), (12, "chrome\n")):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "comm").write_text(comm)
    (tmp_path / "self").mkdir()
    assert det.running_apps(str(tmp_path)) == {"slack", "discord", "chrome"}


def test_detector_sees_a_linux_call(det):
    """The shared rules on Linux's reads: Zoom on the mic is a meeting after the debounce."""
    from ecoscribe import detect
    d = detect.Detector(debounce_polls=2)
    uses = det.read_consent(fake_run([stream("zoom")]), clock=lambda: 1.0)
    events = [d.update(uses, [], t, running={"zoom"}) for t in (1.0, 3.0, 5.0)]
    started = [e for e in events if e]
    assert [e.kind for e in started] == ["start"] and started[0].app == "zoom"


def test_call_devices_names_the_calls_mic_and_output():
    """dictado-dbae.10: the source a call app records from and the output it plays to, by description."""
    from ecoscribe.platform.linux import audio_route
    data = {
        "sources": [{"index": 1, "name": "alsa_input.usb-mic", "description": "USB Microphone"},
                    {"index": 2, "name": "alsa_output.hdmi.monitor", "description": "Monitor of HDMI",
                     "properties": {"device.class": "monitor"}},
                    {"index": 3, "name": "alsa_input.pci-headset", "description": "Headset Mic"}],
        "sinks": [{"index": 10, "name": "alsa_output.hdmi", "description": "HDMI Speakers"},
                  {"index": 11, "name": "alsa_output.usb-headset", "description": "Headset"}],
        "source-outputs": [
            {"source": 3, "corked": True, "properties": {"application.process.binary": "zoom"}},
            {"source": 1, "corked": False, "properties": {"application.process.binary": "zoom.real"}},
            {"source": 2, "corked": False, "properties": {"application.process.binary": "pw-record"}},
            {"source": 2, "corked": False, "properties": {"application.process.binary": "pavucontrol"}}],
        "sink-inputs": [{"sink": 11, "corked": False, "properties": {"application.process.binary": "zoom"}},
                        {"sink": 10, "corked": False, "properties": {"application.process.binary": "firefox"}}],
    }

    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, json.dumps(data[argv[-1]]), "")

    assert audio_route.call_devices("zoom", run=run) == {"mic": "USB Microphone", "out": "Headset"}
    assert audio_route.call_devices("firefox", run=run) == {"mic": None, "out": "HDMI Speakers"}
    assert ("Monitor of HDMI", "pavucontrol", 1) not in audio_route.sessions(1, run=run)  # a level meter isn't a mic
    assert audio_route.call_devices("teams", run=lambda *a, **k: (_ for _ in ()).throw(OSError())) == \
        {"mic": None, "out": None}


def test_chrome_app_windows_count_as_chrome(det, monkeypatch):
    """A Chrome --app window (an installed web app) has its own class, not com.google.Chrome: its title is still
    chrome's, so a not_calls word in it stops a start (dictado-p49p.1; a Home app window started a recording)."""
    from ecoscribe.platform.linux import kwin

    class B:
        ok, reason = True, ""
    monkeypatch.setattr(kwin, "bridge", lambda *a, **k: B())
    monkeypatch.setattr(kwin, "window_list", lambda: [
        {"app": "com.google.Chrome.flextop.chrome-localhost__-Profile_1", "title": "Home"},  # the Flatpak's app window
        {"app": "chrome-abcdefghijklmnop-Default", "cls": "crx_abcdefghijklmnop", "title": "Pista de voz"},
        {"app": "", "cls": "crx_qrstuvwxyz", "title": "Some web app"},
        {"app": "brave-abcdefghijklmnop-Default", "title": "A Brave app"},
        {"app": "org.kde.konsole", "title": "chrome-ish : bash"}])
    assert det.window_titles() == [("Home", "chrome"), ("Pista de voz", "chrome"), ("Some web app", "chrome"),
                                   ("A Brave app", "brave")]
