"""The speech engine on CUDA on Linux (dictado-dbae.2): the Linux GPU runtime pack (cuBLAS only), the order the
libraries are opened in before the engine, who needs the pack, and the CPU model on a Linux PC without an NVIDIA
GPU. All with fakes (no network, no CUDA), except the one `gpu` test at the end."""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ecoscribe import gpu, gpu_runtime as rt, models
from ecoscribe.config import TextCfg, WhisperCfg

REPO = Path(__file__).resolve().parent.parent
LIBS = {"nvidia/cublas/lib/libcublas.so.12": b"cublas " * 4000, "nvidia/cublas/lib/libcublasLt.so.12": b"lt " * 7000,
        "nvidia/cublas/lib/libnvblas.so.12": b"not in the pack " * 10}


def _tool(name):
    sys.path.insert(0, str(REPO / "tools"))
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pack = _tool("runtime_pack")


def make_linux_pack(tmp_path, libs=LIBS):
    """A site-packages with a fake nvidia-cublas-cu12, the Linux pack zip and its manifest."""
    site = tmp_path / "site"
    for name, data in libs.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_bytes(data)
    out = tmp_path / "out"
    out.mkdir()
    return pack.build(site, out, new=True, manifest_path=tmp_path / "gpu_runtime_linux.json", os_name="linux",
                      say=lambda *a: None)


@pytest.fixture
def fresh(monkeypatch):
    """No library opened yet in this process (preload keeps what it opened)."""
    monkeypatch.setattr(rt, "_preloaded", {})
    monkeypatch.delenv(rt.ENV_DIR, raising=False)


# ---------------- which pack ----------------
def test_each_os_reads_its_own_pack():
    assert rt.manifest_path("win32") == rt.MANIFEST
    assert rt.manifest_path("linux") == REPO / "ecoscribe" / "gpu_runtime_linux.json"
    assert rt.manifest_path("darwin") is None and rt.manifest(platform="darwin") is None
    assert rt.os_name("linux") == rt.os_name("linux2") == "linux"
    assert rt.os_name("win32") == "windows" and rt.os_name("darwin") == "macos"
    win = rt.manifest(platform="win32")
    assert win and "linux" not in win["asset"]  # a Linux app never downloads the Windows DLLs


def test_the_linux_pack_is_only_cublas_and_matches_what_the_app_opens():
    assert pack.names(os_name="linux") == ["libcublas.so.12", "libcublasLt.so.12"]
    assert set(pack.names(os_name="linux")) == set(rt.LINUX_LIBS)
    assert not any("cudnn" in n or "cudart" in n for n in pack.names(os_name="linux"))
    assert pack.tag(1, "linux") == "gpu-runtime-linux-1" and pack.tag(1) == "gpu-runtime-1"
    assert pack.asset(1, "linux") == "ecoscribe-gpu-runtime-linux-1.zip" and pack.asset(1) == "ecoscribe-gpu-runtime-1.zip"
    assert pack.url(1, "linux").endswith("/releases/download/gpu-runtime-linux-1/ecoscribe-gpu-runtime-linux-1.zip")


def test_the_linux_pack_is_built_from_the_pip_wheel_and_unpacks(tmp_path):
    zp, m = make_linux_pack(tmp_path)
    assert zp.name == "ecoscribe-gpu-runtime-linux-1.zip" and m["asset"] == zp.name
    assert set(m["files"]) == {"nvidia/cublas/lib/libcublas.so.12", "nvidia/cublas/lib/libcublasLt.so.12"}
    assert "--os linux --new" in m["made_by"] and "gpu-runtime-linux-1" in m["made_by"]
    assert json.loads((tmp_path / "gpu_runtime_linux.json").read_text(encoding="utf-8"))["version"] == 1
    again, m2 = pack.build(tmp_path / "site", tmp_path / "out", manifest_path=tmp_path / "gpu_runtime_linux.json",
                           os_name="linux", say=lambda *a: None)
    assert m2 == m and again == zp  # the same libraries: the same pack, no new version
    root = rt.unpack(zp, tmp_path / "data", m)
    assert rt.check(root, m, full=True) is None
    assert (root / "nvidia/cublas/lib/libcublasLt.so.12").read_bytes() == LIBS["nvidia/cublas/lib/libcublasLt.so.12"]


def test_a_linux_build_with_cublas_inside_is_caught(tmp_path):
    _, m = make_linux_pack(tmp_path)
    dist = tmp_path / "dist"
    for rel in ("_internal/nvidia/cublas/lib/libcublas.so.12", "_internal/ctranslate2.libs/libctranslate2.so.4",
                "_internal/libpython3.12.so.1.0"):
        (dist / rel).parent.mkdir(parents=True, exist_ok=True)
        (dist / rel).write_bytes(b"x")
    assert pack.bundled(dist, m) == [str(Path("_internal/nvidia/cublas/lib/libcublas.so.12"))]


def test_the_pack_cli_finds_the_site_packages_with_the_wheels(tmp_path):
    (tmp_path / "b" / "nvidia").mkdir(parents=True)
    assert pack.site_with_nvidia([str(tmp_path / "a"), str(tmp_path / "b")]) == tmp_path / "b"
    with pytest.raises(SystemExit):
        pack.site_with_nvidia([str(tmp_path / "a")])


# ---------------- who needs it ----------------
def test_the_installed_linux_app_needs_the_pack_a_source_run_does_not(tmp_path):
    zp, m = make_linux_pack(tmp_path)
    assert rt.needed(m, frozen=True, platform="linux")
    assert not rt.needed(m, frozen=False, platform="linux")  # a source run: pip nvidia-cublas-cu12
    assert not rt.needed({}, frozen=True, platform="linux")  # no manifest in the build
    data = tmp_path / "data"
    assert rt.missing(data, m, frozen=True, platform="linux") == rt.MISSING
    assert rt.missing(data, m, frozen=False, platform="linux") is None
    rt.unpack(zp, data, m)
    assert rt.missing(data, m, frozen=True, platform="linux") is None


def test_no_old_install_folder_is_adopted_or_cleaned_on_linux(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert rt.legacy_dir("linux") is None  # ensure() must never remove an nvidia folder inside the Linux app
    assert rt.legacy_dir("win32") == tmp_path


# ---------------- where the libraries are opened from ----------------
def test_the_installed_app_opens_only_the_pack(tmp_path, fresh):
    zp, m = make_linux_pack(tmp_path)
    root = rt.unpack(zp, tmp_path / "data", m)
    site = tmp_path / "site"
    assert rt.lib_dirs("linux", frozen=True, data=tmp_path / "data", m=m, site_dirs=[str(site)]) == \
        [root / "nvidia/cublas/lib"]
    # a source run: the pack first, then the pip copy
    assert rt.lib_dirs("linux", frozen=False, data=tmp_path / "data", m=m, site_dirs=[str(site)]) == \
        [root / "nvidia/cublas/lib", site / "nvidia/cublas/lib"]
    # nothing downloaded and a source run: the pip copy only
    assert rt.lib_dirs("linux", frozen=False, data=tmp_path / "none", m=m, site_dirs=[str(site)]) == \
        [site / "nvidia/cublas/lib"]
    assert rt.lib_dirs("linux", frozen=True, data=tmp_path / "none", m=m, site_dirs=[str(site)]) == []
    assert rt.lib_dirs("win32", frozen=True, data=tmp_path / "data", m=m) == []


def test_cublaslt_is_opened_first_globally_and_only_once(tmp_path, fresh):
    lib = tmp_path / "lib"
    lib.mkdir()
    for n in rt.LINUX_LIBS:
        (lib / n).write_bytes(b"x")
    opened = []
    got = rt.preload([lib], platform="linux", opener=lambda p: opened.append(Path(p).name) or object())
    assert opened == ["libcublasLt.so.12", "libcublas.so.12"]  # libcublas.so.12 needs libcublasLt.so.12
    assert got == [str(lib / "libcublasLt.so.12"), str(lib / "libcublas.so.12")]
    assert rt.preload([lib], platform="linux", opener=lambda p: opened.append(p)) == []  # a second call: nothing
    assert len(opened) == 2


def test_a_missing_or_broken_copy_falls_through_to_the_next_folder(tmp_path, fresh):
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        d.mkdir()
    (a / "libcublasLt.so.12").write_bytes(b"broken")
    for n in rt.LINUX_LIBS:
        (b / n).write_bytes(b"x")

    def opener(path):
        if Path(path).parent == a:
            raise OSError("invalid ELF header")
        return object()
    assert rt.preload([a, b], platform="linux", opener=opener) == [str(b / n) for n in rt.LINUX_LIBS]


def test_preload_does_nothing_off_linux_or_without_the_libraries(tmp_path, fresh):
    def opener(p):
        raise AssertionError("must not open anything")
    assert rt.preload([tmp_path], platform="win32", opener=opener) == []
    assert rt.preload([tmp_path], platform="darwin", opener=opener) == []
    assert rt.preload([tmp_path], platform="linux", opener=opener) == []  # empty folder: CTranslate2 tries the system


def test_the_selftest_can_see_which_cuda_libraries_loaded():
    maps = "\n".join([
        "7f00-7f01 r-xp 00000000 00:1f 1 /opt/app/_internal/ctranslate2.libs/libctranslate2-5a650b64.so.4.7.1",
        "7f01-7f02 r-xp 00000000 00:1f 2 /home/u/.local/share/ecoscribe/runtime/1/nvidia/cublas/lib/libcublasLt.so.12",
        "7f02-7f03 r-xp 00000000 00:1f 3 /home/u/.local/share/ecoscribe/runtime/1/nvidia/cublas/lib/libcublas.so.12",
        "7f03-7f04 r-xp 00000000 00:1f 4 /usr/lib64/libcuda.so.620.85.02",
        "7f04-7f05 r-xp 00000000 00:1f 5 /usr/lib64/libc.so.6",
        "7f05-7f06 rw-p 00000000 00:00 0 [heap]",
    ])
    got = rt.loaded_libs(maps)
    assert got == ["libctranslate2-5a650b64.so.4.7.1", "libcublas.so.12", "libcublasLt.so.12", "libcuda.so.620.85.02"]
    assert not any("cudnn" in n for n in got)


# ---------------- the driver, and no GPU ----------------
def test_the_driver_is_asked_through_libcuda_on_linux(monkeypatch):
    seen = []

    def cdll(name, *a, **k):
        seen.append(name)
        raise OSError(f"{name}: cannot open shared object file")
    monkeypatch.setattr(gpu.ctypes, "CDLL", cdll)
    assert gpu._cuda_driver("linux") is None and seen == ["libcuda.so.1"]  # no NVIDIA driver: no GPU
    assert gpu._cuda_driver("darwin") is None and seen == ["libcuda.so.1"]  # the Mac never asks

    class Lib:
        @staticmethod
        def cuDriverGetVersion(ref):
            ref._obj.value = 13050
            return 0
    monkeypatch.setattr(gpu, "_cuda_driver", lambda platform=None: Lib())
    assert gpu.driver_cuda() == 13050


def test_a_linux_pc_without_an_nvidia_driver_dictates_on_the_cpu_model(monkeypatch):
    monkeypatch.setattr(models.sys, "platform", "linux")
    monkeypatch.setattr(gpu, "driver_cuda", lambda: None)
    assert models.no_gpu(WhisperCfg(device="cuda")) == models.NO_CARD
    cpu, fast, big = models.setup_models(WhisperCfg(), ["en"], cpu=models.NO_CARD)
    assert cpu["name"] == models.CPU_MODEL and cpu["required"] and not fast["required"] and not big["required"]
    assert models.cpu_choices(["sv"], models.NO_CARD)[0]["name"] == models.CPU_SV_MODEL
    monkeypatch.setattr(gpu, "driver_cuda", lambda: 13050)
    monkeypatch.setattr(gpu, "card_mb", lambda: 2048)
    assert "2 GB" in models.no_gpu(WhisperCfg(device="cuda"))  # a small card counts as none, as on Windows
    monkeypatch.setattr(gpu, "card_mb", lambda: 8192)
    assert models.no_gpu(WhisperCfg(device="cuda")) is None  # the GPU runs it


def test_a_cuda_failure_on_linux_sends_dictation_to_the_cpu(monkeypatch):
    """No cuBLAS found (nothing preloaded): CTranslate2's error is a GPU error, the engine loads the CPU model."""
    from ecoscribe.engine import Engine
    made = []

    def factory(name, device, compute_type, local_files_only=False):
        made.append((name, device))
        if device == "cuda":
            raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")
        return SimpleNamespace(detect_language=lambda a, vad_filter=False: ("en", 0.9, [("en", 0.9)]),
                               transcribe=lambda a, **k: (iter([]), SimpleNamespace(duration=1.0)))
    monkeypatch.setattr(Engine, "runtime_missing", staticmethod(lambda: None))
    monkeypatch.setattr(gpu, "card_mb", lambda: 8192)
    e = Engine(WhisperCfg(device="cuda"), TextCfg(), model_factory=factory, resolve=lambda n: n)
    e.load()
    assert e.device == "cpu" and "libcublas" in e.fallback_reason and made[-1] == (models.CPU_MODEL, "cpu")
    with pytest.raises(RuntimeError):  # the engine worker's load: it notes the GPU failure and exits (gpu.py)
        Engine(WhisperCfg(device="cuda"), TextCfg(), model_factory=factory, resolve=lambda n: n).load(fallback=False)


def test_the_old_driver_notice_points_at_the_system_updates_on_linux(monkeypatch):
    monkeypatch.setattr(gpu.sys, "platform", "linux")
    assert "system's updates" in gpu.notice("CUDA driver version is insufficient for CUDA runtime version", 11080)
    monkeypatch.setattr(gpu.sys, "platform", "win32")
    assert "nvidia.com/drivers" in gpu.notice("CUDA driver version is insufficient for CUDA runtime version", 11080)


# ---------------- the real GPU ----------------
@pytest.mark.gpu
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the Linux cuBLAS preload")
def test_tiny_runs_on_cuda_with_only_cublas_preloaded(fresh):
    np = pytest.importorskip("numpy")
    if gpu.driver_cuda() is None:
        pytest.skip("no NVIDIA driver")
    got = rt.preload()
    if not got and "libcublas.so.12" not in "".join(rt.loaded_libs()):
        pytest.skip("no cuBLAS here: pip install nvidia-cublas-cu12")
    from faster_whisper import WhisperModel
    m = WhisperModel("tiny", device="cuda", compute_type="float16")
    list(m.transcribe(np.zeros(16000 * 3, np.float32))[0])
    libs = rt.loaded_libs()
    assert any(n.startswith("libcublas.so") for n in libs) and any(n.startswith("libcublasLt") for n in libs)
    assert not any(n.startswith("libcudnn") for n in libs)


def test_the_published_linux_pack_is_described(monkeypatch):
    """dictado-dbae.14: the manifest names release gpu-runtime-linux-<N>, cuBLAS only, and the start-up hook opens
    it (Windows adds its DLL folders at the same call)."""
    m = rt.manifest(platform="linux")
    assert m and m["url"].endswith(f"/gpu-runtime-linux-{m['version']}/ecoscribe-gpu-runtime-linux-{m['version']}.zip")
    assert sorted(m["files"]) == ["nvidia/cublas/lib/libcublas.so.12", "nvidia/cublas/lib/libcublasLt.so.12"]
    if sys.platform.startswith("linux"):
        from ecoscribe.platform.linux import sysutil
        monkeypatch.setattr(rt, "preload", lambda: ["/x/libcublasLt.so.12"])
        assert sysutil.add_cuda_dll_dirs() == ["/x/libcublasLt.so.12"]


def test_out_of_memory_is_never_remembered(tmp_path):
    """dictado-dbae.19: a game holding the GPU's memory is not a broken GPU: the next worker tries it again."""
    oom = "RuntimeError: CUDA failed with error out of memory"
    assert gpu.passing(oom) and not gpu.passing("RuntimeError: CUDA driver version is insufficient")
    gpu.remember_bad(tmp_path, "1.0.0", 13050, oom)  # a note left by an older app
    assert gpu.known_bad(tmp_path, "1.0.0", 13050) is None
    gpu.remember_bad(tmp_path, "1.0.0", 13050, "RuntimeError: CUDA driver version is insufficient")
    assert gpu.known_bad(tmp_path, "1.0.0", 13050)
