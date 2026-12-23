"""SessionRecorder with fake sources, pumped by hand."""
import numpy as np

from ecoscribe.session_rec import SessionRecorder

SR = 16000


class Src:
    def __init__(self, level=0.2, rate=1.0, fail=False, name="fake"):
        self.level_v, self.rate, self.fail, self.device_name = level, rate, fail, name
        self.started = self.stopped = False

    def start(self):
        if self.fail:
            raise OSError("no device")
        self.started = True

    def stop(self):
        self.stopped = True

    def read(self):
        return np.full(int(1600 * self.rate), self.level_v, np.float32)

    def level(self):
        return self.level_v


class Gate:
    def __init__(self):
        self.opened = self.restored = 0

    def open(self):
        self.opened += 1
        return True

    def restore(self):
        self.restored += 1


def make(tmp_path, mic=None, loop=None, gate=None, chunks=None):
    d = tmp_path / "s"
    (d / "audio").mkdir(parents=True)
    rec = SessionRecorder(d, mic_factory=lambda: mic or Src(0.2), loop_factory=lambda: loop or Src(0.1),
                          gate=gate, on_chunk=(lambda t0, a: chunks.append((t0, len(a)))) if chunks is not None else None,
                          threaded=False)
    return d, rec


def decode(p):
    from faster_whisper import decode_audio
    return decode_audio(str(p), sampling_rate=SR)


def test_three_tracks_same_length(tmp_path):
    d, rec = make(tmp_path)
    rec.start()
    for _ in range(30):
        rec.pump()
    durs = rec.stop()
    lens = [len(decode(d / "audio" / f)) for f in ("mic.flac", "system.flac", "mix.flac")]
    assert max(lens) - min(lens) <= 1600
    assert abs(lens[2] - 3 * SR) <= 1600
    assert abs(durs["mix"] - 3.0) < 0.11


def test_mix_is_sum_of_sources(tmp_path):
    d, rec = make(tmp_path)
    rec.start()
    for _ in range(10):
        rec.pump()
    rec.stop()
    assert np.allclose(decode(d / "audio" / "mix.flac")[100:-100], 0.3, atol=0.01)


def test_missing_mic_records_system_only(tmp_path, caplog):
    d, rec = make(tmp_path, mic=Src(fail=True))
    rec.start()
    for _ in range(10):
        rec.pump()
    rec.stop()
    n = 11 * 1600  # 10 pumps + the final one in stop()
    assert len(decode(d / "audio" / "system.flac")) == n
    assert len(decode(d / "audio" / "mix.flac")) == n
    assert len(decode(d / "audio" / "mic.flac")) == n
    assert not decode(d / "audio" / "mic.flac").any()
    assert rec.warnings and "mic" in rec.warnings[0].lower()


def test_lagging_source_is_padded(tmp_path):
    """The mic stream died (delivers nothing): the mix must not stall waiting for it."""
    d, rec = make(tmp_path, mic=Src(rate=0.0))
    rec.start()
    for _ in range(30):
        rec.pump()
    rec.stop()
    assert abs(len(decode(d / "audio" / "mix.flac")) - 30 * 1600) <= 1600


def test_chunks_contiguous(tmp_path):
    chunks = []
    d, rec = make(tmp_path, chunks=chunks)
    rec.start()
    for _ in range(250):  # 25 s of constant sound: forced cuts at 8, 16, 24 s, then the flush
        rec.pump()
    rec.stop()
    t = 0.0
    for t0, n in chunks:
        assert abs(t0 - t) < 1e-6
        t += n / SR
    assert len(chunks) == 4 and abs(t - 25.0) < 0.11


def test_gate_opened_once_restored_once(tmp_path):
    g = Gate()
    d, rec = make(tmp_path, gate=g)
    rec.start()
    rec.pump()
    rec.stop()
    rec.stop()
    assert (g.opened, g.restored) == (1, 1)


def test_levels(tmp_path):
    d, rec = make(tmp_path)
    rec.start()
    assert rec.levels() == (0.2, 0.1)
    rec.stop()


def test_meeting_and_dictation_gates_share_the_mic():
    """Both open the same muted mic: dictation must not re-mute it mid-meeting; the meeting restores it."""
    from ecoscribe.micgate import MicGate

    class Vol:
        mute, level = 1, 0.0

        def GetMute(self): return self.mute
        def GetMasterVolumeLevelScalar(self): return self.level
        def SetMute(self, m, _): self.mute = m
        def SetMasterVolumeLevelScalar(self, v, _): self.level = v
    vol = Vol()
    lister = lambda: [("Microphone (Anker PowerConf C200)", vol)]  # noqa: E731
    meeting_gate = MicGate("Anker PowerConf", lister=lister, sync=True)
    dictation_gate = MicGate("Anker PowerConf", lister=lister, sync=True)
    assert meeting_gate.open() and (vol.mute, vol.level) == (0, 0.8)
    assert dictation_gate.open() is False  # already open: nothing to save
    dictation_gate.restore()
    assert (vol.mute, vol.level) == (0, 0.8)  # still open for the meeting
    meeting_gate.restore()
    assert (vol.mute, vol.level) == (1, 0.0)


# ---- a mic that can't open at the start, or is lost to a failed switch, comes back (dictado-swgc) ----
class Desk:
    """The mics of an invented desk: `on` are the ones that open right now."""

    def __init__(self, *on, configured="Desk Mic"):
        self.on, self.configured, self.made = set(on), configured, []

    def __call__(self):
        self.made.append(DeskMic(self))
        return self.made[-1]


class DeskMic(Src):
    def __init__(self, desk):
        super().__init__(0.2)
        self.desk, self.device_name = desk, desk.configured

    def start(self):
        if self.device_name not in self.desk.on:
            raise OSError("Invalid sample rate")
        self.started = True

    def switch(self, name):
        self.stop()
        self.started, self.device_name = False, name
        self.start()

    def read(self):
        return super().read() if self.started else np.zeros(0, np.float32)

    def level(self):
        return self.level_v if self.started else 0.0


def meeting(tmp_path, desk, **kw):
    (tmp_path / "s" / "audio").mkdir(parents=True)
    return SessionRecorder(tmp_path / "s", mic_factory=desk, loop_factory=lambda: Src(0.1), threaded=False, **kw)


def test_a_mic_that_failed_at_the_start_records_as_soon_as_it_works(tmp_path):
    desk = Desk()
    rec = meeting(tmp_path, desk)
    rec.start()
    for _ in range(25):
        rec.pump()
    assert rec.retry_mic() is False and rec.levels()[0] == 0.0
    desk.on.add("Desk Mic")
    assert rec.retry_mic() is True and rec.names()[0] == "Desk Mic"
    assert rec.retry_mic() is False and len(desk.made) == 3  # it records: nothing more to open
    for _ in range(24):
        rec.pump()
    rec.stop()  # one more pump: 5 s in all
    mic, system = (decode(tmp_path / "s" / "audio" / f"{k}.flac") for k in ("mic", "system"))
    assert len(mic) == len(system) == 50 * 1600
    assert not mic[:25 * 1600 - 200].any()  # silence until it came back, and its sound at its own time, not earlier
    assert np.allclose(mic[25 * 1600 + 200:-200], 0.2, atol=0.01)
    assert all(m.stopped for m in desk.made)  # the ones that failed were closed too


def test_the_button_brings_a_failed_mic_back_with_the_mic_it_names(tmp_path):
    from ecoscribe.meet_sources import Sources, ask
    desk = Desk("Headset Mic")
    rec = meeting(tmp_path, desk)
    rec.start()
    src = Sources(tmp_path, rec)
    ask(tmp_path, "mic", "Headset Mic")
    assert src.tick()["mic_name"] == "Headset Mic"
    assert src.tick()["mic"] == 0.2
    rec.stop()


def test_a_mic_asked_for_while_it_is_off_is_the_one_tried_from_then_on(tmp_path):
    desk = Desk()
    rec = meeting(tmp_path, desk)
    rec.start()
    assert rec.switch("mic", "Headset Mic") is False
    desk.on |= {"Headset Mic", "Desk Mic"}
    assert rec.retry_mic() is True and rec.names()[0] == "Headset Mic"
    rec.stop()


def test_a_switch_that_fails_gives_the_old_mic_back(tmp_path):
    desk = Desk("Desk Mic")
    rec = meeting(tmp_path, desk)
    rec.start()
    assert rec.switch("mic", "Headset Mic") is False  # its battery is flat
    assert rec.retry_mic() is True and rec.names()[0] == "Desk Mic"
    rec.stop()


def test_the_recorder_retries_the_mic_by_itself(tmp_path):
    import time
    desk = Desk()
    rec = meeting(tmp_path, desk, retry_s=0.02)
    rec.threaded = True
    rec.start()
    desk.on.add("Desk Mic")
    end = time.monotonic() + 3
    while time.monotonic() < end and rec.names()[0] != "Desk Mic":
        time.sleep(0.01)
    assert rec.names()[0] == "Desk Mic"
    rec.stop()


def test_a_mic_that_opens_while_the_meeting_stops_is_closed(tmp_path):
    desk = Desk()
    rec = meeting(tmp_path, desk)
    rec.start()

    class Late(DeskMic):
        def start(self):
            rec.stop()  # the user stopped the meeting while the mic was opening
            self.started = True
    late = Late(desk)
    rec.mic_factory = lambda: late
    assert rec.retry_mic() is False and late.stopped


def test_a_mic_that_opens_gets_its_own_time_before_it_counts_as_silent(tmp_path):
    from ecoscribe.meet_sources import FOLLOW_S, Sources
    desk, now = Desk(), [1000.0]
    rec = meeting(tmp_path, desk)
    rec.start()
    src = Sources(tmp_path, rec, clock=lambda: now[0])
    now[0] += FOLLOW_S * 2
    assert src.tick()["mic_quiet_s"] == FOLLOW_S * 2
    desk.on.add("Desk Mic")
    rec.retry_mic()
    rec.mic.level_v = 0.0  # nobody has said anything yet
    assert src.tick()["mic_quiet_s"] == 0
    rec.stop()


def test_a_switched_mic_is_heard_at_its_own_time_too(tmp_path):
    desk = Desk("Desk Mic", "Headset Mic")
    rec = meeting(tmp_path, desk)
    rec.start()
    rec.mic.rate = 0.0  # the old mic gives nothing for 0.5 s, less than the pump waits for before it fills in
    for _ in range(5):
        rec.pump()
    assert rec.switch("mic", "Headset Mic")
    rec.mic.rate = 1.0
    for _ in range(4):
        rec.pump()
    rec.stop()
    mic = decode(tmp_path / "s" / "audio" / "mic.flac")
    assert len(mic) == 10 * 1600 and not mic[:5 * 1600 - 200].any() and mic[5 * 1600 + 200:].all()


def test_a_retry_sees_a_mic_plugged_in_since_the_start():
    """PortAudio lists the devices once per start of its own; PipeWire's list is always fresh."""
    from ecoscribe.config import AudioCfg
    from ecoscribe.session_rec import MicSource

    class Sd:
        calls = []

        def _terminate(self):
            self.calls.append("off")
            raise RuntimeError("not running")

        def _initialize(self):
            self.calls.append("on")
    MicSource(AudioCfg(host="PipeWire"), sd_module=Sd()).refresh()
    assert Sd.calls == []
    MicSource(AudioCfg(host="Core Audio"), sd_module=Sd()).refresh()
    assert Sd.calls == ["off", "on"]
