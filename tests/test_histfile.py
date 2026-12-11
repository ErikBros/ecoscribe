"""History > Delete (dictado-vfo): the line and its kept audio go; nothing else changes."""
import json

from ecoscribe import commands, histfile


def _hist(tmp_path, rows):
    p = tmp_path / "history.jsonl"
    p.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n", encoding="utf-8")
    (tmp_path / "recent").mkdir()
    return p


def test_delete_by_id_drops_the_line_and_its_audio(tmp_path):
    p = _hist(tmp_path, [{"id": "a", "ts": "2026-01-01T10:00:00", "text": "first"},
                         {"id": "b", "ts": "2026-01-01T10:01:00", "text": "second"}])
    (tmp_path / "recent" / "a.wav").write_bytes(b"x")
    (tmp_path / "recent" / "b.wav").write_bytes(b"x")
    assert histfile.delete(p, "a") is True
    lines = p.read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["id"] for x in lines[:-1]] == ["b"] and lines[-1] == "not json"
    assert not (tmp_path / "recent" / "a.wav").exists() and (tmp_path / "recent" / "b.wav").exists()
    assert histfile.delete(p, "a") is False  # already gone


def test_an_old_line_without_an_id_deletes_by_its_time(tmp_path):
    p = _hist(tmp_path, [{"ts": "2026-01-01T10:00:00", "text": "old"}, {"id": "c", "ts": "2026-01-01T10:00:00", "text": "new"}])
    assert histfile.delete(p, None, "2026-01-01T10:00:00") is True
    assert [json.loads(x).get("id") for x in p.read_text(encoding="utf-8").splitlines()[:-1]] == ["c"]
    assert histfile.delete(p) is False and histfile.delete(tmp_path / "missing.jsonl", "a") is False


def test_the_command_reaches_the_dictation_app():
    calls = []

    class App:
        def delete_dictation(self, rid, ts=None):
            calls.append((rid, ts))
            return {"ok": True, "gone": True}
    h = commands.handler_for(object(), None, app=App())
    assert h("delete_dictation", {"id": "a"}) == {"ok": True, "gone": True} and calls == [("a", None)]
    h("delete_dictation", {"ts": "2026-01-01T10:00:00"})
    assert calls[-1] == ("", "2026-01-01T10:00:00")
    assert commands.handler_for(object(), None)("delete_dictation", {"id": "a"})["ok"] is False


def test_a_corrected_dictation_is_kept_as_a_voice_test(tmp_path):
    """dictado-2zln: History > Edit keeps the audio and both texts, on this computer, for speech model checks."""
    p = _hist(tmp_path, [{"id": "a", "ts": "2026-01-01T10:00:00", "text": "the purple walrus", "lang": "sv"}])
    (tmp_path / "recent" / "a.wav").write_bytes(b"RIFF")
    assert histfile.edit(p, "a", None, "the purple walrus ordered") is True
    vt = tmp_path / histfile.VOICE_TESTS
    assert (vt / "a.wav").read_bytes() == b"RIFF"
    assert json.loads((vt / "a.json").read_text(encoding="utf-8")) == {
        "text": "the purple walrus ordered", "heard": "the purple walrus", "lang": "sv", "ts": "2026-01-01T10:00:00"}
    histfile.edit(p, "a", None, "the purple walrus ordered cakes")  # a second edit: the right text moves, what was heard stays
    got = json.loads((vt / "a.json").read_text(encoding="utf-8"))
    assert got["text"] == "the purple walrus ordered cakes" and got["heard"] == "the purple walrus"


def test_no_voice_test_without_audio_or_without_a_change(tmp_path):
    p = _hist(tmp_path, [{"id": "a", "ts": "t1", "text": "same"}, {"id": "b", "ts": "t2", "text": "old"}])
    (tmp_path / "recent" / "a.wav").write_bytes(b"x")
    histfile.edit(p, "a", None, "same")  # saved unchanged
    histfile.edit(p, "b", None, "new")  # its audio is gone already
    assert not (tmp_path / histfile.VOICE_TESTS).exists() or not any((tmp_path / histfile.VOICE_TESTS).iterdir())


def test_deleting_the_dictation_deletes_its_voice_test(tmp_path):
    p = _hist(tmp_path, [{"id": "a", "ts": "t1", "text": "one"}])
    (tmp_path / "recent" / "a.wav").write_bytes(b"x")
    histfile.edit(p, "a", None, "two")
    histfile.delete(p, "a")
    assert not any((tmp_path / histfile.VOICE_TESTS).iterdir())


def test_voice_tests_keep_the_newest_only(tmp_path, monkeypatch):
    monkeypatch.setattr(histfile, "VOICE_TESTS_MAX", 2)
    p = _hist(tmp_path, [{"id": f"r{i}", "ts": f"t{i}", "text": "x"} for i in range(3)])
    for i in range(3):
        (tmp_path / "recent" / f"r{i}.wav").write_bytes(b"x")
        histfile.edit(p, f"r{i}", None, f"y{i}")
    assert sorted(f.name for f in (tmp_path / histfile.VOICE_TESTS).glob("*.wav")) == ["r1.wav", "r2.wav"]


def test_voice_tests_keep_the_newest_when_clips_share_a_file_time(tmp_path, monkeypatch):
    """dictado-hx6s: Linux file times move in steps of a few ms, so clips copied in one step have the same time.
    The record's own time decides then; the oldest clip goes, whatever its name."""
    import os
    import shutil
    monkeypatch.setattr(histfile, "VOICE_TESTS_MAX", 2)
    real_copy = shutil.copyfile

    def copy_same_time(src, dst):
        real_copy(src, dst)
        os.utime(dst, ns=(1_700_000_000_000_000_000,) * 2)
    monkeypatch.setattr(histfile.shutil, "copyfile", copy_same_time)
    ids = ["z0", "m1", "a2"]  # oldest to newest; the newest sorts first by name
    p = _hist(tmp_path, [{"id": n, "ts": f"2026-01-01T10:00:0{i}", "text": "x"} for i, n in enumerate(ids)])
    for i, n in enumerate(ids):
        (tmp_path / "recent" / f"{n}.wav").write_bytes(b"x")
        histfile.edit(p, n, None, f"y{i}")
    assert sorted(f.name for f in (tmp_path / histfile.VOICE_TESTS).glob("*.wav")) == ["a2.wav", "m1.wav"]
    assert sorted(f.name for f in (tmp_path / histfile.VOICE_TESTS).glob("*.json")) == ["a2.json", "m1.json"]


def test_a_rewrite_waits_out_a_reader_that_holds_the_file(tmp_path, monkeypatch):
    """dictado-vsxt: on Windows, os.replace fails with PermissionError while History reads the file;
    the rewrite tries again and still lands instead of losing the change."""
    p = _hist(tmp_path, [{"id": "a", "ts": "2026-01-01T10:00:00", "text": "first"}])
    import os
    from ecoscribe import sessions
    real, tries = os.replace, []

    def busy_then_free(src, dst):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(5, "Access is denied")
        real(src, dst)
    monkeypatch.setattr(os, "replace", busy_then_free)
    monkeypatch.setattr(sessions.time, "sleep", lambda s: None)
    assert histfile.merge(p, "a", {"clarity": 0.9}) is True
    assert len(tries) == 3 and json.loads(p.read_text(encoding="utf-8").splitlines()[0])["clarity"] == 0.9


def test_a_rewrite_lands_while_a_reader_holds_the_file_open(tmp_path):
    """The real race: the file is open for reading while the rewrite starts; the reader lets go soon after."""
    import threading
    p = _hist(tmp_path, [{"id": "a", "ts": "2026-01-01T10:00:00", "text": "first"}])
    reader = open(p, encoding="utf-8")
    threading.Timer(0.05, reader.close).start()
    try:
        assert histfile.merge(p, "a", {"clarity": 0.9}) is True
    finally:
        reader.close()
    assert json.loads(p.read_text(encoding="utf-8").splitlines()[0])["clarity"] == 0.9
