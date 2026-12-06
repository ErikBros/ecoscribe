"""The processor-only timing bench (tools/cpu_bench.py, dictado-4w7f.5): the 5 s estimate, the 4 cores, the
Swedish rule and the guide line. Every text here is invented; real results stay on the PC (never in git)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("cpu_bench", REPO / "tools" / "cpu_bench.py")
cb = importlib.util.module_from_spec(spec)
sys.modules["cpu_bench"] = cb
spec.loader.exec_module(cb)


def rec(model, lang, wer, at5=2.0, words=1000):
    # clip times on a straight line through (5 s, at5) with 0.2 s more per second of audio
    times = [[a, round(at5 + 0.2 * (a - 5), 3)] for a in (4.0, 8.0, 12.0)]
    return {"model": model, "lang": lang, "clips": 3, "ref_words": words, "errors": round(wer * words),
            "audio_s": 24.0, "proc_s": sum(t for _, t in times), "times": times, "threads": 4, "cores": [0, 2, 4, 6]}


def store(*recs):
    return {(r["model"], r["lang"]): r for r in recs}


def test_five_second_estimate_is_the_fitted_line_at_five():
    assert cb.seconds_at([[4.0, 1.8], [8.0, 2.6], [12.0, 3.4]]) == pytest.approx(2.0)
    assert cb.seconds_at([[10.0, 3.0]]) == pytest.approx(1.5)  # one length only: the same rate per second
    assert cb.seconds_at([[6.0, 0.1], [7.0, 0.05], [30.0, 9.0]]) > 0  # never a negative time


def test_four_cores_are_one_thread_each_of_four_real_cores():
    assert cb.pick_cores(logical=16, physical=10) == [0, 2, 4, 6]  # two threads per core: every other one
    assert cb.pick_cores(logical=8, physical=8) == [0, 1, 2, 3]
    assert cb.pick_cores(logical=2, physical=2) == [0, 1]


def test_measure_keeps_numbers_only(tmp_path):
    clips = [{"path": "a.wav", "ref": "the cat sat on the mat", "audio_s": 5.0},
             {"path": "b.wav", "ref": "a dog ran home", "audio_s": 7.0}]
    said = {"a.wav": "the cat sat on a mat", "b.wav": "a dog ran home"}
    r = cb.measure("small", "en", clips, lambda path, lang: said[path], tmp_path / "cpu-results.jsonl", cores=[0, 2])
    assert (r["errors"], r["ref_words"], r["clips"]) == (1, 10, 2)
    assert [a for a, _ in r["times"]] == [5.0, 7.0] and r["threads"] == 4 and r["cores"] == [0, 2]
    saved = (tmp_path / "cpu-results.jsonl").read_text(encoding="utf-8")
    assert "cat" not in saved and "dog" not in saved  # never what was said
    assert cb.load_results(tmp_path / "cpu-results.jsonl")[("small", "en")]["errors"] == 1


def test_last_record_wins_and_torn_lines_are_skipped(tmp_path):
    p = tmp_path / "r.jsonl"
    p.write_text(json.dumps(rec("small", "sv", 0.3)) + "\n" + json.dumps(rec("small", "sv", 0.2)) + "\n{torn",
                 encoding="utf-8")
    assert cb.load_results(p)[("small", "sv")]["errors"] == 200


def test_swedish_is_poor_above_15_or_half_again_kb():
    assert cb.swedish_poor(store(rec("small", "sv", 0.16), rec("kb-small", "sv", 0.15)))  # above 15 per 100 words
    assert cb.swedish_poor(store(rec("small", "sv", 0.12), rec("kb-small", "sv", 0.07)))  # 1.7x KB small
    assert not cb.swedish_poor(store(rec("small", "sv", 0.12), rec("kb-small", "sv", 0.10)))
    assert cb.swedish_poor(store(rec("small", "sv", 0.12))) is False  # no KB small yet: only the 15 rule
    assert cb.swedish_poor({}) is None


def test_guide_line_names_the_time_and_errors_per_language():
    res = store(rec("small", "en", 0.081, at5=1.8), rec("small", "sv", 0.204, at5=2.2), rec("small", "el", 0.3, at5=2.6))
    line = cb.guide_line(res)
    assert line.startswith("Laptop without a graphics card: about 2.2 s for a 5 s sentence")
    assert "English 8.1, Swedish 20.4, Greek 30.0 errors per 100 words" in line
    assert cb.guide_line(store(rec("small", "en", 0.1))) is None  # not every language measured yet


def test_run_waits_for_an_idle_pc_before_loading(monkeypatch):
    calls = []
    monkeypatch.setattr(cb, "heavy_run_gate", lambda what, **k: calls.append(what) or sys.exit(3))
    monkeypatch.setattr(cb, "load_transcriber", lambda *a, **k: pytest.fail("loaded a model on a busy PC"))
    with pytest.raises(SystemExit):
        cb.main(["run", "--model", "small", "--lang", "en", "--clips", "2"])
    assert calls == ["cpu_bench"]


def test_install_guide_says_how_long_dictation_takes_without_a_graphics_card():
    """The numbers come from `cpu_bench.py report` on public FLEURS clips (never anyone's own voice)."""
    import re
    guide = " ".join((REPO / "docs" / "windows.md").read_text(encoding="utf-8").split())  # lines wrap
    m = re.search(r"Laptop without a graphics card: about (\d+(?:\.\d)?) s for a 5 s sentence\*?\*? \(([^)]*)\)", guide)
    assert m, "docs/windows.md has no 'Laptop without a graphics card: about N s for a 5 s sentence' line"
    assert 0 < float(m.group(1)) < 30
    for lang in ("English", "Swedish", "Greek"):
        assert re.search(lang + r" \d+(\.\d)?", m.group(2)), f"no errors per 100 words for {lang}"
    assert "errors per 100 words" in m.group(2)
