"""One word per idea (dictado-4w7f.2): text shown on screen never uses a word docs/GLOSSARY.md says to avoid.

docs/GLOSSARY.md lists each idea the app is about, the one word the screen uses for it and its `_Avoid_:` words
(format borrowed from mattpocock/skills GLOSSARY-FORMAT.md). An entry with a `_Pending_:` line is a choice still
open: its Avoid words are not enforced until the pick is made and the line goes. An avoided word is fine inside any
entry's own word (plural too: "commands" in "Voice commands", "Command mode") and inside the entry's `_Allow_:`
phrases, where it means something else ("Right Command", the Mac key).

"Shown on screen" means the strings a user reads: the window (ecoscribe/web: HTML text and visible attributes, JS
string literals), the pill, tray, prompt box, pop-ups and What's new (string constants in ecoscribe/**/*.py, less
the developer-only files in NOT_ON_SCREEN) and the installer (packaging/windows/*.iss). Comments, docstrings and
log calls are not. In code (JS, Python, .iss) a string with no space and no capital is a key, id or CSS class, not
text; in HTML every text node outside script and style counts, a lone word in <b> too. Matching is whole word and case-insensitive. A real exception carries
`glossary: ok` in a comment on the same line, with the reason.

    python3 tools/glossary_check.py               the whole tree (tests/test_glossary_check.py runs it in CI)
    python3 tools/glossary_check.py pre-commit    the staged versions of staged screen files (.beads/hooks/pre-commit);
                                                  every screen file when docs/GLOSSARY.md itself is staged
Exit 1 lists each hit.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GLOSSARY = "docs/GLOSSARY.md"
ESCAPE = "glossary: ok"
VISIBLE_ATTRS = {"title", "aria-label", "placeholder", "alt", "data-label"}
LOG_NAMES = {"log", "logger", "logging", "_log", "LOG"}
LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical"}


@dataclass
class Entry:
    word: str
    definition: str = ""
    avoid: list[str] = field(default_factory=list)
    allow: list[str] = field(default_factory=list)
    pending: str = ""


@dataclass
class Hit:
    path: str
    line: int
    word: str
    entry: str


# --- the glossary -------------------------------------------------------------------------------------------

def parse(text: str) -> list[Entry]:
    """`**Word**:` starts an entry; plain lines after it are its definition; `_Avoid_:`, `_Allow_:`, `_Pending_:`."""
    entries: list[Entry] = []
    for line in text.splitlines():
        s = line.strip()
        m = re.fullmatch(r"\*\*(.+?)\*\*:", s)
        if m:
            entries.append(Entry(m.group(1).strip()))
        elif not entries or not s or s.startswith("#"):
            continue
        elif s.startswith("_Avoid_:"):
            entries[-1].avoid = [w.strip() for w in s[len("_Avoid_:"):].split(",") if w.strip()]
        elif s.startswith("_Allow_:"):
            entries[-1].allow = [w.strip() for w in s[len("_Allow_:"):].split(",") if w.strip()]
        elif s.startswith("_Pending_:"):
            entries[-1].pending = s[len("_Pending_:"):].strip() or "yes"
        elif not entries[-1].avoid and not entries[-1].pending:
            entries[-1].definition = f"{entries[-1].definition} {s}".strip()
    return entries


def enforced(entries: list[Entry]) -> dict[str, str]:
    """{avoided word (lowercase): the entry's word}, settled entries only."""
    return {w.lower(): e.word for e in entries if not e.pending for w in e.avoid}


def allowed(entries: list[Entry]) -> list[str]:
    """Phrases an avoided word may sit inside: every entry's own word and every `_Allow_:` phrase."""
    return [e.word for e in entries] + [w for e in entries for w in e.allow]


# --- what each kind of file shows on screen -----------------------------------------------------------------

Piece = tuple[int, int, str]  # first line, last line, text


def _prose(s: str) -> bool:
    s = s.strip()
    return bool(re.search(r"[A-Za-z]", s)) and (" " in s or s[:1].isupper())


def _markup_text(s: str) -> str:
    """A string that may hold HTML: tags out, their visible attributes kept."""
    def tag(m: re.Match) -> str:
        vals = [v for k, v in re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', m.group(0)) if k.lower() in VISIBLE_ATTRS]
        return " " + " ".join(vals) + " "
    return re.sub(r"<[^<>]*>", tag, s) if "<" in s else s


class _Html(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pieces: list[Piece] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        line = self.getpos()[0]
        for k, v in attrs:
            if k in VISIBLE_ATTRS and v:
                self.pieces.append((line, line, v))

    def handle_startendtag(self, tag, attrs):
        line = self.getpos()[0]
        self.pieces.extend((line, line, v) for k, v in attrs if k in VISIBLE_ATTRS and v)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            line = self.getpos()[0]
            self.pieces.append((line, line + data.count("\n"), data))


def html_pieces(src: str) -> list[Piece]:
    p = _Html()
    p.feed(src)
    p.close()
    return p.pieces


_REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_WORDS = {"return", "typeof", "case", "in", "of", "void", "delete", "throw", "else", "yield", "await"}


def js_pieces(src: str) -> list[Piece]:
    """String and template literals of a JS file, comments and regex literals skipped (`${...}` left out)."""
    out: list[Piece] = []
    i, n, line = 0, len(src), 1
    last = ""  # the last significant code character (or word) before this point

    def read_string(i: int, q: str) -> tuple[int, str, int]:
        """From just after quote q: (index after the closing quote, text, newlines passed)."""
        buf, nl = [], 0
        while i < n:
            c = src[i]
            if c == "\\" and i + 1 < n:
                if src[i + 1] == "\n":
                    nl += 1
                buf.append(src[i + 1] if src[i + 1] in "'\"`\\" else " ")
                i += 2
                continue
            if c == q:
                return i + 1, "".join(buf), nl
            if q == "`" and src.startswith("${", i):
                i, inner_nl = skip_expr(i + 2)
                buf.append(" " + "\n" * inner_nl)
                nl += inner_nl
                continue
            if c == "\n":
                if q != "`":
                    return i, "".join(buf), nl  # unterminated: stop at the line end
                nl += 1
            buf.append(c)
            i += 1
        return i, "".join(buf), nl

    def skip_expr(i: int) -> tuple[int, int]:
        depth, nl = 1, 0
        while i < n and depth:
            c = src[i]
            if c in "'\"`":
                i, text, k = read_string(i + 1, c)
                nl += k
                if _prose(text):
                    out.append((line + nl - k, line + nl, text))
                continue
            depth += c == "{"
            depth -= c == "}"
            nl += c == "\n"
            i += 1
        return i, nl

    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
        elif c.isspace():
            i += 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            line += src.count("\n", i, j)
            i = j
        elif c in "'\"`":
            start = line
            i, text, nl = read_string(i + 1, c)
            line += nl
            out.append((start, line, text))
            last = "a"
        elif c == "/" and (last == "" or last in _REGEX_BEFORE or last in _REGEX_WORDS):
            i += 1
            in_class = False
            while i < n and src[i] != "\n":
                if src[i] == "\\":
                    i += 2
                    continue
                if src[i] == "[":
                    in_class = True
                elif src[i] == "]":
                    in_class = False
                elif src[i] == "/" and not in_class:
                    break
                i += 1
            i += 1
            while i < n and src[i].isalpha():
                i += 1
            last = "a"
        elif c.isalnum() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            last = src[i:j] if src[i:j] in _REGEX_WORDS else "a"
            i = j
        else:
            last = c
            i += 1
    return [(a, b, _markup_text(t)) for a, b, t in out]


def py_pieces(src: str) -> list[Piece]:
    """String constants of a Python file, docstrings, bare string statements and log calls left out."""
    tree = ast.parse(src)
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, (ast.Constant, ast.JoinedStr)):
            skip.update(id(x) for x in ast.walk(node))  # docstrings and other bare strings
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            name = owner.id if isinstance(owner, ast.Name) else owner.attr if isinstance(owner, ast.Attribute) else ""
            if name in LOG_NAMES and node.func.attr in LOG_METHODS:
                skip.update(id(x) for x in ast.walk(node))
    out: list[Piece] = []
    for node in ast.walk(tree):
        if id(node) in skip or not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        end = getattr(node, "end_lineno", None) or node.lineno
        out.append((node.lineno, end, _markup_text(node.value)))
    return out


def iss_pieces(src: str) -> list[Piece]:
    out: list[Piece] = []
    for k, raw in enumerate(src.splitlines(), 1):
        s = raw.strip()
        if s.startswith((";", "//")):
            continue
        for m in re.finditer(r'"((?:[^"]|"")*)"|\'((?:[^\']|\'\')*)\'', raw):
            out.append((k, k, (m.group(1) if m.group(1) is not None else m.group(2)).replace('""', '"').replace("''", "'")))
    return out


NOT_ON_SCREEN = {
    "ecoscribe/platform/base.py",  # the platform contract: feature names for FEATURES.md, read by developers
    "ecoscribe/mcp_server.py",  # tool descriptions the Claude app reads, never shown in Ecoscribe
}


def on_screen(path: str) -> bool:
    p = path.replace("\\", "/")
    if p in NOT_ON_SCREEN:
        return False
    if p.startswith("ecoscribe/") and p.endswith((".py", ".js", ".html")):
        return True
    return p.startswith("packaging/windows/") and p.endswith(".iss")


def pieces(path: str, src: str) -> list[Piece]:
    if path.endswith(".html"):
        return html_pieces(src)  # outside script and style every text node is on screen: no prose filter
    if path.endswith(".js"):
        found = js_pieces(src)
    elif path.endswith(".py"):
        found = py_pieces(src)
    elif path.endswith(".iss"):
        found = iss_pieces(src)
    else:
        return []
    return [p for p in found if _prose(p[2])]  # code strings: identifiers, keys and classes are not text


def find_hits(files: dict[str, str], avoid: dict[str, str], allow: list[str] = ()) -> list[Hit]:
    """Every avoided word in the on-screen text of {path: source}, less those inside an allowed phrase."""
    if not avoid:
        return []
    pat = re.compile(r"(?<![\w-])(" + "|".join(re.escape(w) for w in sorted(avoid, key=len, reverse=True))
                     + r")(?![\w-])", re.IGNORECASE)
    ok = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(w) for w in sorted(allow, key=len, reverse=True))
                    + r")(?:e?s)?(?![\w-])", re.IGNORECASE) if allow else None
    hits: list[Hit] = []
    for path, src in files.items():
        lines = src.splitlines()
        for first, last, text in pieces(path, src):
            if any(ESCAPE in lines[k - 1] for k in range(first, min(last, len(lines)) + 1) if 0 < k <= len(lines)):
                continue
            spans = [o.span() for o in ok.finditer(text)] if ok else []
            for m in pat.finditer(text):
                if any(a <= m.start() and m.end() <= b for a, b in spans):
                    continue
                line = min(first + text.count("\n", 0, m.start()), last)
                hits.append(Hit(path, line, m.group(1).lower(), avoid[m.group(1).lower()]))
    return sorted(hits, key=lambda h: (h.path, h.line, h.word))


# --- the tree or the staged changes ---------------------------------------------------------------------------

def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True, check=True).stdout


def _staged_blobs(root: Path, paths: list[str]) -> dict[str, str]:
    if not paths:
        return {}
    data = _git(root, "cat-file", "--batch", stdin="".join(f":{p}\n" for p in paths).encode())
    out, i = {}, 0
    for p in paths:
        nl = data.index(b"\n", i)
        head = data[i:nl].split()
        i = nl + 1
        if len(head) < 3 or head[-1] == b"missing":
            continue
        size = int(head[2])
        out[p] = data[i:i + size].decode("utf-8", errors="replace")
        i += size + 1
    return out


def _tree_files(root: Path) -> dict[str, str]:
    out = {}
    for base in ("ecoscribe", "packaging/windows"):
        for f in sorted((root / base).rglob("*")):
            rel = f.relative_to(root).as_posix()
            if f.is_file() and on_screen(rel):
                out[rel] = f.read_text(encoding="utf-8", errors="replace")
    return out


def main(argv: list[str], root: Path | None = None) -> int:
    root = root or ROOT
    if argv[:1] == ["pre-commit"]:
        staged = _git(root, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode().split("\0")
        staged = [p for p in staged if p]
        if GLOSSARY in staged:
            paths = [p for p in _git(root, "ls-files", "-z").decode().split("\0") if p and on_screen(p)]
        else:
            paths = [p for p in staged if on_screen(p)]
        if not paths:
            return 0
        glossary = _staged_blobs(root, [GLOSSARY]).get(GLOSSARY, "")
        files = _staged_blobs(root, paths)
    else:
        g = root / GLOSSARY
        glossary = g.read_text(encoding="utf-8") if g.exists() else ""
        files = _tree_files(root)
    entries = parse(glossary)
    hits = find_hits(files, enforced(entries), allowed(entries))
    for h in hits:
        print(f"{h.path}:{h.line}: \"{h.word}\" is an Avoid word in {GLOSSARY}: the screen says \"{h.entry}\" "
              f"(a real exception: `{ESCAPE}, <why>` in a comment on that line)", file=sys.stderr)
    if hits:
        print(f"glossary_check: {len(hits)} on-screen word(s) the glossary avoids.", file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
