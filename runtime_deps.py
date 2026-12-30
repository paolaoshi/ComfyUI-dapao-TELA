"""Local Windows dependencies for the cu134 MAGI-2 engine. No model downloads."""
from __future__ import annotations

import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from runtime_fetch import fetch, sha

# NVIDIA's PyPI wheel RECORD matches the tested Windows toolkit DLL.
DLL = "cublasLt64_13.dll"
DLL_SIZE = 493474416
DLL_SHA = "cad63434448e7141629e240ea093ad596a7ef6a0f67b468ba9bc1df6e1eeee33"
CUDA_URL = ("https://files.pythonhosted.org/packages/a3/df/"
            "f1246959833e2c437db8be3e5b477f66b87f8817821ed40de6c7561c9a36/"
            "nvidia_cublas-13.8.0.4-py3-none-win_amd64.whl")
CUDA_SHA = "8c5494423bb8a46822cb6b0cb95d7fa4be2d7b96a31155dff083839ec8297910"
FF_NAME = "ffmpeg-n8.1.3-1018-g945159fc5b-win64-gpl-8.1"
FF_URL = ("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/"
          f"autobuild-2026-11-30-12-45/{FF_NAME}.zip")
FF_SHA = "69f58130894c67902d03a475cc3faec8ed621118f803b32a954d430035762264"


def _vc_runtime():
    if os.name != "nt" or sys.maxsize < 2**32:
        raise RuntimeError("当前 TELA 运行库需要 64 位 Windows 和 64 位 Python。")
    for dll in ("MSVCP140.dll", "MSVCP140_ATOMIC_WAIT.dll", "VCRUNTIME140.dll", "VCRUNTIME140_1.dll"):
        try:
            ctypes.WinDLL(dll, winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32 only
        except OSError as exc:
            raise RuntimeError(f"无法加载 {dll}，请安装或修复 Microsoft Visual C++ x64 运行库后重试。"
                               "https://aka.ms/vs/17/release/vc_redist.x64.exe") from exc


def _path_dirs():
    for item in os.environ.get("PATH", "").split(os.pathsep):
        path = Path(item.strip('"'))
        if path.is_absolute():
            yield path


def _packages(package):
    # Locate torch and imageio without importing them or initializing CUDA.
    spec = importlib.util.find_spec(package)
    if spec:
        for loc in spec.submodule_search_locations or ():
            if Path(loc).is_absolute():
                yield Path(loc)


def _h3_dirs(home):
    for parent in {Path(__file__).resolve().parent.parent, home.parent / "ComfyUI" / "custom_nodes"}:
        runtime = parent / "ComfyUI-Mie-Tela" / ".runtime"
        if runtime.is_dir():
            yield runtime


def _cuda_dirs(home):
    for package in _packages("torch"):
        yield package / "lib"
        yield package.parent / "nvidia" / "cu13" / "bin" / "x86_64"
    for key, value in os.environ.items():
        if key == "CUDA_PATH" or key.startswith("CUDA_PATH_V13_"):
            root = Path(value.strip('"'))
            if root.is_absolute():
                yield root / "bin" / "x64"
                yield root / "bin"
    for h3 in _h3_dirs(home):
        yield h3 / "tela" / "bin"
        yield from sorted(h3.glob("tela-v*-cu13*/bin"), reverse=True)
    yield from _path_dirs()


def _extract(home, label, url, digest, size, entries, offline):
    """Only extract fixed members, never untrusted archive paths. Publish all or none."""
    deps = home / "deps"
    target = deps / label
    if target.exists():
        manifest = target / "files.json"
        if manifest.is_file():
            meta = json.loads(manifest.read_text("utf8"))
            if meta.get("archive") == digest and all(
                (target / dst).is_file() and (target / dst).stat().st_size == length
                and sha(target / dst) == (pin or meta.get("files", {}).get(dst))
                for _, dst, length, pin in entries
            ):
                return target
        raise RuntimeError(f"依赖缓存校验失败，请将原目录改名保留后重试。{target}")

    package = fetch(url, digest, home / "downloads" / url.rsplit("/", 1)[1], offline=offline)
    if package.stat().st_size != size:
        raise RuntimeError(f"归档大小不符。{package.name}")
    deps.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(deps).free < sum(x[2] for x in entries) + 64 * 1024**2:
        raise RuntimeError(f"空间不足，无法解压 {package.name}")
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=deps) as temp:
        stage = Path(temp) / label
        stage.mkdir()
        hashes = {}
        with zipfile.ZipFile(package) as archive:
            for member, filename, length, pin in entries:
                if archive.namelist().count(member) != 1 or archive.getinfo(member).file_size != length:
                    raise RuntimeError(f"依赖归档内容异常，无法读取 {member}")
                hash_obj = hashlib.sha256()
                with archive.open(member) as src, (stage / filename).open("xb") as dest:
                    while buf := src.read(1024**2):
                        hash_obj.update(buf)
                        dest.write(buf)
                hashes[filename] = hash_obj.hexdigest()
                if pin and hashes[filename] != pin:
                    raise RuntimeError(f"{filename} 校验不符，未启用。")
        (stage / "files.json").write_text(json.dumps({"archive": digest, "files": hashes}, indent=2), "utf8")
        stage.rename(target)
    return target


def _cuda(home, offline):
    # Never overwrite an existing PyTorch/H3 DLL. Only reuse the tested build.
    for directory in dict.fromkeys(_cuda_dirs(home)):
        dll = directory / DLL
        try:
            if dll.is_file() and dll.stat().st_size == DLL_SIZE and sha(dll) == DLL_SHA:
                return directory.resolve()
        except OSError:
            continue
    return _extract(home, "cublas-13.8.0.4", CUDA_URL, CUDA_SHA, 423266897, [
        ("nvidia/cu13/bin/x86_64/" + DLL, DLL, DLL_SIZE, DLL_SHA),
        ("nvidia_cublas-13.8.0.4.dist-info/licenses/License.txt", "License.txt", 59262, None),
    ], offline)


def _tool_paths(home, name):
    for key in (("TELA_FFMPEG", "IMAGEIO_FFMPEG_EXE") if name == "ffmpeg" else ("TELA_FFPROBE",)):
        value = Path(os.environ.get(key, "").strip('"'))
        if value.is_absolute():
            yield value
    for directory in _path_dirs():
        yield directory / (name + ".exe")
    for h3 in _h3_dirs(home):
        parent = h3 / "ffmpeg"
        yield parent / "bin" / (name + ".exe")
        yield from sorted(parent.glob("*/bin/" + name + ".exe"), reverse=True)
    if name == "ffmpeg":
        for package in _packages("imageio_ffmpeg"):
            yield from sorted((package / "binaries").glob("ffmpeg-win-x86_64-*.exe"), reverse=True)


KNOWN_TOOLS = {
    "ffmpeg": ("c093e1393774bb68b78c03fd719e63f5832aa2cbf3908889a45ab7336858095e",
               "fe87162060d20fc62fe935065a22b45eb136a202b06aee0ac242cc3933be92ab"),
    "ffprobe": ("a12a8fb843b78c80d9e431c550fcddedde6af5f022944e2b580c408153fa4059",
                "9a84e2aa20900d4b93a430d03c0183889bfb319356d0b35d261acb2dd5943d88"),
}


def trusted_tool(path, name):
    override = os.environ.get("TELA_" + name.upper())
    if override and Path(override).is_absolute() and Path(override).resolve() == path.resolve():
        return True
    return sha(path) in KNOWN_TOOLS[name]


def _find_tool(home, name):
    for path in dict.fromkeys(_tool_paths(home, name)):
        if not path.is_file() or path.suffix.lower() != ".exe":
            continue
        try:
            if not trusted_tool(path, name):
                continue
            flag = "-encoders" if name == "ffmpeg" else "-version"
            result = subprocess.run([str(path), "-hide_banner", flag], cwd=path.parent,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=10,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            markers = (b"libx264", b"aac") if name == "ffmpeg" else (b"ffprobe version",)
            if result.returncode == 0 and all(m in result.stdout.split() if b" " not in m
                                               else m in result.stdout for m in markers):
                return path.resolve()
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


def _media(home, offline):
    # TELA probes images with ffprobe, which is not included in imageio-ffmpeg.
    ffmpeg = _find_tool(home, "ffmpeg")
    ffprobe = _find_tool(home, "ffprobe")
    if ffmpeg and ffprobe:
        return ffmpeg, ffprobe
    directory = _extract(home, FF_NAME, FF_URL, FF_SHA, 197534738, [
        (FF_NAME + "/bin/ffmpeg.exe", "ffmpeg.exe", 167927808, KNOWN_TOOLS["ffmpeg"][0]),
        (FF_NAME + "/bin/ffprobe.exe", "ffprobe.exe", 167723008, KNOWN_TOOLS["ffprobe"][0]),
        (FF_NAME + "/LICENSE.txt", "LICENSE.txt", 35147, None),
    ], offline)
    return directory / "ffmpeg.exe", directory / "ffprobe.exe"


def prepare_dependencies(home: Path, offline: bool = False) -> dict:
    """Return absolute paths. Only the TELA child receives the environment changes."""
    home = Path(home).resolve()
    _vc_runtime()
    cuda = _cuda(home, offline)
    ffmpeg, ffprobe = _media(home, offline)
    print(f"[dapao-TELA] 已确认 {DLL}、FFmpeg 和 FFprobe。", file=sys.stderr, flush=True)
    return dict(cuda_bin=str(cuda), ffmpeg_bin=str(ffmpeg.parent),
                ffmpeg_exe=str(ffmpeg), ffprobe_exe=str(ffprobe))
