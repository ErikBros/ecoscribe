"""The decision gate (dictado-4w7f.1): a file governed by an accepted one-way decision note can't be edited until
that note was read in the same Claude session. Two-way and proposed notes never block. Runs the real hook script
on a fake repo (ECOSCRIBE_DECISIONS_ROOT) with its read marks in tmp_path (ECOSCRIBE_DECISION_GATE_MARKS)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / ".claude" / "hooks" / "decision_gate.py"


def note(status, door, governs):
    return (f"---\nstatus: {status}\ndate: 2026-12-06\ndoor: {door}\ndecided-by: Erik\n"
            f"governs: [{', '.join(governs)}]   # a comment\n---\n\n# Title\n")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    dec = root / "docs" / "decisions"
    dec.mkdir(parents=True)
    (dec / "0001-locked-store.md").write_text(note("accepted", "one-way", ["store/**", "setup.iss"]).replace(
        "# Title", "# 0001 The store format stays"), encoding="utf-8")
    (dec / "0002-two-way.md").write_text(note("accepted", "two-way", ["loose/**"]), encoding="utf-8")
    (dec / "0003-proposed.md").write_text(note("proposed", "one-way", ["draft/**"]), encoding="utf-8")
    (dec / "README.md").write_text("# index\n", encoding="utf-8")
    return root


def run(repo, tmp_path, mode, tool, tool_input, session="s1", cwd=None):
    env = dict(os.environ, ECOSCRIBE_DECISIONS_ROOT=str(repo), ECOSCRIBE_DECISION_GATE_MARKS=str(tmp_path / "marks"))
    payload = {"session_id": session, "tool_name": tool, "tool_input": tool_input, "cwd": str(cwd or repo)}
    r = subprocess.run([sys.executable, str(HOOK), "--mode", mode], input=json.dumps(payload), env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout.strip() else None


def denied(out):
    return bool(out) and out["hookSpecificOutput"].get("permissionDecision") == "deny"


def test_a_governed_file_is_blocked_until_its_note_is_read(repo, tmp_path):
    target = str(repo / "store" / "format.py")
    out = run(repo, tmp_path, "touch", "Edit", {"file_path": target, "old_string": "a", "new_string": "b"})
    assert denied(out)
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "docs/decisions/0001-locked-store.md" in reason and "store/format.py" in reason
    assert "The store format stays" in reason

    run(repo, tmp_path, "read", "Read", {"file_path": str(repo / "docs" / "decisions" / "0001-locked-store.md")})
    assert run(repo, tmp_path, "touch", "Edit", {"file_path": target}) is None


def test_reading_counts_only_in_its_own_session(repo, tmp_path):
    run(repo, tmp_path, "read", "Read", {"file_path": str(repo / "docs" / "decisions" / "0001-locked-store.md")})
    assert denied(run(repo, tmp_path, "touch", "Write", {"file_path": str(repo / "setup.iss")}, session="s2"))


def test_every_editing_tool_is_gated_and_relative_paths_resolve(repo, tmp_path):
    sub = repo / "store"
    sub.mkdir()
    assert denied(run(repo, tmp_path, "touch", "Write", {"file_path": str(repo / "setup.iss"), "content": "x"}))
    assert denied(run(repo, tmp_path, "touch", "MultiEdit", {"file_path": str(sub / "a.py"), "edits": []}))
    assert denied(run(repo, tmp_path, "touch", "NotebookEdit", {"notebook_path": str(sub / "n.ipynb")}))
    assert denied(run(repo, tmp_path, "touch", "Edit", {"file_path": "b.py"}, cwd=sub))


def test_two_way_proposed_and_ungoverned_files_pass(repo, tmp_path):
    for rel in ("loose/x.py", "draft/x.py", "other/x.py", "docs/decisions/0001-locked-store.md"):
        assert run(repo, tmp_path, "touch", "Edit", {"file_path": str(repo / rel)}) is None, rel


def test_reads_and_files_outside_the_repo_pass(repo, tmp_path):
    assert run(repo, tmp_path, "touch", "Read", {"file_path": str(repo / "store" / "a.py")}) is None
    assert run(repo, tmp_path, "touch", "Edit", {"file_path": str(tmp_path / "elsewhere" / "store" / "a.py")}) is None
    assert run(repo, tmp_path, "read", "Read", {"file_path": str(repo / "store" / "a.py")}) is None


def test_bad_input_never_blocks(repo, tmp_path):
    env = dict(os.environ, ECOSCRIBE_DECISIONS_ROOT=str(repo), ECOSCRIBE_DECISION_GATE_MARKS=str(tmp_path / "m"))
    r = subprocess.run([sys.executable, str(HOOK), "--mode", "touch"], input="not json", env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and not r.stdout.strip()


@pytest.mark.parametrize("governed, note_file", [
    (Path("ecoscribe") / "engine.py", "0002-speech-stays-on-this-computer.md"),
    (Path("tools") / "privacy_guard.py", "0005-public-code-private-data.md"),
])
def test_the_real_repo_gates_files_of_its_accepted_one_way_notes(tmp_path, governed, note_file):
    """0002 and 0005 are accepted one-way notes (Erik's Yes, dictado-4w7f.15): their files wait until the note is read."""
    env = dict(os.environ, ECOSCRIBE_DECISION_GATE_MARKS=str(tmp_path / "marks"))
    env.pop("ECOSCRIBE_DECISIONS_ROOT", None)

    def hook(mode, tool, path):
        payload = {"session_id": "s", "tool_name": tool, "tool_input": {"file_path": str(REPO / path)}, "cwd": str(REPO)}
        r = subprocess.run([sys.executable, str(HOOK), "--mode", mode], input=json.dumps(payload), env=env,
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout) if r.stdout.strip() else None

    assert denied(hook("touch", "Edit", governed))
    hook("read", "Read", Path("docs") / "decisions" / note_file)
    assert not denied(hook("touch", "Edit", governed))


def test_settings_register_both_hooks():
    s = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]
    pre = [h["command"] for e in s["PreToolUse"] if "Edit" in e["matcher"] and "Write" in e["matcher"]
           and "MultiEdit" in e["matcher"] for h in e["hooks"]]
    post = [h["command"] for e in s["PostToolUse"] if e["matcher"] == "Read" for h in e["hooks"]]
    assert any("decision_gate.py" in c and "--mode touch" in c for c in pre), pre
    assert any("decision_gate.py" in c and "--mode read" in c for c in post), post
