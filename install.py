"""ComfyUI Manager post-install entry point and on-demand bootstrap."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))


def default_home():
    return Path(os.environ.get("DAPAO_TELA_MAGI2_HOME") or ROOT.parents[2] / "MAGI2_Tela_Lab").resolve()


def check_host():
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("当前自动安装包只支持 Windows x64。")
    if sys.version_info < (3, 11):
        raise RuntimeError("自动安装需要 Python 3.11 或更高版本。")
    try:
        gpu = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,compute_cap,driver_version,name", "--format=csv,noheader"],
            text=True, errors="replace", creationflags=subprocess.CREATE_NO_WINDOW, timeout=12)
        rows = [tuple(x.strip() for x in line.split(",", 3)) for line in gpu.splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("找不到 NVIDIA 驱动或 nvidia-smi。请先确认 ComfyUI 可用 NVIDIA 显卡。") from exc
    visible = (os.environ.get("CUDA_VISIBLE_DEVICES") or "0").split(",")[0].strip()
    selected = next((r for r in rows if r[0] == visible), None)
    if not selected or selected[1] != "12.0":
        raise RuntimeError(f"仅支持 SM 12.0 版本（Windows RTX 50 系），当前设备 {selected or visible}。"
                           "未下载运行包，请确认 CUDA_VISIBLE_DEVICES 和对应构建。")
    if int(selected[2].split(".")[0]) < 580:
        raise RuntimeError(f"本运行包需支持 CUDA 13 的 NVIDIA 驱动，检测到 {selected[2]}，请更新驱动。")
    return selected[3]


def unpack(archive, stage, manifest):
    from runtime_fetch import sha
    expected = manifest["files"]
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        if len(entries) != len(expected) or {m.filename for m in entries} != set(expected):
            raise ValueError("引擎文件列表与版本清单不一致。")
        for entry in entries:
            name = entry.filename
            dest = (stage / name).resolve()
            if (not dest.is_relative_to(stage.resolve()) or ":" in name or "\\" in name
                    or entry.file_size > 320 * 1024**2 or entry.is_dir()):
                raise ValueError("无效的引擎文件名或长度。")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(entry) as src, dest.open("xb") as f:
                shutil.copyfileobj(src, f, 1024**2)
            if sha(dest) != expected[name]:
                raise ValueError("运行库文件校验失败 " + name)


def verify(folder, deps, manifest):
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([deps["cuda_bin"], deps["ffmpeg_bin"], env["PATH"]])
    env["TELA_OFFLINE"] = "1"
    exe = folder / "bin" / "tela.exe"
    def execute(*args):
        run = subprocess.run([str(exe), *args], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             encoding="utf8", errors="replace", timeout=18,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        if run.returncode:
            raise RuntimeError(f"引擎启动失败 {run.returncode}。请检查 CUDA 和 Microsoft VC++ x64 运行库。"
                               + run.stdout[-350:])
        return run.stdout
    version = execute("--version")
    help_text = execute("serve", "--help")
    if (manifest["version"] not in version or "abi v" + str(manifest["abi"]) not in version.lower()
            or not all(key in help_text for key in ("--start-free", "--listen", "--idle-unload-seconds"))):
        raise RuntimeError("引擎版本、ABI 或服务启动参数不兼容。")


def dependencies_installed(home):
    path = home / "auto_deps.json"
    if not path.exists():
        return False
    from runtime_deps import DLL, DLL_SHA, trusted_tool
    from runtime_fetch import sha
    cfg = json.loads(path.read_text("utf8"))
    dll = Path(cfg["cuda_bin"]) / DLL
    return (dll.is_file() and sha(dll) == DLL_SHA
            and all(Path(cfg[k+"_exe"]).is_file() and trusted_tool(Path(cfg[k+"_exe"]), k)
                    for k in ("ffmpeg", "ffprobe")))


def bootstrap(home, offline=False, candidate=None):
    """Call inside the shared launcher lock. No model checks or conversions here."""
    from runtime_manager import write, fingerprint, bin_dir
    from runtime_fetch import fetch
    target = home / "runtime"
    record = home / "active_runtime.json"
    manual = home / "dapao-tela.json"
    installed = (target / "bin/tela.exe").is_file()
    managed = (home / "auto_deps.json").exists()
    if not candidate and installed and record.is_file():
        if not managed and manual.is_file():
            return "已有独立配置与运行库，保留原设置。"
        if managed and dependencies_installed(home):
            return "已安装，未联网检查。"
    release = json.loads((ROOT / "runtime_release.json").read_text("utf8"))
    if candidate:
        import re
        if candidate.lower() == "runtime" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", candidate):
            raise RuntimeError("请指定新的候选版本名。")
        target = home / "versions" / candidate
        if not target.resolve().is_relative_to(home) or target.exists():
            raise RuntimeError("目录已存在或超出运行目录，不覆盖旧版本。")
        target.parent.mkdir(parents=True, exist_ok=True)
    elif not installed and (target.exists() or record.exists()):
        raise RuntimeError(f"已有未完成或手动管理的运行目录 {target}，不会覆盖，请核查后处理。")
    elif installed and not record.is_file():
        # A previous install may have stopped just before its atomic metadata write.
        expected = {k[4:]: v for k, v in release["files"].items() if k.startswith("bin/")}
        if fingerprint(bin_dir(home, "runtime")) != expected:
            raise RuntimeError("已有运行库与固定版本不匹配。保留原文件，请确认来源，手动验证后再启用。")
        write(record, {"active": {"name": "runtime", "version": release["version"],
                                  "abi": release["abi"], "sha256": expected}})
        if manual.is_file() and not managed:
            return "已核对现有运行库，保留手工配置。"
    check_host()
    from runtime_deps import prepare_dependencies
    deps = prepare_dependencies(home, offline=offline)
    if installed and not candidate:
        write(home / "auto_deps.json", deps)
        return "已补齐依赖，保留现有运行库。"
    cache = home / "downloads"
    archive = fetch(release["url"], release["sha256"], cache / release["name"], offline=offline)
    with tempfile.TemporaryDirectory(dir=home, prefix="prepare-") as temp:
        stage = Path(temp) / "runtime"
        stage.mkdir()
        unpack(archive, stage, release)
        verify(stage, deps, release)
        hashes = fingerprint(stage / "bin")
        stage.rename(target)
    if candidate:
        return f"已下载候选引擎 {candidate}，当前版本未改变。请在空闲时检查并切换。"
    write(record, {"active": {"name": "runtime", "version": release["version"],
                              "abi": release["abi"], "sha256": hashes}})
    write(home / "auto_deps.json", deps)
    return f"已校验并安装 {release['name']}。不会下载模型。"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=default_home())
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--candidate", help="把固定发行包放到新候选目录，保留当前版本")
    opts = parser.parse_args()
    home = opts.home.resolve()
    home.mkdir(parents=True, exist_ok=True)
    from runtime_manager import lock
    with lock(home):
        print("[dapao-TELA]", bootstrap(home, offline=opts.offline, candidate=opts.candidate), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as err:
        print(f"[dapao-TELA] {err}", file=sys.stderr, flush=True)
        sys.exit(1)
