"""Decision notes stay well formed (dictado-4w7f.1): docs/decisions/NNNN-*.md, their index, and ARCHITECTURE.md.

A note is one short file per real decision (shared decision-log skill, MADR minimal). Its front matter is read by
the decision gate (.claude/hooks/decision_gate.py), so a typo there would switch the gate off without a word.
"""
import fnmatch
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
DEC = REPO / "docs" / "decisions"
NOTE = re.compile(r"^(\d{4})-[a-z0-9-]+\.md$")
KEYS = ("status", "date", "door", "decided-by", "governs")


def header(text):
    """The --- ... --- block at the top, as the gate reads it: str values, governs as a list."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    fields = {}
    for line in (m.group(1).splitlines() if m else []):
        line = line.split("#", 1)[0].rstrip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        if k == "governs":
            v = [x.strip().strip("'\"") for x in v.strip("[]").split(",") if x.strip()]
        fields[k] = v
    return fields


def notes():
    return sorted(p for p in DEC.glob("*.md") if NOTE.match(p.name))


def tracked():
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True).stdout.split()
    return out or [p.relative_to(REPO).as_posix() for p in REPO.rglob("*") if p.is_file()]


def test_there_are_three_to_twelve_live_notes():
    """The index loads in every session, so it stays short: superseded notes don't count."""
    live = [p for p in notes() if "status: superseded" not in p.read_text(encoding="utf-8")]
    assert 3 <= len(live) <= 12, [p.name for p in live]


@pytest.mark.parametrize("path", notes(), ids=lambda p: p.name)
def test_note_front_matter(path):
    text = path.read_text(encoding="utf-8")
    h = header(text)
    for k in KEYS:
        assert k in h, f"{path.name}: no '{k}:' in the front matter"
    assert h["status"] in ("proposed", "accepted") or h["status"].startswith("superseded by "), h["status"]
    assert h["door"] in ("one-way", "two-way"), h["door"]
    assert h["decided-by"] in ("Erik", "Claude"), h["decided-by"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", h["date"]), h["date"]
    number = NOTE.match(path.name).group(1)
    assert re.search(rf"^# {number} \S", text, re.M), f"{path.name}: the title must start with '# {number} '"
    for section in ("## Context", "## Options looked at", "## Decision", "## Cost and undo", "## Confirmation"):
        assert section in text, f"{path.name}: no '{section}'"


@pytest.mark.parametrize("path", notes(), ids=lambda p: p.name)
def test_governs_patterns_match_real_files(path):
    files = tracked()
    for pattern in header(path.read_text(encoding="utf-8"))["governs"]:
        hits = [f for f in files if fnmatch.fnmatchcase(f, pattern) or (pattern.endswith("/") and f.startswith(pattern))]
        assert hits, f"{path.name}: governs '{pattern}' matches no file in the repo"


def test_index_lists_every_note_with_its_status_and_door():
    index = (DEC / "README.md").read_text(encoding="utf-8")
    for path in notes():
        h = header(path.read_text(encoding="utf-8"))
        number = path.name[:4]
        line = re.search(rf"^- \[?{number} .*$", index, re.M)
        assert line, f"docs/decisions/README.md has no line for {number}"
        assert f"({h['status']}, {h['door']})" in line.group(0), (line.group(0), h["status"], h["door"])
        assert path.name in line.group(0), f"the index line for {number} should link {path.name}"


def test_claude_md_imports_the_index():
    assert re.search(r"^@docs/decisions/README\.md\s*$", (REPO / "CLAUDE.md").read_text(encoding="utf-8"), re.M)


def test_architecture_md_is_one_page_and_its_paths_exist():
    """ARCHITECTURE.md (matklad's format): a codemap and invariants, short enough to read whole. Every repo path it
    names in backticks exists, so a rename can't leave the map pointing at nothing."""
    text = (REPO / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 120, "ARCHITECTURE.md should stay one page"
    for section in ("## Codemap", "## Invariants"):
        assert section in text
    names = re.findall(r"`([\w./-]+)`", text)
    paths = [n for n in names if "/" in n or re.search(r"\.(py|md|js|css|html|json|sh|iss|spec|toml)$", n)]
    assert len(paths) >= 20, paths
    missing = []
    for n in paths:
        if (REPO / n).exists() or (REPO / "ecoscribe" / n).exists():
            continue
        missing.append(n)
    assert not missing, f"ARCHITECTURE.md names paths that don't exist: {missing}"
