"""The speech model check (tools/model_check_bench.py, dictado-vxs4): scoring, resume and the recommendation.

Every text here is invented; real clips and results stay on the PC (never in git)."""
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("model_check_bench", REPO / "tools" / "model_check_bench.py")
mcb = importlib.util.module_from_spec(spec)
sys.modules["model_check_bench"] = mcb  # dataclasses look their module up
spec.loader.exec_module(mcb)


def rec(model, set_id, wer, rtf=0.1, words=1000, vram=3000, **kw):
    return {"model": model, "set": set_id, "clips": 50, "ref_words": words, "errors": round(wer * words),
            "audio_s": 500.0, "proc_s": 500.0 * rtf, "vram_mb": vram, **kw}


def store(*recs):
    return {(r["model"], r["set"]): r for r in recs}


# ---------------- the candidates and the test sets ----------------

def test_candidates_cover_their_languages_only():
    by = {c.key: c for c in mcb.CANDIDATES}
    assert mcb.BASELINE == "large-v3" and "turbo" in by
    assert by["kb-whisper-large"].covers("sv") and not by["kb-whisper-large"].covers("el")
    assert not by["cohere-transcribe"].covers("sv") and by["cohere-transcribe"].covers("el")
    assert all(by[k].covers(lang) for k in ("large-v3", "qwen3-asr-1.7b", "canary-1b-v2") for lang in "sv el en es".split())


def test_set_language():
    assert mcb.lang_of("fleurs-sv") == "sv" and mcb.lang_of("voice-el") == "el"


# ---------------- the results store ----------------

def test_store_keeps_the_last_line_per_model_and_set(tmp_path):
    path = tmp_path / "results.jsonl"
    mcb.save_result(path, rec("large-v3", "fleurs-sv", 0.10))
    mcb.save_result(path, rec("turbo", "fleurs-sv", 0.12))
    mcb.save_result(path, rec("large-v3", "fleurs-sv", 0.08))
    got = mcb.load_results(path)
    assert set(got) == {("large-v3", "fleurs-sv"), ("turbo", "fleurs-sv")}
    assert got[("large-v3", "fleurs-sv")]["errors"] == 80


def test_store_skips_a_torn_line(tmp_path):
    path = tmp_path / "results.jsonl"
    path.write_text(json.dumps(rec("turbo", "fleurs-en", 0.1)) + "\n{\"model\": \"tur", encoding="utf-8")
    assert list(mcb.load_results(path)) == [("turbo", "fleurs-en")]
    assert mcb.load_results(tmp_path / "missing.jsonl") == {}


def test_score_is_corpus_wer_and_real_time_factor():
    s = mcb.score(rec("turbo", "fleurs-sv", 0.125, rtf=0.05))
    assert s["wer"] == 0.125 and s["rtf"] == 0.05 and s["vram_mb"] == 3000
    assert mcb.score({"model": "x", "set": "fleurs-sv", "error": "boom"}) == {"error": "boom"}


def test_pending_resumes_after_the_finished_sets():
    sets = ["fleurs-sv", "fleurs-el"]
    done = store(rec("large-v3", "fleurs-sv", 0.1), {"model": "cohere-transcribe", "set": "fleurs-el", "error": "gated"})
    todo = mcb.pending(done, sets)
    assert ("large-v3", "fleurs-sv") not in todo and ("large-v3", "fleurs-el") in todo
    assert ("cohere-transcribe", "fleurs-el") not in todo  # could not run: not retried every round
    assert ("cohere-transcribe", "fleurs-sv") not in todo  # Cohere has no Swedish
    assert ("kb-whisper-large", "fleurs-sv") in todo and ("kb-whisper-large", "fleurs-el") not in todo
    assert todo[0][0] == "large-v3"  # the baseline first: nothing can be recommended without it


# ---------------- the recommendation: accuracy first ----------------

def test_waiting_until_large_v3_is_measured():
    r = mcb.recommend(store(rec("turbo", "fleurs-sv", 0.05)), "fleurs-sv")
    assert r["verdict"] == "waiting" and "waiting for an idle PC" in r["text"]


def test_keep_large_v3_when_nothing_beats_it_clearly():
    r = mcb.recommend(store(rec("large-v3", "fleurs-el", 0.100), rec("qwen3-asr-1.7b", "fleurs-el", 0.095, rtf=0.01)),
                      "fleurs-el")
    assert r["verdict"] == "keep" and r["model"] == "large-v3"  # 0.5 points better is not clear, faster or not


def test_a_clear_wer_gain_wins():
    r = mcb.recommend(store(rec("large-v3", "fleurs-sv", 0.080), rec("kb-whisper-large", "fleurs-sv", 0.054),
                            rec("turbo", "fleurs-sv", 0.090, rtf=0.01)), "fleurs-sv")
    assert r["verdict"] == "switch" and r["model"] == "kb-whisper-large"
    assert "5.4 %" in r["text"] and "8.0 %" in r["text"] and "yes" in r["text"]


def test_faster_model_never_wins_on_speed_alone():
    r = mcb.recommend(store(rec("large-v3", "fleurs-en", 0.050, rtf=0.20), rec("turbo", "fleurs-en", 0.052, rtf=0.02)),
                      "fleurs-en")
    assert r["verdict"] == "keep"


def test_speed_breaks_a_tie_between_clear_winners():
    r = mcb.recommend(store(rec("large-v3", "fleurs-es", 0.100), rec("qwen3-asr-1.7b", "fleurs-es", 0.060, rtf=0.30),
                            rec("canary-1b-v2", "fleurs-es", 0.063, rtf=0.05)), "fleurs-es")
    assert r["model"] == "canary-1b-v2"  # within half a point of the best: the faster one
    r = mcb.recommend(store(rec("large-v3", "fleurs-es", 0.100), rec("qwen3-asr-1.7b", "fleurs-es", 0.050, rtf=0.30),
                            rec("canary-1b-v2", "fleurs-es", 0.063, rtf=0.05)), "fleurs-es")
    assert r["model"] == "qwen3-asr-1.7b"  # clearly more accurate: speed does not matter


def test_recommendation_says_when_it_is_provisional():
    r = mcb.recommend(store(rec("large-v3", "fleurs-sv", 0.08)), "fleurs-sv")
    assert r["verdict"] == "keep" and r["provisional"] and "so far" in r["text"]
    full = store(*(rec(c.key, "fleurs-el", 0.1) if c.key != "cohere-transcribe" else
                   {"model": c.key, "set": "fleurs-el", "error": "gated"} for c in mcb.CANDIDATES if c.covers("el")))
    assert not mcb.recommend(full, "fleurs-el")["provisional"]


def test_summary_rows_per_set():
    res = store(rec("large-v3", "fleurs-sv", 0.08), {"model": "canary-1b-v2", "set": "fleurs-sv", "error": "no NeMo"})
    s = mcb.summary(res, ["fleurs-sv"])
    rows = {r["key"]: r for r in s["sets"][0]["rows"]}
    assert s["sets"][0]["lang"] == "sv" and rows["large-v3"]["wer"] == 0.08 and rows["large-v3"]["baseline"]
    assert rows["canary-1b-v2"]["status"] == "could not run: no NeMo"
    assert rows["turbo"]["status"] == "waiting for an idle PC"
    assert "cohere-transcribe" not in rows
    assert s["sets"][0]["recommendation"]["verdict"] == "keep"


# ---------------- the results page (tools/model_check_page.py) ----------------

pspec = importlib.util.spec_from_file_location("model_check_page", REPO / "tools" / "model_check_page.py")
page = importlib.util.module_from_spec(pspec)
pspec.loader.exec_module(page)


def _page(results, sets=("fleurs-sv", "fleurs-el", "fleurs-en", "fleurs-es")):
    return page.build(mcb.summary(results, list(sets)), updated="3 Dec 14:05", done=3, total=21)


def test_page_has_a_section_and_every_candidate_per_language():
    html = _page(store(rec("large-v3", "fleurs-sv", 0.08)))
    for name in ("Swedish", "Greek", "English", "Spanish"):
        assert f">{name}<" in html
    assert html.count("KB-Whisper large") == 1  # Swedish only
    assert html.count("Cohere Transcribe") == 3  # Greek, English, Spanish
    assert html.count("Whisper large-v3 turbo") == 4


def test_page_shows_numbers_waiting_and_could_not_run():
    html = _page(store(rec("large-v3", "fleurs-sv", 0.0812, rtf=0.05, vram=3174),
                       rec("kb-whisper-large", "fleurs-sv", 0.0541, rtf=0.06),
                       {"model": "canary-1b-v2", "set": "fleurs-sv", "error": "NeMo does not install on Windows"}))
    assert "8.1 %" in html and "5.4 %" in html and "3.1 GB" in html
    assert ">20×<" in html  # rtf 0.05: one minute of audio in three seconds
    assert "So far: a clear gain" in html  # Qwen3-ASR and turbo not measured yet
    assert "could not run: NeMo does not install on Windows" in html
    assert "waiting for an idle PC" in html
    assert "KB-Whisper large for Swedish" in html  # the computed recommendation
    assert "3 of 21" in html and "3 Dec 14:05" in html


def test_page_marks_the_voice_set_and_is_plain_text_safe():
    html = _page(store({"model": "turbo", "set": "voice-sv", "error": "<script>x</script>"}), sets=("voice-sv",))
    assert "Your own dictations" in html
    assert "<script>x</script>" not in html and "&lt;script&gt;" in html


def test_page_has_no_em_dashes():
    assert "—" not in _page({})


# ---------------- clip prep: FLEURS test split and the private voice set ----------------

def _wav(path: Path, seconds: float = 1.0) -> Path:
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"\0\0" * int(16000 * seconds))
    return path


def _fake_fleurs(tmp_path: Path, lang_cfg: str) -> dict:
    """A FLEURS-shaped test.tsv and audio/test.tar.gz: 3 sentences, the first read by 3 speakers."""
    import tarfile
    rows = [("1", "a1.wav", "Hej, och välkommen!"), ("1", "a2.wav", "Hej, och välkommen!"),
            ("1", "a3.wav", "Hej, och välkommen!"), ("2", "b1.wav", "Vi ses på torsdag."), ("3", "c1.wav", "Tre ord här.")]
    tsv = tmp_path / "test.tsv"
    tsv.write_text("".join(f"{i}\t{f}\t{t}\t{t.lower()}\tx\t16000\tMALE\n" for i, f, t in rows), encoding="utf-8")
    tgz = tmp_path / "test.tar.gz"
    with tarfile.open(tgz, "w:gz") as t:
        for _, f, _ in sorted(rows, key=lambda r: r[1]):
            t.add(_wav(tmp_path / f, 1.5), arcname=f"test/{f}")
    base = f"https://huggingface.co/datasets/google/fleurs/resolve/main/data/{lang_cfg}"
    return {f"{base}/test.tsv": tsv, f"{base}/audio/test.tar.gz": tgz}


def test_prep_fleurs_keeps_one_clip_per_sentence(tmp_path):
    files = _fake_fleurs(tmp_path, "sv_se")
    opened = []

    def opener(url):
        opened.append(url)
        return open(files[url], "rb")
    out = tmp_path / "bench"
    n = mcb.prep_fleurs("sv", out, per_lang=2, opener=opener)
    man = json.loads((out / "clips" / "fleurs-sv" / "manifest.json").read_text(encoding="utf-8"))
    assert n == 2 and len(man) == 2 and len({m["sid"] for m in man}) == 2
    assert man[0] == {"file": "a1.wav", "sid": "1", "ref": "Hej, och välkommen!", "audio_s": 1.5}
    assert (out / "clips" / "fleurs-sv" / "a1.wav").exists() and not (out / "clips" / "fleurs-sv" / "a2.wav").exists()
    opened.clear()
    assert mcb.prep_fleurs("sv", out, per_lang=2, opener=opener) == 2 and opened == []  # already there: no download
    assert mcb.available_sets(out) == ["fleurs-sv"]


def test_prep_voice_reads_the_private_set_in_place(tmp_path):
    vt = tmp_path / "voice-tests"
    vt.mkdir()
    for name, lang in (("r1", "sv"), ("r2", "el"), ("r3", None), ("r4", "sv")):
        _wav(vt / f"{name}.wav", 2.0)
        (vt / f"{name}.json").write_text(json.dumps({"text": f"invented text {name}", "heard": "x", "lang": lang}),
                                         encoding="utf-8")
    (vt / "r4.wav").unlink()  # deleted from History: its test is gone
    out = tmp_path / "bench"
    assert mcb.prep_voice(vt, out) == {"sv": 1, "el": 1}
    man = json.loads((out / "clips" / "voice-sv" / "manifest.json").read_text(encoding="utf-8"))
    assert man == [{"path": str(vt / "r1.wav"), "ref": "invented text r1", "audio_s": 2.0}]
    assert mcb.prep_voice(tmp_path / "missing", out) == {}
    assert mcb.available_sets(out) == ["voice-sv", "voice-el"]
    assert mcb.clips(out, "voice-sv")[0]["path"] == str(vt / "r1.wav")


# ---------------- the runner: one model per child, resume, stop, retry ----------------

NO_MEETING = lambda: None  # noqa: E731  (never the real meetings.json of the PC running the tests)
ALL_READY = lambda c: True  # noqa: E731  (every bench Python installed)


def _bench_with_sets(tmp_path, langs=("sv", "el")):
    bench = tmp_path / "bench"
    for lang in langs:
        mcb._write_manifest(bench / "clips" / f"fleurs-{lang}", [{"file": "a.wav", "sid": "1", "ref": "x", "audio_s": 1}])
    return bench


def test_measure_set_scores_every_clip_and_saves_the_set(tmp_path):
    heard = {"a.wav": "we meet on tuesday", "b.wav": "hello there"}
    clip_list = [{"path": str(tmp_path / "a.wav"), "ref": "We meet on Thursday.", "audio_s": 4.0},
                 {"path": str(tmp_path / "b.wav"), "ref": "Hello there!", "audio_s": 2.0}]
    store_path = tmp_path / "results.jsonl"
    mcb.measure_set("turbo", "fleurs-en", clip_list, lambda path, lang: heard[Path(path).name], store_path,
                    vram=lambda: 1234)
    r = mcb.load_results(store_path)[("turbo", "fleurs-en")]
    assert r["errors"] == 1 and r["ref_words"] == 6 and r["clips"] == 2 and r["audio_s"] == 6.0
    assert r["vram_mb"] == 1234 and r["proc_s"] >= 0 and "text" not in json.dumps(r)  # numbers only


def test_run_resumes_and_rebuilds_the_page_after_each_model(tmp_path):
    bench = _bench_with_sets(tmp_path)
    store_path = bench / "results.jsonl"
    for s in ("fleurs-sv", "fleurs-el"):
        mcb.save_result(store_path, rec("large-v3", s, 0.1))
    calls, pages = [], []

    def spawn(key, sets, bench_dir):
        calls.append((key, sets))
        for s in sets:
            mcb.save_result(store_path, rec(key, s, 0.09))
        return 0, ""
    rc = mcb.run_all(bench, tmp_path / "page.html", spawn=spawn, on_page=lambda: pages.append(1), meeting=NO_MEETING, ready=ALL_READY)
    assert rc == 0
    assert [k for k, _ in calls] == ["turbo", "kb-whisper-large", "qwen3-asr-1.7b", "cohere-transcribe", "canary-1b-v2"]
    assert dict(calls)["kb-whisper-large"] == ["fleurs-sv"] and dict(calls)["cohere-transcribe"] == ["fleurs-el"]
    assert len(pages) == len(calls)
    assert mcb.pending(mcb.load_results(store_path), ["fleurs-sv", "fleurs-el"]) == []


def test_a_model_that_cannot_run_gets_its_reason(tmp_path):
    bench = _bench_with_sets(tmp_path, ("el",))

    def spawn(key, sets, bench_dir):
        if key == "cohere-transcribe":
            return 1, f"loading...\nERROR {mcb.GATED}\n"
        for s in sets:
            mcb.save_result(bench / "results.jsonl", rec(key, s, 0.1))
        return 0, ""
    assert mcb.run_all(bench, tmp_path / "page.html", spawn=spawn, meeting=NO_MEETING, ready=ALL_READY) == 0
    r = mcb.load_results(bench / "results.jsonl")[("cohere-transcribe", "fleurs-el")]
    assert r["error"] == mcb.GATED
    assert "could not run: its makers ask for a sign-in" in (tmp_path / "page.html").read_text(encoding="utf-8")


def test_someone_back_stops_the_run_without_marking_anything(tmp_path):
    bench = _bench_with_sets(tmp_path, ("sv",))
    calls = []

    def spawn(key, sets, bench_dir):
        calls.append(key)
        return 4, "someone is using the PC again, stopping"
    assert mcb.run_all(bench, tmp_path / "page.html", spawn=spawn, meeting=NO_MEETING, ready=ALL_READY) == 4
    assert calls == ["large-v3"] and mcb.load_results(bench / "results.jsonl") == {}


def test_reasons_are_plain():
    assert mcb.reason(OSError("401 Client Error ... gated repo")) == mcb.GATED
    assert mcb.reason(RuntimeError("Access to model x/y is restricted. You must have access to it and be authenticated "
                                   "to access it. Please log in.")) == mcb.GATED  # the real Hugging Face wording
    assert "graphics memory" in mcb.reason(RuntimeError("CUDA out of memory. Tried to allocate"))
    assert mcb.reason(ModuleNotFoundError("No module named 'nemo'", name="nemo")) == "nemo is not installed"


def test_child_python_per_backend(tmp_path):
    assert mcb.python_for(mcb.BY_KEY["large-v3"], tmp_path) == mcb.sys.executable  # the app's own path
    assert mcb.python_for(mcb.BY_KEY["qwen3-asr-1.7b"], tmp_path) == str(tmp_path / "venv" / "Scripts" / "python.exe")
    assert mcb.python_for(mcb.BY_KEY["canary-1b-v2"], tmp_path) == str(tmp_path / "venv-nemo" / "Scripts" / "python.exe")


def test_loop_retries_until_everything_is_measured(tmp_path):
    bench = _bench_with_sets(tmp_path, ("sv",))
    rounds, slept = [], []

    def run_once():
        rounds.append(1)
        if len(rounds) == 3:  # the third idle window finishes the work
            for c in mcb.CANDIDATES:
                if c.covers("sv"):
                    mcb.save_result(bench / "results.jsonl", rec(c.key, "fleurs-sv", 0.1))
            return 0
        return 4
    assert mcb.loop(bench, tmp_path / "page.html", run_once=run_once, sleep=slept.append, retry_s=60,
                    ready=ALL_READY, voice_src=tmp_path / "no-voice-tests") == 0
    assert len(rounds) == 3 and slept == [60, 60]
    assert "3 of 3" not in (tmp_path / "page.html").read_text(encoding="utf-8")  # 5 Swedish candidates
    assert "5 of 5" in (tmp_path / "page.html").read_text(encoding="utf-8")


# ---------------- fetch: models downloaded ahead of the idle window (no GPU) ----------------

def test_fetch_marks_a_model_it_cannot_download(tmp_path):
    bench = _bench_with_sets(tmp_path, ("sv", "el"))

    def download(c, bench_dir):
        if c.key == "cohere-transcribe":
            raise OSError("401 Client Error: Access to model is restricted, gated repo")
        return "ok"
    got = mcb.fetch_all(bench, download=download)
    assert got["cohere-transcribe"] == mcb.GATED and got["large-v3"] == "ok"
    res = mcb.load_results(bench / "results.jsonl")
    assert res[("cohere-transcribe", "fleurs-el")]["error"] == mcb.GATED
    assert list(res) == [("cohere-transcribe", "fleurs-el")]  # the rest stays waiting for the GPU run


def test_whisper_models_use_the_app_copy_or_the_bench_folder(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(mcb, "_models", lambda: type("M", (), {
        "is_local": staticmethod(lambda name: name == "large-v3-turbo"),
        "ensure_local": staticmethod(lambda name, root=None, cache_dir=None: seen.update(name=name, root=root,
                                                                                    cache=cache_dir) or root / name),
    }))
    assert mcb.whisper_dir(mcb.BY_KEY["turbo"], tmp_path) == "large-v3-turbo"  # the app's own copy
    mcb.whisper_dir(mcb.BY_KEY["kb-whisper-large"], tmp_path)
    assert seen == {"name": "KBLab/kb-whisper-large", "root": tmp_path / "models", "cache": tmp_path / "hf"}


# ---------------- an unattended run over days: meetings first, a page that never stops it ----------------

def test_a_live_meeting_pauses_the_run(tmp_path):
    bench = _bench_with_sets(tmp_path, ("sv",))
    calls = []
    rc = mcb.run_all(bench, tmp_path / "page.html", spawn=lambda *a: calls.append(a) or (0, ""),
                     meeting=lambda: "a call is being recorded")
    assert rc == 4 and calls == []  # the meeting's own transcription keeps the GPU


def test_page_write_failure_does_not_stop_the_run(tmp_path, monkeypatch):
    bench = _bench_with_sets(tmp_path, ("sv",))
    bad = tmp_path / "no-such-share" / "page.html"
    real_replace = mcb.os.replace

    def replace(src, dst):
        if Path(dst) == bad:
            raise OSError("the network path was not found")
        return real_replace(src, dst)
    monkeypatch.setattr(mcb.os, "replace", replace)
    mcb.write_page(bench, bad)  # no exception
    assert (bench / "model-check.html").exists()  # the bench folder always has a copy


def test_a_model_whose_python_is_still_installing_waits_unmarked(tmp_path):
    bench = _bench_with_sets(tmp_path, ("sv",))
    calls = []

    def spawn(key, sets, bench_dir):
        calls.append(key)
        for s in sets:
            mcb.save_result(bench / "results.jsonl", rec(key, s, 0.1))
        return 0, ""
    ready = lambda c: c.backend != "nemo"  # noqa: E731
    assert mcb.run_all(bench, tmp_path / "page.html", spawn=spawn, meeting=NO_MEETING, ready=ready) == 0
    assert "canary-1b-v2" not in calls and ("canary-1b-v2", "fleurs-sv") not in mcb.load_results(bench / "results.jsonl")
    rounds = []
    assert mcb.loop(bench, tmp_path / "page.html", run_once=lambda: rounds.append(1) or 0, sleep=lambda s: None,
                    ready=ready, voice_src=tmp_path / "no-voice-tests") == 0
    assert rounds == []  # nothing else to measure: the loop ends, Canary stays waiting for its install
    rows = {r["key"]: r for r in mcb.summary(mcb.load_results(bench / "results.jsonl"), ["fleurs-sv"],
                                             not_ready={"canary-1b-v2"})["sets"][0]["rows"]}
    assert rows["canary-1b-v2"]["status"] == mcb.NOT_READY


def test_ready_means_the_package_is_installed_not_just_the_python(tmp_path):
    canary = mcb.BY_KEY["canary-1b-v2"]
    py = Path(mcb.python_for(canary, tmp_path))
    py.parent.mkdir(parents=True)
    py.write_bytes(b"")
    assert not mcb.is_ready(canary, tmp_path)  # pip is still installing NeMo
    (tmp_path / "venv-nemo" / "Lib" / "site-packages" / "nemo").mkdir(parents=True)
    assert mcb.is_ready(canary, tmp_path)
    assert mcb.is_ready(mcb.BY_KEY["large-v3"], tmp_path)  # the app's own Python


def test_voice_set_joins_once_it_is_big_enough_then_stays_fixed(tmp_path):
    vt, out = tmp_path / "voice-tests", tmp_path / "bench"
    vt.mkdir()

    def add(name, lang):
        _wav(vt / f"{name}.wav", 1.0)
        (vt / f"{name}.json").write_text(json.dumps({"text": "invented words", "lang": lang}), encoding="utf-8")
    for i in range(3):
        add(f"s{i}", "sv")
    assert mcb.prep_voice(vt, out, min_clips=4, keep_existing=True) == {}  # too few to say anything yet
    add("s3", "sv")
    assert mcb.prep_voice(vt, out, min_clips=4, keep_existing=True) == {"sv": 4}
    add("s4", "sv")
    assert mcb.prep_voice(vt, out, min_clips=4, keep_existing=True) == {}  # fixed: every model gets the same clips
    assert len(mcb.clips(out, "voice-sv")) == 4


# ---------------- round 2: VRAM is the model's own share, not the whole card ----------------

def test_vram_is_what_the_model_added_not_the_whole_card(tmp_path, monkeypatch):
    bench = tmp_path / "bench"
    _wav(tmp_path / "a.wav", 2.0)
    mcb._write_manifest(bench / "clips" / "fleurs-en", [{"path": str(tmp_path / "a.wav"), "ref": "hello there",
                                                         "audio_s": 2.0}])
    card = {"mb": 3000}  # the running app and the desktop already hold 3 GB

    def load(c, bench_dir):
        card["mb"] = 6000  # the model loads: the card now holds 6 GB
        return lambda path, lang: "hello there"
    monkeypatch.setattr(mcb, "vram_mb", lambda: card["mb"])
    monkeypatch.setattr(mcb, "load_transcriber", load)
    assert mcb.one("turbo", ["fleurs-en"], bench) == 0
    r = mcb.load_results(bench / "results.jsonl")[("turbo", "fleurs-en")]
    assert r["vram_mb"] == 3000 and r["vram_card_mb"] == 6000


def test_page_says_how_vram_is_measured():
    assert "minus what the app and the desktop held before it loaded" in _page({})


def test_header_counts_could_not_run_apart_from_measured():
    sys.path.insert(0, str(REPO / "tools"))
    import model_check_page as mcp
    html = mcp.build({"sets": []}, updated="now", done=0, total=17, failed=3)
    assert "0 of 17" in html and "3 could not run" in html


def test_seconds_reads_float_wav(tmp_path):
    import struct
    sr, n = 16000, 8000  # half a second of 32-bit float mono, as FLEURS ships it
    data = b"\0" * (n * 4)
    fmt = struct.pack("<HHIIHH", 3, 1, sr, sr * 4, 4, 32) + b"\0\0"
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"fact" + struct.pack("<I", 4) + struct.pack("<I", n) \
        + b"data" + struct.pack("<I", len(data)) + data
    p = tmp_path / "f.wav"
    p.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    assert mcb._seconds(p) == 0.5


def test_a_print_failure_after_saving_keeps_the_result(tmp_path, monkeypatch, capsys):
    bench = _bench_with_sets(tmp_path, ("sv",))
    (bench / "clips" / "fleurs-sv" / "a.wav").write_bytes(b"x")
    monkeypatch.setattr(mcb, "vram_mb", lambda: 0)
    monkeypatch.setattr(mcb, "load_transcriber", lambda c, b: (lambda path, lang: "text"))
    import builtins
    real = builtins.print

    def broken(*a, **k):
        if a and "WER" in str(a[0]):
            raise OSError(22, "Invalid argument")
        return real(*a, **k)
    monkeypatch.setattr(builtins, "print", broken)
    assert mcb.one("large-v3", ["fleurs-sv"], bench) == 0
    r = mcb.load_results(bench / "results.jsonl")[("large-v3", "fleurs-sv")]
    assert "error" not in r and r["clips"] >= 1
