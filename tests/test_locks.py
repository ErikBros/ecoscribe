"""dictado-9zeo.5: the release builds install from lock files that name every package with its version and hashes. A lock
that no longer matches the list it was made from fails here (README.md, Build from source, has the commands)."""
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
MADE_FROM = {
    "requirements-linux.lock.txt": ["requirements-linux.txt", "requirements-build.txt"],
    "requirements-mac.lock.txt": ["requirements-mac.txt", "requirements-build.txt"],
    "requirements-build-tools.lock.txt": ["requirements-build-tools.txt"],
}


def name(s: str) -> str:
    return re.sub(r"[-_.]+", "-", s).lower()


def locked(text: str) -> dict[str, tuple[str, int]]:
    """{package: (version, number of hashes)}; anything but `name==version` with hashes under it is an error."""
    out, current = {}, None
    for line in text.splitlines():
        line = line.split(" #")[0].rstrip(" \\")
        if not line.strip() or line.startswith("#"):
            continue
        if m := re.fullmatch(r"([A-Za-z0-9._-]+)==([A-Za-z0-9.+!]+)", line):
            current = name(m.group(1))
            out[current] = (m.group(2), 0)
        elif re.fullmatch(r"\s+--hash=sha256:[0-9a-f]{64}", line) and current:
            out[current] = (out[current][0], out[current][1] + 1)
        else:
            raise ValueError(f"not a locked package: {line!r}")
    return out


def asked(text: str) -> dict[str, str | None]:
    """{package: version, or None when any will do}"""
    out = {}
    for line in text.splitlines():
        m = re.match(r"([A-Za-z0-9._-]+)\s*(?:==([A-Za-z0-9.+!]+))?", line.split("#")[0].strip())
        if m:
            out[name(m.group(1))] = m.group(2)
    return out


@pytest.mark.parametrize("lock", sorted(MADE_FROM))
def test_every_locked_package_has_a_hash(lock):
    got = locked((APP / lock).read_text(encoding="utf-8"))
    assert got and not [p for p, (_, hashes) in got.items() if not hashes]


@pytest.mark.parametrize("lock", sorted(MADE_FROM))
def test_the_lock_has_what_the_lists_ask_for(lock):
    got = locked((APP / lock).read_text(encoding="utf-8"))
    for f in MADE_FROM[lock]:
        for package, version in asked((APP / f).read_text(encoding="utf-8")).items():
            assert package in got, f"{package} ({f}) is not in {lock}"
            assert version in (None, got[package][0]), f"{package}: {f} says {version}, {lock} {got[package][0]}"


def test_a_lock_with_a_loose_line_is_refused():
    h = "    --hash=sha256:" + "a" * 64
    assert locked(f"x==1 \\\n{h}\n") == {"x": ("1", 1)}
    assert locked("x==1\n")["x"][1] == 0
    for bad in ("x>=1\n", "x\n", "-r other.txt\n", "x @ https://example.org/x.whl\n", h, "--index-url https://example.org\n"):
        with pytest.raises(ValueError):
            locked(bad)
