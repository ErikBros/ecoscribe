"""Why a Claude Code guard stays although it caught nothing for a while (dictado-4w7f.9).

.claude/check-reasons.json holds one plain-words reason per kept guard, keyed by the hook's file name. A weekly
check ledger reads it, so every key must be a hook that exists and is wired in .claude/settings.json, and the
public and decision gates must keep their reasons."""
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REASONS = REPO / ".claude" / "check-reasons.json"
SETTINGS = REPO / ".claude" / "settings.json"


def _reasons():
    data = json.loads(REASONS.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return {k: v for k, v in data.items() if not k.startswith("_")}


def _wired_commands():
    hooks = json.loads(SETTINGS.read_text(encoding="utf-8")).get("hooks", {})
    return [h.get("command", "") for groups in hooks.values() for g in groups for h in g.get("hooks", [])]


def test_public_gate_has_a_reason():
    reason = _reasons().get("public_gate.py", "")
    assert len(reason.split()) >= 15, "say in plain words why the public gate stays"


def test_decision_gate_has_a_reason():
    reason = _reasons().get("decision_gate.py", "")
    assert len(reason.split()) >= 15, "say in plain words why the decision gate stays"


def test_every_key_is_a_wired_hook():
    commands = _wired_commands()
    for name, reason in _reasons().items():
        assert (REPO / ".claude" / "hooks" / name).is_file(), f"{name} is not a hook in .claude/hooks"
        assert any(name in c for c in commands), f"{name} is not wired in .claude/settings.json"
        assert isinstance(reason, str) and reason.strip(), f"{name} needs a reason"
