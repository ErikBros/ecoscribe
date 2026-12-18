"""Linux mics and system audio (dictado-dbae.9): PipeWire's source list, picking a mic by its description, the
pw-record system track. Fakes only: no PipeWire needed."""
import json
import subprocess
import sys
import time

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux audio")

SOURCES = [
    {"name": "alsa_output.hdmi.monitor", "description": "Monitor of HDMI", "properties": {"device.class": "monitor"}},
    {"name": "alsa_input.usb-conf.analog-stereo", "description": "Conference Speaker Analog Stereo", "properties": {}},
    {"name": "alsa_input.usb-desk.mic", "description": "USB Audio Microphone", "properties": {}},
    {"name": "alsa_output.usb-desk.speaker.monitor", "description": "Monitor of USB Audio Speakers", "properties": {}},
]
SINKS = [{"name": "alsa_output.hdmi", "description": "HDMI"},
         {"name": "alsa_output.usb-desk.speaker", "description": "USB Audio Speakers"}]


def fake_run(default_source="alsa_input.usb-conf.analog-stereo", default_sink="alsa_output.usb-desk.speaker"):
    def run(cmd, **kw):
        out = ""
        if cmd[:3] == ["pactl", "--format=json", "list"]:
            out = json.dumps(SOURCES if cmd[3] == "sources" else SINKS)
        elif cmd[:2] == ["pactl", "get-default-source"]:
            out = default_source + "\n"
        elif cmd[:2] == ["pactl", "get-default-sink"]:
            out = default_sink + "\n"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    return run


class SD:
    def query_devices(self):
        return [{"name": "HDA: hw:0", "max_input_channels": 2}, {"name": "pipewire", "max_input_channels": 64},
                {"name": "default", "max_input_channels": 64}]

    def check_input_settings(self, device=None, samplerate=None, channels=None):
        assert device == 1 and samplerate == 16000 and channels == 1  # "pipewire", by index


class ListedButMuteSD(SD):
    """The system devices are listed, but PortAudio can't open an input on them."""
    def check_input_settings(self, device=None, samplerate=None, channels=None):
        raise RuntimeError("Error opening InputStream: Invalid sample rate [PaErrorCode -9997]")


def test_mic_list_has_no_monitors():
    from ecoscribe.platform.linux import audio
    assert audio.input_names(fake_run()) == ["Conference Speaker Analog Stereo", "USB Audio Microphone"]


def test_pick_a_mic_by_its_description():
    from ecoscribe.platform.linux import audio
    env = {}
    idx, name, found = audio.pick_mic(SD(), "usb audio micro", fake_run(), env)
    assert (idx, name, found) == (1, "USB Audio Microphone", True)
    assert env["PIPEWIRE_NODE"] == "alsa_input.usb-desk.mic"


def test_no_mic_picked_is_the_default_by_its_name():
    from ecoscribe.platform.linux import audio
    env = {"PIPEWIRE_NODE": "left over"}
    assert audio.pick_mic(SD(), "", fake_run(), env) == (None, "Conference Speaker Analog Stereo", True)
    assert "PIPEWIRE_NODE" not in env


def test_a_gone_mic_falls_back_and_says_so():
    from ecoscribe.platform.linux import audio
    env = {}
    idx, name, found = audio.pick_mic(SD(), "Headset that is unplugged", fake_run(), env)
    assert idx is None and not found and name == "Conference Speaker Analog Stereo"


def test_no_pactl_is_the_system_default():
    from ecoscribe.platform.linux import audio

    def broken(cmd, **kw):
        raise FileNotFoundError(cmd[0])
    assert audio.input_names(broken) == []
    assert audio.pick_mic(SD(), "", broken, {}) == (None, "System default", True)


def _samples(n, value=0.25):
    return np.full(n, value, np.float32).tobytes()


def test_system_track_from_pw_record(tmp_path):
    """A fake pw-record (python printing float32) feeds the track; the argv names the default output's sink."""
    from ecoscribe.platform.linux import audio
    script = tmp_path / "fake_pw.py"
    script.write_text("import sys, numpy as np, time\n"
                      "sys.stdout.buffer.write(np.full(8000, 0.25, np.float32).tobytes()); sys.stdout.flush()\n"
                      "time.sleep(5)\n")
    lb = audio.Loopback(check_s=None, command=[sys.executable, str(script)], run=fake_run())
    assert "alsa_output.usb-desk.speaker" in audio.Loopback(check_s=None, run=fake_run())._argv(
        "alsa_output.usb-desk.speaker")
    lb.start()
    try:
        got = np.zeros(0, np.float32)
        end = time.monotonic() + 5
        while time.monotonic() < end and (got > 0.2).sum() < 8000:
            got = np.concatenate([got, lb.read()])
            time.sleep(0.05)
        assert (got > 0.2).sum() == 8000  # every sample, as sent: no resampling on the way
        assert lb.device_name == "USB Audio Speakers"
    finally:
        lb.stop()


def test_follows_a_new_default_output():
    from ecoscribe.platform.linux import audio
    opened = []
    lb = audio.Loopback(check_s=None, run=fake_run())
    lb._open = lambda: (opened.append(lb._sink()[0]), setattr(lb, "_target", lb._sink()[0]),
                        setattr(lb, "_proc", type("P", (), {"poll": lambda s: None})()))
    lb._close = lambda: None
    lb.check_device()
    lb.check_device()  # same output, still running: nothing to do
    lb.run = fake_run(default_sink="alsa_output.hdmi")  # headphones off: HDMI is the default now
    lb.check_device()
    assert opened == ["alsa_output.usb-desk.speaker", "alsa_output.hdmi"]
    lb.want = "USB Audio Speakers"  # the meeting follows the call's output
    lb.check_device()
    assert opened[-1] == "alsa_output.usb-desk.speaker"


class RawOnlySD:
    """PortAudio through an ALSA that can't load the PipeWire plugin (dictado-dw8m): raw cards only."""
    def query_devices(self):
        return [{"name": "HDA NVidia: HDMI 0 (hw:1,3)", "max_input_channels": 0},
                {"name": "USB Audio: - (hw:3,0)", "max_input_channels": 2}]


def test_audio_check_needs_the_system_sound_devices(capsys):
    """dictado-diun: `Ecoscribe --audio-check` fails a build whose PortAudio can't reach PipeWire, before it counts
    as installed."""
    from ecoscribe.platform.linux import audio
    assert audio.system_inputs(SD()) == ["pipewire", "default"]
    assert audio.system_inputs(RawOnlySD()) == []
    lines = []
    assert audio.audio_check(SD(), out=lines.append) == 0 and "pipewire" in lines[0]
    assert audio.audio_check(RawOnlySD(), out=lines.append) == 1 and "no mic can open" in lines[1]
    assert audio.audio_check(ListedButMuteSD(), out=lines.append) == 1 and "can't open" in lines[2]
    from ecoscribe.__main__ import parse
    assert parse(["--audio-check"]).audio_check


def test_the_app_says_when_it_cant_reach_the_system_sound(monkeypatch):
    from ecoscribe import audio as rec
    from ecoscribe.config import AudioCfg
    from ecoscribe.platform.linux import audio
    monkeypatch.setattr(audio, "sources", lambda run=None: [])
    monkeypatch.setattr(audio, "_default", lambda kind, run=None: "")
    said = []
    r = rec.Recorder(AudioCfg(device="", host="PipeWire"), sd_module=RawOnlySD(), on_warning=said.append)
    r._resolve(); r._resolve()
    assert len(said) == 1 and "system's sound" in said[0]
    said.clear()
    r = rec.Recorder(AudioCfg(device="", host="PipeWire"), sd_module=SD(), on_warning=said.append)
    r._resolve()
    assert said == []
