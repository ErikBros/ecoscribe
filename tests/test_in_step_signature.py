"""dictado-9zeo.5: the start check says when a recent Linux release waits for its signature file."""
import pytest

from tests.test_in_step import in_step


def rel(version, *more, linux=True, **kw):
    tar = f"Ecoscribe-{version}-linux-x86_64.tar.gz"
    names = {"tar": tar, "sig": tar + ".sig"}
    return {"tag": f"v{version}", "draft": False, "prerelease": False,
            "assets": [f"Ecoscribe-{version}.dmg", *([tar] if linux else []), *(names[m] for m in more)], **kw}


@pytest.mark.parametrize("releases,tags", [
    ([rel("1.35.0")], ["v1.35.0"]),
    ([rel("1.35.0", "sig")], []),
    ([rel("1.35.0", linux=False)], []),                              # still building: the downloads line says so
    ([rel("1.34.5"), rel("1.34.4")], []),                            # from before the first signed release
    ([rel("1.35.1"), rel("1.35.0"), rel("1.34.5")], ["v1.35.0", "v1.35.1"]),
    ([rel("1.35.1", "sig"), rel("1.35.0")], []),                     # a newer one is signed: the gap doesn't matter
    ([rel("1.36.0"), rel("1.35.0", "sig")], ["v1.36.0"]),
    ([rel("1.35.0", draft=True)], []),
    ([rel("2.0.0")], ["v2.0.0"]),
])
def test_unsigned_releases(releases, tags):
    assert in_step.unsigned(releases) == tags


def test_the_line_names_the_command():
    f = in_step.Facts(releases=[rel("1.35.0")], installed={"installed-linux": "1.35.0 x", "installed-mac": "1.35.0 x"},
                      prs=[], tickets=[], merged=[])
    [line] = in_step.lines(f)
    assert "v1.35.0" in line and "python3 tools/release.py 1.35.0 --sign" in line and "\u2014" not in line
    f.releases = [rel("1.35.0", "sig")]
    assert in_step.lines(f) == ["Linux and Mac in step: 1.35.0 on both, tickets synced, nothing waiting."]
