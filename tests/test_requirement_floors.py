"""The pinned packages never go back below the first version without known security holes (dictado-totu)."""
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
FLOORS = {"pillow": (13, 0, 0), "filelock": (4, 3, 0), "certifi": (2026, 10, 18), "setuptools": (84, 1, 0)}
PINNED = {"requirements-linux.txt": {"pillow"}, "requirements-win.txt": {"pillow"},
          "requirements-mac.lock.txt": set(FLOORS)}


def pins(name: str) -> dict[str, tuple[int, ...]]:
    found = re.findall(r"^([A-Za-z0-9_.-]+)==([0-9.]+)", (APP / name).read_text(encoding="utf-8"), re.MULTILINE)
    return {k.lower(): tuple(int(n) for n in v.split(".")) for k, v in found if k.lower() in FLOORS}


@pytest.mark.parametrize("name", sorted(PINNED))
def test_pins_are_at_or_above_the_fixed_versions(name):
    got = pins(name)
    assert PINNED[name] <= set(got), f"{name} no longer pins {PINNED[name] - set(got)}"
    old = {k: v for k, v in got.items() if v < FLOORS[k]}
    assert not old, f"{name} pins versions with known security holes: {old}"
