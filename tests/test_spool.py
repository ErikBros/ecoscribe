"""The dictation in progress on disk, recovered after a crash (t0u.37)."""
import json
import time
import wave

import numpy as np
import pytest

from ecoscribe import app as app_mod
from ecoscribe import spool as spool_mod
from ecoscribe.app import App
from ecoscribe.config import Config
from ecoscribe.deliver import DeliveryResult
from ecoscribe.engine import Result
from ecoscribe.spool import Spool
from tests.test_app import FakeEngine, FakeGate, FakeUi, wait

SR = 16000


class ChunkRecorder:
    """Records 0.1 s chunks while 'recording'; exposes them like audio.Recorder."""

    def __init__(self):
        self.chunks, self.recording = [], False

    def begin(self):
        self.recording, self.chunks = True, []

    def add(self, seconds):
        self.chunks.append(np.full(int(seconds * SR), 0.25, np.float32))

    def chunks_since(self, i):
        return list(self.chunks[i:]), len(self.chunks)

    def end(self):
        self.recording = False
        return np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.float32)

    def abort(self):
        self.recording = False

    def level(self):
        return 0.0


def make(tmp_path, rec, eng=None):
    app = App(Config(), rec, eng or FakeEngine(), lambda t: DeliveryResult(True, "x.exe", "ok"), FakeUi(),
              gate=FakeGate(), history_path=tmp_path / "h.jsonl", spool=Spool(tmp_path / "spool"))
    app.start()
    return app


def test_recording_reaches_disk_while_you_talk(tmp_path, monkeypatch):
    monkeypatch.setattr(spool_mod, "FLUSH_S", 0.05)
    rec = ChunkRecorder()
    app = make(tmp_path, rec)
    app.on_action("toggle")
    rec.add(1.0)
    rec.add(1.0)
    [f] = list((tmp_path / "spool").glob("rec-*.f32"))
    assert wait(lambda: f.stat().st_size == 2 * SR * 4)  # 2 s of float32, before any stop
    app.on_action("toggle")
    assert wait(lambda: not f.exists())  # delivered: gone


def test_cancel_and_too_short_leave_nothing(tmp_path):
    rec = ChunkRecorder()
    app = make(tmp_path, rec)
    app.on_action("toggle")
    rec.add(1.0)
    app.on_action("cancel")
    app.on_action("toggle")
    rec.add(0.05)
    app.on_action("toggle")
    time.sleep(0.2)
    assert list((tmp_path / "spool").glob("*")) == []


def test_crash_leftover_goes_to_history_as_recovered(tmp_path):
    sp = tmp_path / "spool"
    sp.mkdir()
    (sp / "rec-1.f32").write_bytes(np.full(2 * SR, 0.2, np.float32).tobytes())
    (sp / "rec-2.f32").write_bytes(np.full(SR // 10, 0.2, np.float32).tobytes())  # 0.1 s: not worth it
    app = make(tmp_path, ChunkRecorder())
    assert app.recover() == 1
    [row] = [json.loads(l) for l in (tmp_path / "h.jsonl").read_text(encoding="utf-8").splitlines()]
    assert row["recovered"] is True and row["pasted"] is False and row["text"]
    assert list(sp.glob("*")) == []
    assert ("flash", "Recovered what you were saying: it's in History", 6.0) in app.ui.events


def test_half_written_file_still_reads():
    import tempfile
    from pathlib import Path
    p = Path(tempfile.mkdtemp()) / "rec-9.f32"
    p.write_bytes(np.ones(10, np.float32).tobytes() + b"\x00\x01")  # a crash mid-write
    assert len(Spool.read(p)) == 10


class DeadEngine:
    """Raises, or hears nothing, until it is told it works again."""

    def __init__(self, text=None):
        self.text, self.works = text, False

    def transcribe(self, audio, **kw):
        if self.works:
            return Result(text="now it works ", lang="en", speech_s=1.0, ms=5)
        if self.text is None:
            raise RuntimeError("engine worker failed twice")
        return Result(text=self.text, lang="en", speech_s=0.0, ms=5)


def dictate(app, rec, seconds):
    app.on_action("toggle")
    rec.add(seconds)
    app.on_action("toggle")
    assert wait(lambda: app._pending == 0)


def rows(tmp_path):
    h = tmp_path / "h.jsonl"
    return [json.loads(l) for l in h.read_text(encoding="utf-8").splitlines()] if h.exists() else []


def test_a_failed_dictation_keeps_its_recording_and_retry_brings_the_text(tmp_path, monkeypatch):
    """dictado-las5: the engine failed, and the recording was deleted with it."""
    copied = []
    monkeypatch.setattr(app_mod, "set_clipboard_text", lambda s, **kw: copied.append(s))
    rec, eng = ChunkRecorder(), DeadEngine()
    app = make(tmp_path, rec, eng)
    dictate(app, rec, 2.0)
    [row] = rows(tmp_path)
    assert row["failed"] is True and row["text"] == "" and row["pasted"] is False and row["audio_s"] == 2.0
    with wave.open(str(tmp_path / "recent" / f"{row['id']}.wav"), "rb") as w:
        assert w.getnframes() == 2 * SR and any(w.readframes(100))  # all of it, and not silence
    assert list((tmp_path / "spool").glob("*")) == []  # one copy, not two
    with pytest.raises(RuntimeError):  # still broken (the window shows the error): nothing is lost by trying
        app.retry(row["id"])
    assert rows(tmp_path) == [row] and (tmp_path / "recent" / f"{row['id']}.wav").exists()
    eng.works = True
    assert app.retry(row["id"]) == {"ok": True, "text": "now it works ", "lang": "en"}
    [row] = rows(tmp_path)
    assert row["text"] == "now it works " and row["retried"] is True and "failed" not in row
    assert copied == ["now it works "]


def test_a_failed_dictation_that_history_cant_take_stays_in_the_spool(tmp_path, monkeypatch):
    rec, eng = ChunkRecorder(), DeadEngine()
    app = make(tmp_path, rec, eng)
    monkeypatch.setattr(app, "_keep_audio", lambda rid, audio: False)  # the disk is full
    dictate(app, rec, 2.0)
    [left] = (tmp_path / "spool").glob("rec-*.f32")
    assert len(Spool.read(left)) == 2 * SR and rows(tmp_path) == []
    monkeypatch.undo()
    eng.works = True
    assert app.recover() == 1  # the next start
    assert rows(tmp_path)[0]["text"] == "now it works " and not left.exists()


def test_a_crash_leftover_survives_an_engine_that_fails_on_it(tmp_path):
    sp = tmp_path / "spool"
    sp.mkdir()
    (sp / "rec-1.f32").write_bytes(np.full(2 * SR, 0.2, np.float32).tobytes())
    app = make(tmp_path, ChunkRecorder(), DeadEngine())
    assert app.recover() == 0
    [row] = rows(tmp_path)
    assert row["failed"] is True and row["recovered"] is True
    assert (tmp_path / "recent" / f"{row['id']}.wav").stat().st_size > 2 * SR * 2
    assert list(sp.glob("*")) == []
    assert not [e for e in app.ui.events if "Recovered" in str(e)]  # it isn't text yet


@pytest.mark.parametrize("seconds, kept", [(4.0, 0), (12.0, 1)])
def test_a_long_dictation_with_no_words_in_it_is_kept_too(tmp_path, seconds, kept):
    rec = ChunkRecorder()
    app = make(tmp_path, rec, DeadEngine(text=""))
    dictate(app, rec, seconds)
    assert [r["failed"] for r in rows(tmp_path)] == [True] * kept
    assert len(list(tmp_path.glob("recent/*.wav"))) == kept
    assert list((tmp_path / "spool").glob("*")) == []


def test_the_recording_goes_only_after_the_text_is_in_history(tmp_path, monkeypatch):
    rec = ChunkRecorder()
    app = make(tmp_path, rec)
    seen, real = [], app._history
    monkeypatch.setattr(app, "_history", lambda *a, **kw: seen.append(
        len(list((tmp_path / "spool").glob("rec-*.f32")))) or real(*a, **kw))
    dictate(app, rec, 1.0)
    assert wait(lambda: rows(tmp_path)) and seen == [1]
    assert wait(lambda: not list((tmp_path / "spool").glob("*")))


def test_text_that_history_cant_take_leaves_the_recording_for_the_next_start(tmp_path):
    rec = ChunkRecorder()
    app = make(tmp_path, rec)
    app.history_path.mkdir()  # a line can't be written there
    dictate(app, rec, 1.0)
    time.sleep(0.2)
    [left] = (tmp_path / "spool").glob("rec-*.f32")
    assert app.recover() == 0 and left.exists()
    app.history_path.rmdir()
    assert app.recover() == 1 and not left.exists()
