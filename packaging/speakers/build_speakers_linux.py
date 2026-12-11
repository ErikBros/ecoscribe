"""Build the speaker add-on for Linux: EcoscribeSpeakers (onedir) + Ecoscribe-Speakers-<ver>-linux-x86_64.tar.xz.

    DICTADO_SPEAKERS_MODEL=<community-1 folder> python packaging/speakers/build_speakers_linux.py \
        --python <speakers venv python> [--no-tarball] [--install]

The speakers venv: torch (PyPI's Linux wheels, CUDA 13: NVIDIA driver 580 or newer, else the pass runs on the CPU) +
pyannote.audio 4 + soundfile + pyinstaller. The weights folder is the community-1 snapshot (gated on Hugging Face:
accept its terms once, then copy the snapshot); it is bundled, never committed. xz, not gzip: CUDA and cuDNN make the
add-on ~4.4 GB; xz packs it to ~2.3 GB, still above GitHub's 2 GB per release file, so it goes up in two parts
(.part1, .part2) that `cat` joins while unpacking. The tarball holds
EcoscribeSpeakers/ and install.sh, which copies it to the folder the app looks in (platform/linux/speakers.py:
~/.local/share/ecoscribe-speakers).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent
VERSION = "1.2.0"  # the add-on's own version, the same program as Windows' 1.2.0
OUT = APP / "build" / "linux-speakers"
INSTALL_SH = """#!/bin/sh
# Install the Ecoscribe speaker add-on for this user (no root): ~/.local/share/ecoscribe-speakers.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
DEST=${XDG_DATA_HOME:-$HOME/.local/share}/ecoscribe-speakers
mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST.new"
cp -a "$HERE/EcoscribeSpeakers" "$DEST.new"
rm -rf "$DEST"
mv "$DEST.new" "$DEST"
echo "Ecoscribe speaker add-on installed in $DEST. Restart Ecoscribe (Quit, then open it) to use it."
"""


def tarball_name(version: str = VERSION) -> str:
    return f"Ecoscribe-Speakers-{version}-linux-x86_64.tar.xz"


PART = 1_900_000_000  # GitHub takes at most 2 GiB per release file: a bigger tarball goes up in parts of this size


def split(path: Path, part: int = PART) -> list[Path]:
    """<name>.part1, .part2, ... of at most `part` bytes each, joined again with `cat <name>.part* | tar -xJf -`;
    the whole file goes. A file that fits stays as it is."""
    if path.stat().st_size <= part:
        return [path]
    parts = []
    with path.open("rb") as f:
        while chunk := f.read(part):
            out = path.with_name(f"{path.name}.part{len(parts) + 1}")
            out.write_bytes(chunk)
            parts.append(out)
    path.unlink()
    return parts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", required=True, help="the speakers venv's python")
    ap.add_argument("--no-tarball", action="store_true")
    ap.add_argument("--install", action="store_true", help="install the built add-on for this user")
    a = ap.parse_args(argv)
    model = os.environ.get("DICTADO_SPEAKERS_MODEL")
    if not model or not (Path(model) / "config.yaml").exists():
        raise SystemExit("set DICTADO_SPEAKERS_MODEL to the community-1 folder (config.yaml, embedding, plda, segmentation)")
    env = {**os.environ, "DICTADO_SPEAKERS_VERSION": VERSION}
    subprocess.run([a.python, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(OUT / "dist"),
                    "--workpath", str(OUT / "work"), str(HERE / "speakers.spec")], check=True, env=env, cwd=HERE)
    shutil.rmtree(OUT / "work", ignore_errors=True)
    dist = OUT / "dist" / "EcoscribeSpeakers"
    size = sum(f.stat().st_size for f in dist.rglob("*") if f.is_file() and not f.is_symlink())
    print(f"built {dist}  ({size / 1e9:.2f} GB)")
    stage = OUT / f"Ecoscribe-Speakers-{VERSION}-linux-x86_64"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    shutil.move(str(dist), stage / "EcoscribeSpeakers")
    (stage / "install.sh").write_text(INSTALL_SH, encoding="utf-8")
    (stage / "install.sh").chmod(0o755)
    if not a.no_tarball:
        tgz = OUT / tarball_name()
        with tgz.open("wb") as out:  # tar | xz -T0: tarfile's own lzma is single-threaded (~20 min for 5 GB)
            tar = subprocess.Popen(["tar", "-cf", "-", "-C", str(OUT), stage.name], stdout=subprocess.PIPE)
            subprocess.run(["xz", "-T0", "-6"], stdin=tar.stdout, stdout=out, check=True)
            tar.stdout.close()
            if tar.wait():
                raise SystemExit("tar failed")
        print(f"tarball {tgz}  ({tgz.stat().st_size / 1e9:.2f} GB)")
        for part in split(tgz):
            print(f"release file {part}  ({part.stat().st_size / 1e9:.2f} GB)")
    if a.install:
        subprocess.run(["sh", str(stage / "install.sh")], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
