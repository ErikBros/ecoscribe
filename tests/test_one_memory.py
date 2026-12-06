"""One memory (dictado-xpku, dictado-xpku.1): facts go in the harness memory (MEMORY.md and its files), how we
work in CLAUDE.md, work in tickets. bd remember is off: the rule files only mention it to say so, and no tool
writes or reads a bd memory (shared state such as the installed versions is a plain `bd kv` key)."""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RULE_FILES = [REPO / "CLAUDE.md", REPO / "AGENTS.md", REPO / ".beads" / "PRIME.md"]


def _files():
    yield from RULE_FILES
    for folder in (REPO / ".claude" / "skills", REPO / "tools"):
        yield from (p for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix in (".md", ".py", ".sh"))


def test_bd_remember_is_only_mentioned_as_off():
    wrong = []
    for path in _files():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "bd remember" in line and not re.search(r"\boff\b", line):
                wrong.append(f"{path.relative_to(REPO).as_posix()}:{n}: {line.strip()}")
    assert wrong == [], "bd remember is off (dictado-xpku); say so or route to the harness memory:\n" + "\n".join(wrong)


def test_no_tool_calls_bd_remember_or_bd_memories():
    calls = re.compile(r"""["'](remember|memories|forget)["']""")
    wrong = [f"{p.relative_to(REPO).as_posix()}:{n}" for p in sorted((REPO / "tools").rglob("*.py"))
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if calls.search(line)]
    assert wrong == [], "tools keep shared state in plain bd kv keys, never bd memories: " + ", ".join(wrong)
