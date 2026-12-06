#!/usr/bin/env python3
"""The guides against the real downloads (dictado-4w7f.7): every download README.md and docs/ promise is in the
latest GitHub release, and every size they state on that line is the real file's, within 10%.

    python3 tools/release_facts.py        prints each problem; exit 1 on any, 0 when all match or GitHub is unreachable

A line promises the Windows app when it names `Ecoscribe-Setup-<version>.exe` and the Mac app when it names
`Ecoscribe-<version>.dmg`; a size on that line ("about 75 MB") is that file's size. The speaker add-on has its own
release and isn't read. tests/test_release_facts.py runs the same check (skipped in CI and offline), so the release
gate's unit tests stop a release whose guides promise what isn't downloadable.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LATEST = "https://api.github.com/repos/ErikBros/ecoscribe/releases/latest"
FILES = {"windows": ("Ecoscribe-Setup-<version>.exe", re.compile(r"^Ecoscribe-Setup-\d+\.\d+\.\d+\.exe$")),
         "mac": ("Ecoscribe-<version>.dmg", re.compile(r"^Ecoscribe-\d+\.\d+\.\d+\.dmg$"))}
SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(MB|GB)\b")
UNITS = {"MB": (10**6, 2**20), "GB": (10**9, 2**30)}  # decimal or binary: GitHub's page shows MiB as "MB"
SLACK = 0.10
DMG_HOURS = 2  # mac-release attaches the .dmg about 20 minutes after the Windows release is created


@dataclass
class Promise:
    platform: str
    where: str  # "docs/windows.md:23"
    sizes: list[int] = field(default_factory=list)  # decimal bytes as written ("75 MB" -> 75_000_000)
    stated: list[str] = field(default_factory=list)  # the words, for the message


def guide_files(root: Path) -> list[Path]:
    return [p for p in [root / "README.md", *sorted((root / "docs").glob("*.md"))] if p.is_file()]


def promises(root: Path = REPO) -> list[Promise]:
    out = []
    for path in guide_files(root):
        rel = path.relative_to(root).as_posix()
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for platform, (name, _) in FILES.items():
                if name not in line:
                    continue
                found = SIZE.findall(line)
                out.append(Promise(platform, f"{rel}:{n}", [round(float(v) * UNITS[u][0]) for v, u in found],
                                   [f"{v} {u}" for v, u in found]))
    return out


def _mb(n: int) -> str:
    return f"{n / 2**20:.0f} MB"


def _close(stated: str, real: int) -> bool:
    v, u = SIZE.fullmatch(stated).groups()
    return any(abs(float(v) * unit - real) <= SLACK * real for unit in UNITS[u])


def problems(found: list[Promise], assets: dict[str, int], mac_building: bool = False) -> list[str]:
    """Each promise the release `assets` ({file name: bytes}) doesn't keep, in words. `mac_building`: the release is
    younger than DMG_HOURS, so a missing .dmg may still be on its way and isn't counted."""
    bad = []
    for p in found:
        name, pattern = FILES[p.platform]
        real = next((size for asset, size in assets.items() if pattern.match(asset)), None)
        if real is None and p.platform == "mac" and mac_building:
            continue
        if real is None:
            bad.append(f"{p.where} promises {name}, but the latest release has no such file "
                       f"(it has: {', '.join(sorted(assets)) or 'nothing'})")
            continue
        for stated in p.stated:
            if not _close(stated, real):
                bad.append(f"{p.where} says {name} is {stated}; it is {_mb(real)} on the release page "
                           f"({real:,} bytes)")
    return bad


def latest_release(opener=urllib.request.urlopen) -> dict | None:
    """The latest release as GitHub's API returns it, None when GitHub can't be read (offline, rate limit)."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Ecoscribe-release-facts"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with opener(urllib.request.Request(LATEST, headers=headers), timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def assets_of(release: dict) -> dict[str, int]:
    return {a["name"]: int(a["size"]) for a in release.get("assets", [])}


def mac_building(release: dict, now: datetime | None = None) -> bool:
    """True while the release is younger than DMG_HOURS (its .dmg may not be attached yet)."""
    try:
        made = datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, ValueError):
        return False
    return (now or datetime.now(timezone.utc)) - made < timedelta(hours=DMG_HOURS)


def latest_assets(opener=urllib.request.urlopen) -> dict[str, int] | None:
    """{file name: bytes} of the latest release, None when GitHub can't be read."""
    release = latest_release(opener)
    return None if release is None else assets_of(release)


def main() -> int:
    release = latest_release()
    if release is None:
        print("release facts: GitHub not reachable, nothing checked")
        return 0
    assets = assets_of(release)
    building = mac_building(release)
    if building:
        print(f"release facts: the latest release is under {DMG_HOURS} h old; a missing .dmg may still be building")
    bad = problems(promises(), assets, building)
    for line in bad:
        print(f"FAIL  {line}")
    if not bad:
        print(f"PASS  the guides match the latest release ({', '.join(sorted(assets))})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
