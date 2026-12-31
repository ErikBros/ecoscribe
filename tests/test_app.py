import json
import threading
import time
from dataclasses import replace

import numpy as np
import pytest

from ecoscribe import app as app_mod
from ecoscribe.app import App
from ecoscribe.config import Config
from ecoscribe.deliver import DeliveryResult
from ecoscribe.engine import Result

SR = 16000


class FakeRecorder:
    def __init__(self, seconds=1.0):
        self.seconds = seconds
        self.recording = False
        self.aborted = 0

    def begin(self): self.recording = True
    def end(self):
        self.recording = False
        return np.zeros(int(self.seconds * SR), np.float32)
    def abort(self):
        self.recording = False
        self.aborted += 1
    def level(self): return 0.0


class FakeEngine:
    def __init__(self, delay=0.0, fail_first=False):
        self.delay, self.fail_first, self.n = delay, fail_first, 0

    def transcribe(self, audio):
        self.n += 1
        time.sleep(self.delay)
        if self.fail_first and self.n == 1:
            raise RuntimeError("cuda boom")
        return Result(text=f"text {self.n} ", lang="en", speech_s=1.0, ms=5)


class FakeGate:
    def __init__(self): self.opened = self.restored = 0
    def open(self): self.opened += 1; return True
    def restore(self): self.restored += 1


class FakeUi:
    has_live = True

    def __init__(self): self.events = []
    def __getattr__(self, name):
        return lambda *a: self.events.append((name, *a))


def make(tmp_path, rec=None, eng=None, **limits):
    cfg = Config()
    for k, v in limits.items():
        setattr(cfg.limits, k, v)
    delivered = []

    def deliver(text):
        delivered.append(text)
        return DeliveryResult(True, "x.exe", "ok")

    app = App(cfg, rec or FakeRecorder(), eng or FakeEngine(), deliver, FakeUi(), gate=FakeGate(),
              history_path=tmp_path / "h.jsonl", window_title=lambda: "")
    app.start()
    return app, delivered


def wait(pred, t=3.0):
    end = time.monotonic() + t
    while time.monotonic() < end and not pred():
        time.sleep(0.01)
    return pred()


def test_toggle_cycle_delivers(tmp_path):
    app, out = make(tmp_path)
    app.on_action("toggle"); assert app.state == "recording"
    app.on_action("toggle"); assert app.state == "idle"
    assert wait(lambda: out == ["text 1 "])
    hist = tmp_path / "h.jsonl"  # written just after the paste: wait for it, don't race it
    assert wait(lambda: hist.exists() and hist.read_text(encoding="utf-8").strip())
    h = [json.loads(l) for l in hist.read_text(encoding="utf-8").splitlines()]
    assert h[0]["text"] == "text 1 " and h[0]["pasted"] is True
    assert app.gate.opened == 1 and app.gate.restored == 1
    app.shutdown()


def test_a_dictation_waits_for_the_model_before_it_is_transcribed(tmp_path):
    """dictado-7t38: on a PC without a GPU, model_wait holds the dictation until the CPU model is there."""
    eng, order = FakeEngine(), []
    real = eng.transcribe
    eng.transcribe = lambda audio: order.append("transcribe") or real(audio)
    app, out = make(tmp_path, eng=eng)
    app.model_wait = lambda: order.append("wait")
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: out == ["text 1 "]) and order == ["wait", "transcribe"]
    app.shutdown()


def test_cancel_discards(tmp_path):
    rec = FakeRecorder()
    app, out = make(tmp_path, rec=rec)
    app.on_action("toggle"); app.on_action("cancel")
    assert app.state == "idle" and rec.aborted == 1 and app.gate.restored == 1
    time.sleep(0.2)
    assert out == []
    app.shutdown()


def test_cancel_when_idle_is_noop(tmp_path):
    app, out = make(tmp_path)
    app.on_action("cancel")
    assert app.state == "idle"
    app.shutdown()


def test_short_recording_discarded(tmp_path):
    app, out = make(tmp_path, rec=FakeRecorder(seconds=0.1))
    app.on_action("toggle"); app.on_action("toggle")
    time.sleep(0.2)
    assert out == [] and app.engine.n == 0
    app.shutdown()


def test_jobs_deliver_in_order(tmp_path):
    app, out = make(tmp_path, eng=FakeEngine(delay=0.3))
    app.on_action("toggle"); app.on_action("toggle")
    time.sleep(0.05)
    app.on_action("toggle"); assert app.state == "recording"  # can dictate again while busy
    app.on_action("toggle")
    assert wait(lambda: out == ["text 1 ", "text 2 "])
    app.shutdown()


def test_engine_exception_keeps_worker_alive(tmp_path):
    app, out = make(tmp_path, eng=FakeEngine(fail_first=True))
    app.on_action("toggle"); app.on_action("toggle")
    time.sleep(0.2)
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: out == ["text 2 "])
    assert any(e[0] == "flash" for e in app.ui.events)
    app.shutdown()


def test_max_length_autostops(tmp_path):
    app, out = make(tmp_path, max_record_s=0.2)
    app.on_action("toggle")
    assert wait(lambda: out == ["text 1 "])
    assert app.state == "idle"
    app.shutdown()


def test_toggle_ignored_while_loading(tmp_path):
    app, out = make(tmp_path)
    app.ready = False
    app.on_action("toggle")
    assert app.state == "idle"
    app.shutdown()


def test_copy_last(tmp_path, monkeypatch):
    copied = []
    monkeypatch.setattr("ecoscribe.app.set_clipboard_text", lambda s, private=True: copied.append(s))
    app, out = make(tmp_path)
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: out)
    app.copy_last()
    assert copied == ["text 1 "]
    app.shutdown()


def test_concurrent_toggles_are_serialized(tmp_path):
    app, out = make(tmp_path)
    ts = [threading.Thread(target=app.on_action, args=("toggle",)) for _ in range(10)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert app.state == "idle"
    assert wait(lambda: len(out) == 5)
    app.shutdown()


def test_start_failure_rolls_back_and_remutes(tmp_path):
    class BadRecorder(FakeRecorder):
        def begin(self):
            raise OSError("no mic")
    app, out = make(tmp_path, rec=BadRecorder())
    app.on_action("toggle")
    assert app.state == "idle"
    assert app.gate.opened == 1 and app.gate.restored == 1
    assert any(e[0] == "flash" for e in app.ui.events)
    app.on_action("toggle")  # still usable (and still failing cleanly)
    assert app.state == "idle"
    app.shutdown()


def flashes(app):
    return [e[1] for e in app.ui.events if e[0] == "flash"]


def test_no_speech_flashes(tmp_path):
    class Silent(FakeEngine):
        def transcribe(self, audio):
            return Result(text="", lang="en", speech_s=0.0, ms=5)
    app, out = make(tmp_path, eng=Silent())
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: any(f.startswith("Didn't hear you") for f in flashes(app)))
    assert out == []
    assert not [e for e in app.ui.events if e[0] == "prompt"]  # once: just the pill
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: [e for e in app.ui.events if e[0] == "prompt"])  # twice in a row: the box with a fix
    kind, mic = [e for e in app.ui.events if e[0] == "prompt"][0][1:3]
    assert kind == "nomic" and mic
    app.shutdown()


def test_mic_label():
    from ecoscribe.app import _mic_label
    assert _mic_label("Microphone (Anker PowerConf C20") == "Anker PowerConf C20"
    assert _mic_label("Built-in Microphone") == "Built-in Microphone" and _mic_label("") == ""


def test_short_flashes(tmp_path):
    app, out = make(tmp_path, rec=FakeRecorder(seconds=0.1))
    app.on_action("toggle"); app.on_action("toggle")
    assert "Too short" in flashes(app)
    app.shutdown()


def test_mic_not_open_at_stop_flashes(tmp_path):
    class NoStream(FakeRecorder):
        last_stream_ok = False
        def end(self):
            self.recording = False
            return np.zeros(0, np.float32)
    app, out = make(tmp_path, rec=NoStream())
    app.on_action("toggle"); app.on_action("toggle")
    assert any("mic" in f.lower() for f in flashes(app))
    app.shutdown()


def test_instant_tap_with_working_mic_says_short_not_no_mic(tmp_path):
    class Instant(FakeRecorder):
        last_stream_ok = True
        def end(self):
            self.recording = False
            return np.zeros(0, np.float32)
    app, out = make(tmp_path, rec=Instant())
    app.on_action("toggle"); app.on_action("toggle")
    assert "Too short" in flashes(app)
    app.shutdown()


def test_cpu_fallback_flashes_once(tmp_path):
    eng = FakeEngine()
    eng.device = "cpu"
    app, out = make(tmp_path, eng=eng)
    for _ in range(2):
        app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: len(out) == 2)
    assert sum("GPU" in f for f in flashes(app)) == 1
    app.shutdown()


class StreamingRecorder(FakeRecorder):
    """Hands out 0.1 s chunks while recording, like the real one (for the live text)."""

    def __init__(self, seconds=1.0):
        super().__init__(seconds)
        self.chunks = []

    def begin(self):
        super().begin()
        self.chunks = []

        def feed():
            while self.recording:
                self.chunks.append(np.full(SR // 10, 0.1, np.float32))
                time.sleep(0.02)
        threading.Thread(target=feed, daemon=True).start()

    def chunks_since(self, i):
        return list(self.chunks[i:]), len(self.chunks)


class PreviewEngine(FakeEngine):
    def __init__(self):
        super().__init__()
        self.previews = []

    def preview(self, audio, lang=None, prefer=None):
        self.previews.append(len(audio))
        return Result(text=f"oigo {len(self.previews)}", lang="es", speech_s=1.0, ms=1)


def test_live_text_while_recording_then_the_real_paste(tmp_path, monkeypatch):
    monkeypatch.setattr(App, "LIVE_EVERY_S", 0.05)
    eng = PreviewEngine()
    app, out = make(tmp_path, rec=StreamingRecorder(), eng=eng)
    app.on_action("toggle")
    assert wait(lambda: any(e[0] == "live" for e in app.ui.events))
    app.on_action("toggle")
    assert wait(lambda: out)
    n = len(eng.previews)
    time.sleep(0.2)
    assert len(eng.previews) == n  # stopped with the recording
    assert out == ["text 1 "]  # the careful pass is what gets pasted, never the preview
    assert [e for e in app.ui.events if e[0] == "live"][0][1] == "oigo 1"


def test_live_text_off_in_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(App, "LIVE_EVERY_S", 0.05)
    eng = PreviewEngine()
    app, out = make(tmp_path, rec=StreamingRecorder(), eng=eng)
    app.cfg.ui.live_text = False
    app.on_action("toggle")
    time.sleep(0.3)
    app.on_action("toggle")
    assert wait(lambda: out) and eng.previews == []


def test_a_much_too_short_result_keeps_its_audio(tmp_path):
    class Terse(FakeEngine):
        def transcribe(self, audio):
            return Result(text="Una frase. ", lang="es", speech_s=30.0, ms=5)
    app, out = make(tmp_path, rec=FakeRecorder(seconds=30.0), eng=Terse())
    app.on_action("toggle")
    app.on_action("toggle")
    assert wait(lambda: out)
    full = 30 * SR * 4  # written just after the paste: wait for it, don't race it
    assert wait(lambda: [f for f in (tmp_path / "suspect").glob("*-es.f32") if f.stat().st_size == full])
    kept = list((tmp_path / "suspect").glob("*-es.f32"))
    assert len(kept) == 1 and kept[0].stat().st_size == full


def test_no_live_text_when_the_pill_cannot_show_it(tmp_path, monkeypatch):
    """The Mac pill has no live() yet (dictado-ayq): no previews, no GPU spent on them."""
    monkeypatch.setattr(App, "LIVE_EVERY_S", 0.05)
    eng = PreviewEngine()
    app, out = make(tmp_path, rec=StreamingRecorder(), eng=eng)
    app.ui.has_live = False
    app.on_action("toggle")
    time.sleep(0.3)
    app.on_action("toggle")
    assert wait(lambda: out) and eng.previews == []


def test_no_text_box_says_where_the_text_is(tmp_path):
    cfg = Config()
    ui = FakeUi()
    app = App(cfg, FakeRecorder(), FakeEngine(), lambda t: DeliveryResult(False, "explorer.exe", "no_text_box"), ui,
              history_path=tmp_path / "h.jsonl")
    app.start()
    app.on_action("toggle")
    app.on_action("toggle")
    assert wait(lambda: ("flash", f"No text box here: copied, paste with {app_mod.PASTE_KEYS}", 4.0) in ui.events)
    hist = tmp_path / "h.jsonl"  # written just after the flash: wait for it, don't race it
    assert wait(lambda: hist.exists() and hist.read_text(encoding="utf-8").strip())
    rec = json.loads(hist.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["pasted"] is False  # Home's Last dictation says "not pasted: copy it from here"


class ScoringEngine(FakeEngine):
    """An engine that can say how sure it was of each word (dictado-9jc.1)."""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.scored = []

    def word_confidence(self, audio, lang=None, words=None):
        self.scored.append(lang)
        return [("text", 0.99), ("one", 0.95), ("Tromsø", 0.3)]


def test_clarity_is_saved_after_the_paste_when_insights_is_on(tmp_path):
    eng = ScoringEngine()
    app, out = make(tmp_path, eng=eng)
    app.cfg.ui.insights = True
    app.on_action("toggle"); app.on_action("toggle")
    hist = tmp_path / "h.jsonl"  # the line comes first, its clarity right after (dictado-h1vn.1)
    assert wait(lambda: hist.exists() and "clarity" in hist.read_text(encoding="utf-8"))
    h = json.loads(hist.read_text(encoding="utf-8").splitlines()[0])
    assert out == ["text 1 "] and eng.scored == ["en"]
    assert h["clarity"] == 67 and h["heard"] == 3 and h["unsure"] == ["Tromsø"] and h["speech_s"] == 1.0
    app.shutdown()


def test_the_history_line_does_not_wait_for_the_clarity_pass(tmp_path):
    """dictado-h1vn.1: a long dictation's clarity pass can take a minute; History shows it at once."""
    release = threading.Event()

    class Slow(ScoringEngine):
        def word_confidence(self, audio, lang=None, words=None):
            release.wait(5)
            return super().word_confidence(audio, lang, words)
    app, out = make(tmp_path, eng=Slow())
    app.cfg.ui.insights = True
    hist = tmp_path / "h.jsonl"
    app.on_action("toggle"); app.on_action("toggle")
    try:
        assert wait(lambda: hist.exists() and hist.read_text(encoding="utf-8").strip(), 2.0)
        h = json.loads(hist.read_text(encoding="utf-8").splitlines()[0])
        assert h["text"] and h["id"] and "clarity" not in h  # there before the pass returns
    finally:
        release.set()
    assert wait(lambda: "clarity" in hist.read_text(encoding="utf-8"))
    lines = hist.read_text(encoding="utf-8").splitlines()
    h2 = json.loads(lines[0])
    assert len(lines) == 1 and h2["id"] == h["id"] and h2["clarity"] == 67 and h2["unsure"] == ["Tromsø"]
    app.shutdown()


def test_no_clarity_pass_when_insights_is_off_or_a_dictation_is_waiting(tmp_path):
    eng = ScoringEngine()
    app, out = make(tmp_path, eng=eng)
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: (tmp_path / "h.jsonl").exists())
    assert eng.scored == [] and "clarity" not in json.loads((tmp_path / "h.jsonl").read_text(encoding="utf-8"))
    app.shutdown()

    eng = ScoringEngine(delay=0.3)
    (tmp_path / "b").mkdir()
    app, out = make(tmp_path / "b", eng=eng)
    app.cfg.ui.insights = True
    app.on_action("toggle"); app.on_action("toggle")
    time.sleep(0.05)
    app.on_action("toggle"); app.on_action("toggle")  # the second waits while the first is transcribed
    assert wait(lambda: len(out) == 2) and wait(lambda: len(eng.scored) == 1)
    assert eng.scored == ["en"]  # only the last one, once nothing was waiting
    app.shutdown()


@pytest.mark.parametrize("seconds, lang, scored", [
    (31.0, "en", []),        # long: the pass would transcribe all of it again
    (5.0, "es+en", []),      # mixed: the same
    (30.0, "en", ["en"]),    # one window, one language: still scored
    (5.0, "en", ["en"]),
])
def test_a_long_or_mixed_dictation_gets_no_clarity_pass(tmp_path, seconds, lang, scored):
    """dictado-bl1a: that pass kept the speech engine busy, and the next dictation had to wait for it."""
    class Eng(ScoringEngine):
        def transcribe(self, audio):
            return replace(super().transcribe(audio), lang=lang)
    eng = Eng()
    app, out = make(tmp_path, rec=FakeRecorder(seconds), eng=eng)
    app.cfg.ui.insights = True
    checked, real = threading.Event(), app._clarity

    def clarity(*a):
        try:
            return real(*a)
        finally:
            checked.set()
    app._clarity = clarity
    app.on_action("toggle"); app.on_action("toggle")
    assert checked.wait(5) and len(out) == 1
    assert eng.scored == scored
    app.shutdown()


def test_the_pill_is_not_kept_busy_by_the_clarity_pass(tmp_path):
    class Slow(ScoringEngine):
        def word_confidence(self, audio, lang=None, words=None):
            seen.append(app._pending)
            return super().word_confidence(audio, lang, words)
    seen = []
    app, out = make(tmp_path, eng=Slow())
    app.cfg.ui.insights = True
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: seen) and seen == [0]
    app.shutdown()


def test_who_it_was_for_is_saved_but_never_the_window_title(tmp_path):
    """dictado-9jc.2: a browser tab on a mail site is a message to a person; the title isn't kept."""
    app = App(Config(), FakeRecorder(), FakeEngine(), lambda t: DeliveryResult(True, "chrome.exe", "ok"), FakeUi(),
              history_path=tmp_path / "h.jsonl", window_title=lambda: "Invented subject - Inbox - Gmail - Google Chrome")
    app.start()
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: (tmp_path / "h.jsonl").exists())
    line = (tmp_path / "h.jsonl").read_text(encoding="utf-8")
    assert json.loads(line)["to"] == "people" and "Invented subject" not in line
    app.shutdown()


def test_a_translated_app_name_still_counts_by_its_id(tmp_path):
    """dictado-uee: the app id read at the paste wins over the target's (translated) name."""
    app = App(Config(), FakeRecorder(), FakeEngine(), lambda t: DeliveryResult(True, "Meddelanden", "ok"), FakeUi(),
              history_path=tmp_path / "h.jsonl", window_title=lambda: "", app_id=lambda: "messages")
    app.start()
    app.on_action("toggle"); app.on_action("toggle")
    assert wait(lambda: (tmp_path / "h.jsonl").exists())
    assert json.loads((tmp_path / "h.jsonl").read_text(encoding="utf-8"))["to"] == "people"
    app.shutdown()


def test_the_pill_notes_fillers_and_hedges_after_a_message_to_a_person_when_switched_on(tmp_path):
    """dictado-9jc.3: opt-in, only to people, neutral; off by default."""
    class Hedgy(FakeEngine):
        def transcribe(self, audio):
            return Result(text="Like, I think maybe we go. ", lang="en", speech_s=1.0, ms=5)

    def run(on, target):
        ui = FakeUi()
        cfg = Config()
        cfg.ui.speech_feedback = on
        app = App(cfg, FakeRecorder(), Hedgy(), lambda t: DeliveryResult(True, target, "ok"), ui,
                  history_path=tmp_path / f"{on}{target}.jsonl", window_title=lambda: "")
        app.start()
        app.on_action("toggle"); app.on_action("toggle")
        assert wait(lambda: (tmp_path / f"{on}{target}.jsonl").exists())
        app.shutdown()
        return [e for e in ui.events if e[0] == "flash"]

    assert ("flash", "like · maybe · i think", 2.5) in run(True, "slack.exe")
    assert run(False, "slack.exe") == [] and run(True, "claude.exe") == []


class LangEngine(FakeEngine):
    """Says which language it was asked for (Retry in a given language, dictado-a2r)."""
    def transcribe(self, audio, lang=None, **kw):
        self.n += 1
        return Result(text=f"take {self.n} in {lang or 'auto'} ", lang=lang or "en", speech_s=1.0, ms=5)


def test_retry_a_dictation_from_its_kept_audio(tmp_path, monkeypatch):
    copied = []
    monkeypatch.setattr(app_mod, "set_clipboard_text", lambda s, **kw: copied.append(s))
    app, out = make(tmp_path, eng=LangEngine())
    app.on_action("toggle"); app.on_action("toggle")
    hist = tmp_path / "h.jsonl"
    assert wait(lambda: hist.exists() and hist.read_text(encoding="utf-8").strip())
    rec = json.loads(hist.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["id"] and rec["audio"] is True
    assert wait(lambda: (tmp_path / "recent" / f"{rec['id']}.wav").exists())
    r = app.retry(rec["id"], "sv")
    assert r["ok"] and r["text"] == "take 2 in sv " and r["lang"] == "sv"
    again = json.loads(hist.read_text(encoding="utf-8").splitlines()[-1])
    assert again["id"] == rec["id"] and again["text"] == "take 2 in sv " and again["retried"] is True
    assert copied == ["take 2 in sv "]
    assert app.retry("nope", None)["ok"] is False
    app.shutdown()


def test_only_the_last_dictations_keep_their_audio(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "KEEP_AUDIO", 2)
    app, out = make(tmp_path)
    for i in range(3):
        app.on_action("toggle"); app.on_action("toggle")
        assert wait(lambda: len(out) == i + 1)
        assert wait(lambda: (tmp_path / "h.jsonl").exists()
                    and len((tmp_path / "h.jsonl").read_text(encoding="utf-8").splitlines()) == i + 1)
    assert wait(lambda: len(list((tmp_path / "recent").glob("*.wav"))) == 2)
    app.shutdown()
