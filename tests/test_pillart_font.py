"""The pill is drawn in the app's own font (dictado-totu): pillart falls back to a system font without a word when
Pillow can't read the woff2, so a Pillow upgrade that drops it must fail here (this file runs on every OS)."""
import pytest

from ecoscribe import pillart as art


@pytest.mark.parametrize("weight", [400, 700])
def test_the_pill_uses_the_apps_own_font(weight):
    f = art.font(13.5, weight)
    assert f.getname()[0] == "Hanken Grotesk"
    assert f.path == str(art.FONT)


def test_bold_is_drawn_bolder_than_regular():
    ink = {w: sum(art.font(13.5, w).getmask("Recording")) for w in (400, 700)}
    assert ink[700] > ink[400] * 1.1, ink
