"""Build Ecoscribe for Linux: Ecoscribe-<version>-linux-x86_64.tar.gz (dictado-dbae.8).

    python tools/build_linux.py [--install]

1. PyInstaller: packaging/linux/ecoscribe-linux.spec -> build/linux/dist/Ecoscribe (onedir)
2. no cuBLAS in it: those libraries are the Linux GPU runtime pack the app downloads once (dictado-dbae.2)
3. the built app checks a known signature (`Ecoscribe --signature-check`), as it must for its own updates
4. the tarball: Ecoscribe-<version>-linux-x86_64/ with app/, install.sh, VERSION and the icon
5. --install: runs its install.sh for this user (~/.local/share/ecoscribe/app/<version>, the current link)

Built on the oldest Linux it should run on (CI: ubuntu-22.04): PyInstaller bundles the libraries it finds, which
need that glibc or newer.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
OUT = APP / "build" / "linux"
SPEC = APP / "packaging" / "linux" / "ecoscribe-linux.spec"
CUDA_LIST = APP / "packaging" / "linux" / "cuda_libs.txt"
SYSTEM_LIST = APP / "packaging" / "linux" / "system_libs.txt"


def version() -> str:
    from ecoscribe import __version__
    return __version__


def tarball_name(ver: str) -> str:
    return f"Ecoscribe-{ver}-linux-x86_64.tar.gz"


def cuda_libs() -> list[str]:
    return [line.strip() for line in CUDA_LIST.read_text().splitlines() if line.strip() and not line.startswith("#")]


def stray_cuda(dist: Path, names: list[str]) -> list[str]:
    """The pack's libraries found in the build: none may ship in the app."""
    return sorted(str(p.relative_to(dist)) for p in dist.rglob("*") if p.name in set(names))


def system_libs() -> list[str]:
    """Libraries the app takes from the user's system, never from the build machine (dictado-dw8m)."""
    return [line.strip() for line in SYSTEM_LIST.read_text().splitlines() if line.strip() and not line.startswith("#")]


def drop_system_libs(toc: list) -> list:
    """PyInstaller's binaries without the system ones (the spec calls this)."""
    names = set(system_libs())
    return [t for t in toc if Path(t[0]).name not in names]


def stray_system_libs(dist: Path) -> list[str]:
    """System libraries found at the app's top level (a wheel's own renamed copy in its .libs folder is fine)."""
    names = set(system_libs())
    return sorted(str(p.relative_to(dist)) for p in dist.rglob("*") if p.name in names)


def pyinstaller(ver: str) -> Path:
    env = dict(os.environ, ECOSCRIBE_VERSION=ver)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(OUT / "dist"),
                    "--workpath", str(OUT / "work"), str(SPEC)], check=True, env=env)
    return OUT / "dist" / "Ecoscribe"


def stage(dist: Path, ver: str) -> Path:
    from ecoscribe.icon import mark_image
    root = OUT / f"Ecoscribe-{ver}-linux-x86_64"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    shutil.copytree(dist, root / "app", symlinks=True)
    shutil.copy2(APP / "packaging" / "linux" / "install.sh", root / "install.sh")
    (root / "install.sh").chmod(0o755)
    (root / "VERSION").write_text(ver + "\n")
    mark_image(256).save(root / "ecoscribe.png")
    return root


def pack(root: Path, ver: str) -> Path:
    out = OUT / tarball_name(ver)
    with tarfile.open(out, "w:gz", compresslevel=6) as tar:
        tar.add(root, arcname=root.name)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--install", action="store_true", help="run install.sh for this user after the build")
    ap.add_argument("--no-start", action="store_true", help="with --install: don't start the app")
    args = ap.parse_args(argv)
    ver = version()
    dist = pyinstaller(ver)
    bad = stray_cuda(dist, cuda_libs())
    if bad:
        print("cuBLAS libraries in the app (they belong in the GPU runtime pack):", *bad, sep="\n  ", file=sys.stderr)
        return 1
    bad = stray_system_libs(dist)
    if bad:
        print("system libraries in the app (they must come from the user's system):", *bad, sep="\n  ",
              file=sys.stderr)
        return 1
    if subprocess.run([str(dist / "Ecoscribe"), "--signature-check"], timeout=120).returncode != 0:
        print("the built app can't check an update's signature, so it could never update itself (cryptography missing "
              "or broken in the build)", file=sys.stderr)
        return 1
    root = stage(dist, ver)
    out = pack(root, ver)
    print(f"built {out} ({out.stat().st_size / 1024 ** 2:.0f} MB)")
    if args.install:
        subprocess.run([str(root / "install.sh"), *(["--no-start"] if args.no_start else [])], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
