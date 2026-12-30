"""A meeting that records without your mic says so on the pill, until the mic is back (dictado-swgc)."""
import json
import time
from datetime import datetime

import numpy as np
import pytest

from ecoscribe import meetui, pillart as art
from ecoscribe import palette as P
from ecoscribe.meet_sources import Sources, mic_off
from ecoscribe.session_rec import SessionRecorder

T0 = datetime(2026, 12, 18, 14, 0, 0)
STATE = {"meeting": {"dir": "D", "app": "signal", "lang": "sv", "started": T0.isoformat(), "status": "recording"},
         "job": None, "queue": []}


class Source:
    device_name = "Desk Mic"

    def __init__(self, works=True):
        self.works = works

    def start(self):
        if not self.works:
            raise OSError("Invalid sample rate")

    def stop(self): pass
    def read(self): return np.full(1600, 0.1, np.float32)
    def level(self): return 0.1


def view(off, line="and then we ship it on Monday", status="recording"):
    st = {**STATE, "meeting": {**STATE["meeting"], "status": status}}
    return meetui.meeting_view(st, now=T0.timestamp() + 134, line=line, mic_off=off)


def test_the_pill_warns_from_the_first_second_and_stops_when_the_mic_is_back(tmp_path):
    (tmp_path / "audio").mkdir()
    rec = SessionRecorder(tmp_path, mic_factory=lambda: Source(works=False), loop_factory=Source, threaded=False)
    rec.start()
    src = Sources(tmp_path, rec)
    src.tick()
    assert mic_off(tmp_path) is True
    assert "No mic" in view(mic_off(tmp_path))["label"]
    rec.mic = Source()  # the recorder's retry, or the page's button
    src.tick()
    assert mic_off(tmp_path) is False
    assert view(mic_off(tmp_path)) == view(False)
    rec.stop()


def test_nothing_known_is_no_warning(tmp_path):
    assert mic_off(tmp_path) is False  # no levels yet
    (tmp_path / "levels.json").write_text(json.dumps({"mic": 0, "system": 0, "t": time.time()}), encoding="utf-8")
    assert mic_off(tmp_path) is False  # a worker from before this version
    (tmp_path / "levels.json").write_text(json.dumps({"mic_off": True, "t": time.time() - 60}), encoding="utf-8")
    assert mic_off(tmp_path) is False  # a stuck worker


def test_the_view_says_it_in_words_and_keeps_the_timer():
    v = view(True)
    assert v["label"] == "No mic · 2:14" and v["short"] == "2:14" and v["nomic"] == "No mic"
    assert v["line"] == "Only the others are recorded. Trying your mic again."
    assert "nomic" not in view(False) and view(False)["label"] == "Taking notes 2:14"
    assert view(True, status="finalizing") == view(False, status="finalizing")  # Saving…


@pytest.fixture(params=[1, 1.25, 2])
def scale(request):
    art.set_scale(request.param)
    yield art.SCALE
    art.set_scale(1)


def _has(im, hex_color):
    want = P.rgb(hex_color)
    px = np.asarray(im.convert("RGB")).reshape(-1, 3).astype(int)
    return bool((np.abs(px - want).sum(axis=1) < 24).any())


def test_the_chip_grows_for_the_words_with_a_struck_mic_instead_of_the_dot(scale):
    ok, off = art.meeting_chip(view(False)), art.meeting_chip(view(True))
    assert off.height == ok.height and off.width > ok.width
    assert _has(off, P.CLAY_BRIGHT) and not _has(ok, P.CLAY_BRIGHT)


def test_the_open_pill_fits_its_warning_whole(scale):
    v = view(True)
    x0 = art.never_box(v)[0]
    assert 42 + art.measure(v["line"], 13) <= x0 - art.LINE_GAP  # nothing cut
    assert _has(art.meeting_open(v), P.CLAY_BRIGHT)
    assert art.meeting_open(v).size == art.meeting_open(view(False)).size
