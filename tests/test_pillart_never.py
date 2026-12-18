"""dictado-p49p.5: the open meeting chip's "Never for <App>" button (pillart is shared code; this file runs on every OS,
unlike tests/test_pillart.py)."""
from datetime import datetime

import pytest

from ecoscribe import meetui, pillart as art
from ecoscribe import palette as P

T0 = datetime(2026, 12, 18, 14, 0, 0)
LINE = "…so the release can wait until Monday"


def _state(app, status="recording"):
    return {"meeting": {"dir": "D", "app": app, "lang": "sv", "started": T0.isoformat(), "status": status},
            "job": None, "queue": []}


def _view(app="signal", status="recording", line=LINE):
    return meetui.meeting_view(_state(app, status), now=T0.timestamp() + 134, line=line)


@pytest.fixture(params=[1, 1.25, 2])
def scale(request):
    art.set_scale(request.param)
    yield art.SCALE
    art.set_scale(1)


def test_the_view_has_the_button_only_while_a_known_app_records():
    assert _view()["never"] == "Never for Signal" and _view()["label"] == "Taking notes 2:14"
    assert "never" not in _view(app=None)  # started by hand, no call
    assert "never" not in _view(app="chrome")  # a browser call: the Settings title words cover those
    assert "never" not in _view(status="stopping") and "never" not in _view(status="finalizing")  # Saving…


def test_the_open_chip_grows_to_hold_the_button_inside_it(scale):
    with_btn = art.meeting_open(_view())
    plain = dict(_view())
    plain.pop("never")
    without = art.meeting_open(plain)
    assert with_btn.width > without.width and with_btn.height == without.height
    x0, y0, x1, y1 = art.never_box(_view())
    pill_w = with_btn.width / scale - 2 * art.M
    assert 42 < x0 < x1 < pill_w and 0 < y0 < y1 < art.MH
    assert art.never_box(plain) is None and art.never_box(_view(app=None)) is None


def _near(a, b, tol=4):
    """The body lets a hint of the shadow under it through: a pixel or two of alpha differs."""
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def _px(img, x, y, scale):
    return img.getpixel((round((art.M + x) * scale), round((art.M + y) * scale)))


def test_the_button_is_the_quiet_grey_and_the_line_never_runs_under_it(scale):
    long_line = "W" * 44  # the widest letters, as long as the chip's line gets (meeting_view's width)
    view = _view(line=long_line)
    img = art.meeting_open(view)
    x0, y0, x1, y1 = art.never_box(view)
    grey = P.rgb(P.PILL_OFF) + (255,)
    assert _px(img, (x0 + x1) / 2, (y0 + y1) / 2 - 9, scale) == grey  # above the label's letters
    body = _px(img, 30, 50, scale)  # the pill's body, under the dot
    assert _near(_px(img, x0 - 3, (y0 + y1) / 2, scale), body)
    for x in range(int((x0 - art.LINE_GAP) * scale), int(x0 * scale) - 1):  # the gap before the button: no ink
        for y in range(round((art.M + 30) * scale), round((art.M + 46) * scale)):
            assert _near(img.getpixel((x + round(art.M * scale), y)), body), (x, y)
