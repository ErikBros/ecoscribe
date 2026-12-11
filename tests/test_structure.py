"""Structure test (dictado-4w7f.1): ARCHITECTURE.md's import rules, checked on every quick test run.

An AST walk of ecoscribe/ (no imports run, so it works the same on Windows, macOS and CI). It goes red when:
- a module outside ecoscribe/platform/ imports platform/windows, platform/macos or platform/linux directly and that
  import is not in KNOWN (decision note 0001: feature code goes through the dispatcher modules such as deliver.py and
  startup.py);
- an entry in KNOWN is no longer in the code (take it off the list);
- platform/windows, platform/macos and platform/linux import each other;
- a module other than window.py imports pywebview, paths.py imports the rest of the app, or text.py calls Claude.

Imports inside functions count too. A string passed to importlib is not seen: don't dodge the rule that way.
A new direct import is a design choice: add a dispatcher function to the feature's dispatcher module instead (its
KNOWN entry takes the import over), or, if it truly belongs where it is, add it to KNOWN's stragglers in the same PR
with the reason in a comment above it.
"""
import ast
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PKG = REPO / "ecoscribe"
SIDES = ("windows", "macos")
OS_FOLDERS = SIDES + ("linux",)  # Linux, the third platform since dictado-hx6s: an empty package for now

# Direct imports of an OS folder from shared code (after dictado-xxea, 2026-12-06). Two kinds, and only these two:
# - dispatcher modules: the one shared module per feature that picks the Windows or the macOS half, so the rest of
#   the app calls it and never the OS folder (note 0001). When a straggler's import moves behind one, the
#   dispatcher's entry takes it over.
# - stragglers: shared modules that keep a direct import, each with its reason in the comment above its entry.
KNOWN = {
    # --- dispatcher modules ---
    "ecoscribe/claude_link.py": {"ecoscribe.platform.macos.claude_link", "ecoscribe.platform.windows.claude_link",
                                 "ecoscribe.platform.linux.claude_link"},
    "ecoscribe/commands.py": {"ecoscribe.platform.macos.commands", "ecoscribe.platform.windows.commands",
                              "ecoscribe.platform.linux.commands"},
    "ecoscribe/context.py": {"ecoscribe.platform.macos.context", "ecoscribe.platform.windows.context",
                             "ecoscribe.platform.linux.context"},
    "ecoscribe/deliver.py": {"ecoscribe.platform.macos.deliver", "ecoscribe.platform.windows.deliver",
                             "ecoscribe.platform.linux.deliver"},
    "ecoscribe/detect.py": {"ecoscribe.platform.macos.detect", "ecoscribe.platform.macos.procs",
                            "ecoscribe.platform.windows.detect", "ecoscribe.platform.linux.detect",
                            "ecoscribe.platform.linux.procs"},
    "ecoscribe/diarize.py": {"ecoscribe.platform.macos.speakers", "ecoscribe.platform.windows.speakers",
                             "ecoscribe.platform.linux.speakers"},
    # the one door to the Mac-only mlx engine; models.py and transcribe.py go through engine.mlx_engine()
    "ecoscribe/engine.py": {"ecoscribe.platform.macos.mlx_engine"},
    "ecoscribe/hotkeys.py": {"ecoscribe.platform.macos.keymap"},
    "ecoscribe/ipc.py": {"ecoscribe.platform.macos.ipc", "ecoscribe.platform.windows.ipc", "ecoscribe.platform.linux.ipc",
                         "ecoscribe.platform.linux.procs",
                         # the meeting worker's handles: adopt by pid, the stop event (dictado-xxea, from meetings.py)
                         "ecoscribe.platform.macos.procs", "ecoscribe.platform.windows.procs"},
    "ecoscribe/meeting.py": {"ecoscribe.platform.macos.audio_route", "ecoscribe.platform.macos.systap",
                             "ecoscribe.platform.windows.audio_route", "ecoscribe.platform.linux.audio",
                             "ecoscribe.platform.linux.audio_route"},
    # The Linux mic is a PipeWire source picked by its description (dictado-dbae.9): the two recorders ask for it.
    "ecoscribe/audio.py": {"ecoscribe.platform.linux.audio"},
    "ecoscribe/session_rec.py": {"ecoscribe.platform.linux.audio"},
    "ecoscribe/selfupdate.py": {"ecoscribe.platform.macos.selfinstall", "ecoscribe.platform.linux.selfinstall"},
    "ecoscribe/startup.py": {"ecoscribe.platform.macos.startup", "ecoscribe.platform.windows.startup",
                             "ecoscribe.platform.linux.startup"},
    "ecoscribe/winutil.py": {"ecoscribe.platform.macos.sysutil", "ecoscribe.platform.windows.sysutil",
                             "ecoscribe.platform.linux.sysutil", "ecoscribe.platform.linux.procs",
                             "ecoscribe.platform.linux.desktop",
                             # pid_alive and the watchdog's give-up notice (dictado-xxea, from supervise.py)
                             "ecoscribe.platform.macos.procs", "ecoscribe.platform.windows.procs",
                             "ecoscribe.platform.macos.desktop", "ecoscribe.platform.windows.desktop"},
    # --- stragglers, each kept for the reason above it ---
    # The entry point wires each process together once at start: the tray, pill and prompt classes (shell), the
    # key hook and its separate --hook process, and the Mac permission watcher. Picking them is its job; a
    # dispatcher would only forward the same names, and nothing else in the app needs them.
    "ecoscribe/__main__.py": {"ecoscribe.platform.linux.keyhook", "ecoscribe.platform.linux.shell",
                              "ecoscribe.platform.linux.keys", "ecoscribe.platform.linux.kwin",
                              "ecoscribe.platform.linux.atspi",  # the Settings switch "Read inside windows" (dbae.16)
                              "ecoscribe.platform.macos.keyhook", "ecoscribe.platform.macos.permissions",
                              "ecoscribe.platform.macos.shell", "ecoscribe.platform.windows.hook",
                              "ecoscribe.platform.windows.shell"},
    # Type hints only: the import sits under TYPE_CHECKING and never runs; __main__.py hands ui.Ui the real pieces.
    "ecoscribe/ui.py": {"ecoscribe.platform.windows.shell"},
    # The window is the only user of platform/*/desktop.py's window helpers (system theme, dark title bar, reveal and
    # open a file, mic names, the webview GUI name; the give-up notice, desktop.py's one other piece, goes through
    # winutil.py), so window.py picks them in its one platform block, as a dispatcher would. The Mac permission rows
    # in Settings (status and asking, macOS only) have no Windows half to dispatch to.
    "ecoscribe/window.py": {"ecoscribe.platform.macos.desktop", "ecoscribe.platform.macos.permissions",
                            "ecoscribe.platform.windows.desktop", "ecoscribe.platform.linux.desktop",
                            "ecoscribe.platform.linux.access"},  # setup's keyboard-access step (dbae.15), as the Mac's
}


def module_name(rel: str) -> str:
    name = rel[:-3].replace("/", ".")
    return name[: -len(".__init__")] if name.endswith(".__init__") else name


def imports(rel: str, source: str):
    """Yield (absolute module, imported name or None) for every import in `source`, the file at repo path `rel`."""
    parts = module_name(rel).split(".")
    package = parts if rel.endswith("__init__.py") else parts[:-1]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name, None
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - (node.level - 1)] if node.level else []
            mod = ".".join(base + ([node.module] if node.module else []))
            for a in node.names:
                yield mod, a.name


def platform_imports(rel: str, source: str) -> set[str]:
    """The OS-folder modules `source` imports, as ecoscribe.platform.<side>[.<module>]."""
    found = set()
    for mod, name in imports(rel, source):
        if mod == "ecoscribe.platform" and name in OS_FOLDERS:
            found.add(f"ecoscribe.platform.{name}")
            continue
        parts = mod.split(".")
        if parts[:2] != ["ecoscribe", "platform"] or len(parts) < 3 or parts[2] not in OS_FOLDERS:
            continue
        found.add(f"{mod}.{name}" if len(parts) == 3 and name and name != "*" else ".".join(parts[:4]))
    return found


def check(found: dict, known: dict) -> tuple[list[str], list[str]]:
    """(new direct imports, KNOWN entries no longer in the code), each as 'file -> module'."""
    new = [f"{f} -> {m}" for f, mods in sorted(found.items()) for m in sorted(mods - known.get(f, set()))]
    stale = [f"{f} -> {m}" for f, mods in sorted(known.items()) for m in sorted(mods - found.get(f, set()))]
    return new, stale


def sources():
    for path in sorted(PKG.rglob("*.py")):
        yield path.relative_to(REPO).as_posix(), path.read_text(encoding="utf-8")


# --- the scanner itself, on invented source ---------------------------------------------------------------------

def test_relative_absolute_and_package_forms_are_all_seen():
    rel = "ecoscribe/feature.py"
    assert platform_imports(rel, "from .platform.windows.sendkeys import press_tab") == \
        {"ecoscribe.platform.windows.sendkeys"}
    assert platform_imports(rel, "import ecoscribe.platform.macos.keys as k") == {"ecoscribe.platform.macos.keys"}
    assert platform_imports(rel, "from ecoscribe.platform.windows import hook, shell") == \
        {"ecoscribe.platform.windows.hook", "ecoscribe.platform.windows.shell"}
    assert platform_imports(rel, "from .platform import macos") == {"ecoscribe.platform.macos"}
    assert platform_imports("ecoscribe/sub/x.py", "def f():\n    from ..platform.macos import keys\n") == \
        {"ecoscribe.platform.macos.keys"}


def test_the_contract_and_shared_modules_are_not_platform_imports():
    rel = "ecoscribe/feature.py"
    for src in ("from .platform import base", "from .platform.base import CAPABILITIES", "from . import deliver",
                "import ecoscribe.platform", "from .platformish import windows"):
        assert platform_imports(rel, src) == set(), src


def test_a_new_direct_import_is_reported_and_a_gone_one_is_stale():
    known = {"ecoscribe/deliver.py": {"ecoscribe.platform.windows.deliver"}}
    found = {"ecoscribe/deliver.py": {"ecoscribe.platform.windows.deliver"},
             "ecoscribe/app.py": {"ecoscribe.platform.windows.sendkeys"}}
    assert check(found, known) == (["ecoscribe/app.py -> ecoscribe.platform.windows.sendkeys"], [])
    assert check({}, known) == ([], ["ecoscribe/deliver.py -> ecoscribe.platform.windows.deliver"])


# --- the real tree --------------------------------------------------------------------------------------------

def test_feature_code_reaches_the_os_folders_only_through_the_known_list():
    found = {}
    for rel, src in sources():
        if rel.startswith("ecoscribe/platform/"):
            continue
        mods = platform_imports(rel, src)
        if mods:
            found[rel] = mods
    new, stale = check(found, KNOWN)
    assert not new, ("Shared code imports an OS folder directly (decision note 0001, ARCHITECTURE.md). Go through "
                     "a dispatcher module, or add it to KNOWN with the reason:\n  " + "\n  ".join(new))
    assert not stale, "No longer imported: take these off KNOWN in tests/test_structure.py:\n  " + "\n  ".join(stale)


def cross_imports(rel: str, source: str) -> list[str]:
    """The other OS folders an OS folder's file imports, as 'file -> module'."""
    side = next((s for s in OS_FOLDERS if rel.startswith(f"ecoscribe/platform/{s}/")), None)
    if side is None:
        return []
    return [f"{rel} -> {m}" for m in sorted(platform_imports(rel, source))
            if m.split(".")[2] != side]


def test_a_linux_import_is_seen_and_crossing_between_any_two_os_folders_is_caught():
    assert platform_imports("ecoscribe/feature.py", "from .platform.linux.keys import press_tab") == \
        {"ecoscribe.platform.linux.keys"}
    assert platform_imports("ecoscribe/feature.py", "from .platform import linux") == {"ecoscribe.platform.linux"}
    assert cross_imports("ecoscribe/platform/linux/paste.py", "from ..windows import sendkeys") == \
        ["ecoscribe/platform/linux/paste.py -> ecoscribe.platform.windows.sendkeys"]
    assert cross_imports("ecoscribe/platform/macos/keys.py", "from ecoscribe.platform.linux import keys") == \
        ["ecoscribe/platform/macos/keys.py -> ecoscribe.platform.linux.keys"]
    assert cross_imports("ecoscribe/platform/linux/keys.py", "from . import evdev_reader") == []


def test_the_linux_package_exists():
    assert (PKG / "platform" / "linux" / "__init__.py").is_file()


def test_the_os_folders_never_import_each_other():
    bad = [line for rel, src in sources() for line in cross_imports(rel, src)]
    assert not bad, bad


def test_only_the_window_imports_pywebview():
    bad = [rel for rel, src in sources() if rel != "ecoscribe/window.py"
           and any(m == "webview" or m.startswith("webview.") for m, _ in imports(rel, src))]
    assert not bad, f"pywebview belongs to the window process (window.py) only: {bad}"


def test_paths_imports_nothing_else_from_the_app():
    rel = "ecoscribe/paths.py"
    bad = [m for m, _ in imports(rel, (REPO / rel).read_text(encoding="utf-8"))
           if m == "ecoscribe" or m.startswith("ecoscribe.")]
    assert not bad, bad


def test_text_cleanup_never_calls_claude():
    rel = "ecoscribe/text.py"
    names = {f"{m}.{n}" if n else m for m, n in imports(rel, (REPO / rel).read_text(encoding="utf-8"))}
    assert not {n for n in names if n.startswith("ecoscribe.claude_cli")}, names


def test_the_mac_focus_listener_comes_from_ipc():
    """dictado-xxea: the window's second-launch listener is ipc.focus_listener (platform/macos/ipc.py)."""
    rel = "ecoscribe/platform/macos/ipc.py"
    tree = ast.parse((REPO / rel).read_text(encoding="utf-8"))
    assert "focus_listener" in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    names = {n for m, n in imports("ecoscribe/ipc.py", (REPO / "ecoscribe/ipc.py").read_text(encoding="utf-8"))
             if m == "ecoscribe.platform.macos.ipc"}
    assert "focus_listener" in names


def test_both_procs_modules_have_the_meeting_stop_event():
    """dictado-xxea: ipc.py re-exports StopEvent from either side (a no-op on macOS, whose worker stops on DIR/stop)."""
    for side in SIDES:
        tree = ast.parse((PKG / "platform" / side / "procs.py").read_text(encoding="utf-8"))
        assert {"StopEvent", "PidProc", "attach_pid"} <= {n.name for n in tree.body
                                                          if isinstance(n, (ast.ClassDef, ast.FunctionDef))}, side


def test_models_and_transcribe_reach_mlx_through_the_engine():
    """dictado-xxea: engine.py is the one door to the macOS speech engine (platform/macos/mlx_engine.py)."""
    tree = ast.parse((PKG / "engine.py").read_text(encoding="utf-8"))
    assert "mlx_engine" in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    for rel in ("ecoscribe/models.py", "ecoscribe/transcribe.py"):
        names = {n for m, n in imports(rel, (REPO / rel).read_text(encoding="utf-8")) if m == "ecoscribe.engine"}
        assert "mlx_engine" in names, rel
