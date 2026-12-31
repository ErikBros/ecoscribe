# PyInstaller spec for Ecoscribe on Linux (onedir, x86_64). Build with: python tools/build_linux.py
# The result goes into Ecoscribe-<version>-linux-x86_64.tar.gz with install.sh (dictado-dbae.8).
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

APP = Path(SPECPATH).parents[1]  # packaging/linux -> the repo
# No cuBLAS in the app (dictado-dbae.2): it is the Linux GPU runtime pack (cuda_libs.txt, tools/runtime_pack.py),
# downloaded once by the app. tools/build_linux.py fails the build if any of them ends up in dist anyway.
binaries = collect_dynamic_libs("ctranslate2")

datas = collect_data_files("faster_whisper") + collect_data_files("webview") + collect_data_files("tzdata")
datas += [(str(APP / "ecoscribe" / "web"), "ecoscribe/web")]
for manifest in ("gpu_runtime_linux.json",):  # which GPU runtime this app downloads (once the pack is published)
    if (APP / "ecoscribe" / manifest).exists():
        datas += [(str(APP / "ecoscribe" / manifest), "ecoscribe")]

a = Analysis(
    [str(APP / "packaging" / "entry.py")],  # shared with Windows and the Mac
    pathex=[str(APP)],
    binaries=binaries,
    datas=datas,
    hiddenimports=["tzdata", "dateutil.rrule", "dateutil.tz", "webview.platforms.qt", "qtpy",
                   *collect_submodules("ecoscribe.platform.linux"), "evdev", "jeepney", "jeepney.io.blocking",
                   "cryptography.hazmat.primitives.asymmetric.ed25519",  # update_sig.py imports it when it checks
                   "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineCore", "PySide6.QtWebChannel",
                   "PySide6.QtDBus"],
    excludes=["torch", "tensorflow", "matplotlib", "pandas", "scipy", "IPython", "pytest", "PyInstaller",
              "pyaudiowpatch", "win32api", "win32con", "win32event", "comtypes", "pystray", "AppKit", "Quartz",
              "PyQt5", "PyQt6", "gi"],
    noarchive=False,
)
# The system's own libasound (system_libs.txt, dictado-dw8m): the build machine's copy can't load the PipeWire plugin
# elsewhere, and then no mic opens. tools/build_linux.py fails the build if one is in dist anyway.
_system = {l.strip() for l in (APP / "packaging" / "linux" / "system_libs.txt").read_text().splitlines()
           if l.strip() and not l.startswith("#")}
a.binaries = [b for b in a.binaries if Path(b[0]).name not in _system]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Ecoscribe", console=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Ecoscribe")
