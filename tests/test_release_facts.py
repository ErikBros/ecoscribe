"""The guides against the real downloads (tools/release_facts.py, dictado-4w7f.7): every download README.md and docs/
promise is in the latest GitHub release, and every size they state is the real file's. The parsing runs on invented
text and fake releases; one live test reads the real latest release, skipped in CI and offline so a PR never fails
on the network. The release gate runs the unit suite, this live test included, so a mismatch stops a release."""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_facts", REPO / "tools" / "release_facts.py")
facts = importlib.util.module_from_spec(spec)
sys.modules["release_facts"] = facts  # its dataclass looks itself up there
spec.loader.exec_module(facts)

# v1.31.0 as GitHub listed it
ASSETS = {"Ecoscribe-Setup-1.31.0.exe": 78_059_261, "Ecoscribe-1.31.0.dmg": 214_972_333}


def _docs(tmp_path, text, name="docs/windows.md"):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return facts.promises(tmp_path)


def test_a_stated_size_is_read_with_its_file(tmp_path):
    found = _docs(tmp_path, "| `Ecoscribe-Setup-<version>.exe` | The app (about 75 MB download) | Yes |\n")
    assert [(p.platform, p.sizes, p.where) for p in found] == [("windows", [75_000_000], "docs/windows.md:1")]


def test_the_old_half_gigabyte_line_fails(tmp_path):
    found = _docs(tmp_path, "| `Ecoscribe-Setup-<version>.exe` | The app (about 0.5 GB) | Yes |\n")
    bad = facts.problems(found, ASSETS)
    assert len(bad) == 1 and "docs/windows.md:1" in bad[0] and "0.5 GB" in bad[0] and "74 MB" in bad[0]


def test_a_size_within_ten_percent_passes_in_either_unit(tmp_path):
    # GitHub shows MiB (74.4 for 78,059,261 bytes); 78 MB is the same file in decimal units
    for stated in ("74 MB", "75 MB", "78 MB"):
        assert not facts.problems(_docs(tmp_path, f"`Ecoscribe-Setup-<version>.exe` ({stated})\n"), ASSETS), stated
    assert not facts.problems(_docs(tmp_path, "`Ecoscribe-<version>.dmg` (about 210 MB)\n", "docs/mac.md"), ASSETS)
    assert facts.problems(_docs(tmp_path, "`Ecoscribe-Setup-<version>.exe` (90 MB)\n"), ASSETS)


def test_a_promised_download_the_release_lacks_fails(tmp_path):
    found = _docs(tmp_path, "Download **`Ecoscribe-<version>.dmg`** from Releases\n", "README.md")
    assert not facts.problems(found, ASSETS)
    bad = facts.problems(found, {"Ecoscribe-Setup-1.25.2.exe": 77_982_408})
    assert len(bad) == 1 and "README.md:1" in bad[0] and ".dmg" in bad[0]


def test_the_speaker_add_on_and_other_sizes_are_not_read(tmp_path):
    text = ("| `Ecoscribe-Speakers-Setup-<version>.exe` | Speaker add-on (2.1 GB download) | Optional |\n"
            "processor with a smaller model (about 0.5 GB): setup downloads it\n")
    assert _docs(tmp_path, text) == []


def test_offline_means_no_release(monkeypatch):
    def boom(*a, **k):
        raise OSError("offline")
    assert facts.latest_assets(opener=boom) is None


def test_todays_guides_match_v1_31_0():
    """Since decision 0009 the Windows guide names the frozen 1.32.0 installer, not the latest release's."""
    found = facts.promises(REPO)
    assert {p.platform for p in found} == {"mac"}
    assert any(p.sizes for p in found if p.platform == "mac")
    assert facts.problems(found, ASSETS) == []


def test_a_dmg_still_building_on_a_new_release_is_not_a_problem(tmp_path):
    from datetime import datetime, timedelta, timezone
    found = _docs(tmp_path, "Download **`Ecoscribe-<version>.dmg`** from Releases\n", "README.md")
    windows_only = {"Ecoscribe-Setup-1.32.0.exe": 78_000_000}
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    fresh = {"published_at": (now - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    old = {"published_at": (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    assert facts.mac_building(fresh, now) and not facts.mac_building(old, now) and not facts.mac_building({}, now)
    assert facts.problems(found, windows_only, mac_building=True) == []
    assert facts.problems(found, windows_only, mac_building=False)


@pytest.mark.skipif(bool(os.environ.get("CI")), reason="CI unit runs stay off the network")
def test_guides_match_the_latest_release():
    release = facts.latest_release()
    if release is None:
        pytest.skip("GitHub not reachable")
    assert facts.problems(facts.promises(REPO), facts.assets_of(release), facts.mac_building(release)) == []


def test_the_front_page_sends_you_to_the_guides_of_your_version():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    para = next(p for p in text.split("\n\n") if "(docs/README.md)" in p and "guides" in p.lower())
    assert "Help" in para and "release notes" in para and "Guides for this version" in para
    index = (REPO / "docs" / "README.md").read_text(encoding="utf-8").split("\n\n")
    assert any("Help" in p and "release notes" in p for p in index[:3])
