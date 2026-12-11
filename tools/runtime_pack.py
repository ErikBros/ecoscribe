"""The GPU runtime pack (dictado-7e1): the CUDA DLLs as one versioned zip, built from site-packages.

Used by tools/build.py (--runtime, --new-runtime) and tools/release_gate.py. The app side (download,
check, DLL path) is ecoscribe/gpu_runtime.py; this side writes the zip and ecoscribe/gpu_runtime.json.

Linux has its own pack (dictado-dbae.2): cuBLAS only (packaging/linux/cuda_libs.txt), taken from the pip
nvidia-cublas-cu12 wheel's nvidia/cublas/lib, published as the release gpu-runtime-linux-<N> and described by
ecoscribe/gpu_runtime_linux.json. Run on Linux with the app's Python 3.12 venv:
    python tools/runtime_pack.py --os linux            # <out>/ecoscribe-gpu-runtime-linux-<N>.zip, checked
    python tools/runtime_pack.py --os linux --new      # the libraries changed: next version + manifest
then upload the zip once, as the Windows pack (tools/build.py, "GPU runtime release"), with the Linux tag.

The zip is deterministic (sorted names, fixed dates and attributes), so the same DLLs give the same
bytes and the same sha256 on any rebuild: the published asset and a local rebuild can be compared.
A new runtime version is made only on purpose (--new-runtime), when the DLLs change: an app pinned to
version N keeps downloading exactly the N it was tested with.
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
LIST = APP / "packaging" / "windows" / "cuda_dlls.txt"
MANIFEST = APP / "ecoscribe" / "gpu_runtime.json"
# Per OS: the list of library names, the manifest, where the nvidia-* wheels keep them, the release name
OSES = {
    "windows": {"list": LIST, "manifest": MANIFEST, "glob": "nvidia/*/bin/*.dll", "name": "gpu-runtime"},
    "linux": {"list": APP / "packaging" / "linux" / "cuda_libs.txt",
              "manifest": APP / "ecoscribe" / "gpu_runtime_linux.json", "glob": "nvidia/*/lib/*.so*",
              "name": "gpu-runtime-linux"},
}
REPO = "ErikBros/ecoscribe"
MIN_DRIVER = 12000  # CUDA 12.0: what cuBLAS 12 needs from the NVIDIA driver
DATE = (1980, 1, 1, 0, 0, 0)  # the oldest a zip can say: no build time in the bytes


def names(list_path: Path | None = None, os_name: str = "windows") -> list[str]:
    list_path = list_path or OSES[os_name]["list"]
    return [line.strip() for line in Path(list_path).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def find(site: Path, wanted: list[str], os_name: str = "windows") -> dict[str, Path]:
    """{"nvidia/<pkg>/bin/<dll>": path} (Linux: nvidia/<pkg>/lib/<so>) for every library in `wanted`, from
    site-packages' nvidia-* wheels."""
    found = {}
    for dll in sorted(Path(site).glob(OSES[os_name]["glob"])):
        if dll.name in wanted and dll.is_file():
            found[dll.relative_to(site).as_posix()] = dll
    lost = sorted(set(wanted) - {Path(k).name for k in found})
    if lost:
        raise SystemExit(f"CUDA DLLs not in {site}: {', '.join(lost)} (pip install the nvidia-*-cu12 wheels)")
    return found


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while buf := f.read(1 << 20):
            h.update(buf)
    return h.hexdigest()


def entries(files: dict[str, Path]) -> dict[str, dict]:
    return {k: {"size": p.stat().st_size, "sha256": sha256(p)} for k, p in sorted(files.items())}


def write_zip(files: dict[str, Path], dest: Path) -> Path:
    """The pack, byte for byte the same for the same files."""
    dest = Path(dest)
    tmp = dest.with_name(dest.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_LZMA) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, DATE)
            info.compress_type = zipfile.ZIP_LZMA  # 20 % smaller than deflate on these DLLs; zipfile reads it
            info.create_system = 0
            info.external_attr = 0
            with open(files[name], "rb") as src, z.open(info, "w", force_zip64=True) as dst:
                while buf := src.read(1 << 20):
                    dst.write(buf)
    tmp.replace(dest)
    return dest


def asset(version: int, os_name: str = "windows") -> str:
    return f"ecoscribe-{tag(version, os_name)}.zip"


def tag(version: int, os_name: str = "windows") -> str:
    return f"{OSES[os_name]['name']}-{version}"


def url(version: int, os_name: str = "windows") -> str:
    return f"https://github.com/{REPO}/releases/download/{tag(version, os_name)}/{asset(version, os_name)}"


def load(path: Path = MANIFEST) -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build(site: Path, out: Path, new: bool = False, manifest_path: Path | None = None,
          list_path: Path | None = None, say=print, os_name: str = "windows") -> tuple[Path, dict]:
    """The pack for this app in `out`, checked against the manifest. new=True (the DLLs changed on
    purpose): the next version, and a new manifest written. Raises SystemExit with what to do."""
    manifest_path = Path(manifest_path or OSES[os_name]["manifest"])
    cur = load(manifest_path)
    files = find(Path(site), names(list_path, os_name), os_name)
    ent = entries(files)
    if cur and not new:
        if ent != cur.get("files"):
            raise SystemExit(f"the CUDA DLLs in {site} differ from GPU runtime {cur['version']} (the one this app "
                             "downloads): run tools/build.py --new-runtime to make the next version, or reinstall the "
                             "wheels it was made from")
        zp = Path(out) / cur["asset"]
        if zp.exists() and zp.stat().st_size == cur["size"] and sha256(zp) == cur["sha256"]:
            say(f"GPU runtime {cur['version']}: {zp} matches the manifest")
            return zp, cur
        write_zip(files, zp)
        if zp.stat().st_size != cur["size"] or sha256(zp) != cur["sha256"]:
            raise SystemExit(f"rebuilt {zp.name} differs from the published one (another zlib?): download the "
                             f"published asset from {cur['url']} into {out} instead")
        say(f"GPU runtime {cur['version']}: rebuilt {zp}, same bytes as the manifest")
        return zp, cur
    version = int(cur["version"]) + 1 if cur else 1
    zp = write_zip(files, Path(out) / asset(version, os_name))
    how = "tools/build.py --new-runtime" if os_name == "windows" else f"tools/runtime_pack.py --os {os_name} --new"
    m = {"version": version, "asset": asset(version, os_name), "url": url(version, os_name),
         "size": zp.stat().st_size, "sha256": sha256(zp), "min_driver": MIN_DRIVER, "files": ent,
         "made_by": f"{how}; upload the zip once as release {tag(version, os_name)}"}
    Path(manifest_path).write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
    say(f"GPU runtime {version}: {zp} ({m['size'] / 1e6:.0f} MB) and {manifest_path.name} written")
    return zp, m


def site_with_nvidia(dirs: list[str] | None = None) -> Path:
    """The site-packages of this Python that holds the nvidia-* wheels."""
    import site
    dirs = list(site.getsitepackages()) if dirs is None else dirs
    for d in dirs:
        if (Path(d) / "nvidia").is_dir():
            return Path(d)
    raise SystemExit(f"no nvidia-* wheels in {', '.join(map(str, dirs))} (pip install nvidia-cublas-cu12)")


def main(argv: list[str] | None = None) -> int:
    """The Linux pack (the Windows one is built by tools/build.py --runtime): see the module notes."""
    import argparse
    ap = argparse.ArgumentParser(description="Build the GPU runtime pack from this Python's nvidia-* wheels")
    ap.add_argument("--os", dest="os_name", choices=sorted(OSES), default="linux")
    ap.add_argument("--new", action="store_true", help="the libraries changed: next pack version + manifest")
    ap.add_argument("--out", type=Path, default=Path.home() / "ecoscribe-build", help="where the zip goes")
    ap.add_argument("--site", type=Path, help="site-packages with the nvidia-* wheels (default: this Python's)")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    zp, m = build(a.site or site_with_nvidia(), a.out, new=a.new, os_name=a.os_name)
    print(f"GPU runtime {m['version']}: {zp} ({m['size'] / 1e6:.0f} MB) -> release {tag(m['version'], a.os_name)}")
    return 0


def bundled(dist: Path, m: dict) -> list[str]:
    """CUDA DLLs of the pack found inside the frozen app (should be none: they come from the pack).
    The ctranslate2 wheel's own small cudnn64_9.dll is part of ctranslate2, not of the pack."""
    want = {Path(k).name.lower() for k in m["files"]}
    out = []
    for p in Path(dist).rglob("*"):
        if not (p.suffix.lower() == ".dll" or p.name.endswith(".so") or ".so." in p.name) or not p.is_file():
            continue
        parts = [x.lower() for x in p.relative_to(dist).parts]
        if "nvidia" in parts or (p.name.lower() in want and "ctranslate2" not in parts):
            out.append(str(p.relative_to(dist)))
    return sorted(out)


if __name__ == "__main__":
    raise SystemExit(main())
