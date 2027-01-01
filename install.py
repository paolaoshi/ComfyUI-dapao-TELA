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


# Select by CUDA compute capability, not by marketing name or VRAM.
ARCHES = {"8.6": "86", "8.9": "89", "12.0": "120"}


def detect_device():
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("当前安装包支持 Windows x64。")
    if sys.version_info < (3, 11):
        raise RuntimeError("自动安装需要 Python 3.11 或更高版本。")
    visible = os.environ.get("CUDA_VISIBLE_DEVICES", "0").split(",")[0].strip()
    if not visible or visible == "-1":
        raise RuntimeError("CUDA_VISIBLE_DEVICES 已隐藏显卡，请选择要使用的 NVIDIA 显卡。")
    try:
        gpu = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,compute_cap,driver_version,name,uuid", "--format=csv,noheader"],
            text=True, errors="replace", creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), timeout=12)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("找不到 NVIDIA 驱动或 nvidia-smi。请先确认 ComfyUI 可用 NVIDIA 显卡。") from exc
    rows = [tuple(x.strip() for x in line.split(",")) for line in gpu.splitlines() if line.strip()]
    matches = [v for v in rows if len(v) == 5 and (v[0] == visible or
               (visible.startswith("GPU-") and v[4].startswith(visible)))]
    if len(matches) != 1:
        raise RuntimeError(f"无法确定当前 NVIDIA 显卡 {visible}，请核对 CUDA_VISIBLE_DEVICES。")
    row = matches[0]
    if row[1] not in ARCHES:
        raise RuntimeError(f"检测到 {row[3]}，SM {row[1]}。当前 R2 包适配 SM 8.6、8.9 和 12.0"
                           "（GeForce RTX 30 / 40 / 50 系）。更改显存档位无法更换显卡架构。")
    major = row[2].split(".")[0]
    if not major.isdigit() or int(major) < 580:
        raise RuntimeError(f"{row[3]} 的驱动为 {row[2]}，请更新至支持 CUDA 13 的 NVIDIA 驱动（580 系或更新）。")
    return row


def describe(row):
    return f"{row[3]} · SM {row[1]} · NVIDIA 驱动 {row[2]}"


def check_host():
    return detect_device()[3]


def require_build(device, sm):
    targets = [sm] if isinstance(sm, str) else (sm or [])
    if ARCHES[device[1]] not in targets:
        raise RuntimeError(f"{describe(device)}。此引擎不含该架构。请安装大炮 TELA 的 RTX 30 / 40 / 50 系完整节点补丁，"
                           "保留现有模型。不要单独替换 DLL。")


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


def check_cuda_image(folder, deps):
    """Doctor's overall status also includes its standalone model search.
    Only the GPU/kernel probe applies to the custom MAGI-2 model paths here.
    """
    import re
    env = os.environ.copy()
    cuda = Path(deps["cuda_bin"])
    env["PATH"] = os.pathsep.join([str(cuda/"x64"), str(cuda), deps.get("ffmpeg_bin",""), env["PATH"]])
    env["TELA_OFFLINE"] = "1"
    proc = subprocess.run([str(folder/"bin/tela.exe"), "doctor", "--json", "--device", "0"],
                          cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, encoding="utf8", errors="replace", timeout=50,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        doc = json.loads(proc.stdout)
        gpu = doc["gpu"]
        arches = set(re.findall(r"\d+", str(doc["build"]["cuda_architectures"])))
    except (KeyError, TypeError, ValueError) as ex:
        raise RuntimeError("TELA 显卡自检未完成，请核对驱动和 VC++、CUDA 依赖。"+proc.stderr[-220:]) from ex
    if not set(ARCHES.values()).issubset(arches):
        raise RuntimeError("当前引擎未包含所需的三种 GPU 架构，请重新合并完整节点包。")
    if (str(gpu.get("cc")) not in ARCHES.values() or not gpu.get("ok") or not gpu.get("kernel_image_ok")):
        raise RuntimeError(f"TELA 内核未能匹配显卡 {gpu.get('name','未知')}，SM {gpu.get('cc','未知')}。"
                           +str(gpu.get("kernel_image_error","请更新驱动并校验节点目录。")))
    print(f"[dapao-TELA] CUDA 内核匹配 {gpu['name']}，显存 {gpu.get('vram_total_mb','?')} MiB。"
          "请按可用显存选择画面尺寸和时长。",file=sys.stderr,flush=True)
    return gpu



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


RTX_ASSET = "ComfyUI-dapao-TELA-v0.3.0-win64-rtx30-40-50.zip"
RTX_URL = "https://github.com/paolaoshi/ComfyUI-dapao-TELA/releases/download/v0.3.0/" + RTX_ASSET
RTX_SHA256 = "b6d72b3d46083b84180f6758c785b2ac65e4039f218bef239b195f76181fbc56"


def ensure_rtx_files(home, offline=False):
    """Materialize only pinned runtime directories from the release. Caller holds the install lock."""
    from runtime_fetch import fetch, sha
    bundle = ROOT / "studio_bundle"
    groups = ("build_headers", "refiner_backend", "r2-rtx")
    missing = [g for g in groups if not (bundle / g).exists()]
    if not missing:
        return
    table = json.loads((bundle / "runtime.sha256.json").read_bytes())
    archive = fetch(RTX_URL, RTX_SHA256, home / "downloads" / RTX_ASSET, offline)
    prefix = "custom_nodes/ComfyUI-dapao-TELA/studio_bundle/"
    with tempfile.TemporaryDirectory(dir=bundle, prefix=".rtx-") as tmp, zipfile.ZipFile(archive) as z:
        base = Path(tmp).resolve()
        for rel, digest in table.items():
            if rel.split("/")[0] not in missing:
                continue
            target = (base / rel).resolve()
            entry = z.getinfo(prefix + rel)
            if not target.is_relative_to(base / rel.split("/")[0]) or entry.file_size > 320 * 1024**2:
                raise RuntimeError("无效的运行包文件名或大小。")
            target.parent.mkdir(exist_ok=True, parents=True)
            with z.open(entry) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out, 1024**2)
            if sha(target) != digest:
                raise RuntimeError("运行包校验失败，未安装 " + rel)
        for group in missing:
            (base / group).rename(bundle / group)


def _expected_multi_bundle():
    table = json.loads((ROOT / "studio_bundle/runtime.sha256.json").read_bytes())
    return any(k.startswith("r2-rtx/") for k in table)


def bootstrap(home, offline=False, candidate=None, comfy_port=8188, roots=None):
    """Call inside the shared launcher lock. No model checks or conversions here."""
    from runtime_manager import write, fingerprint, bin_dir
    from runtime_fetch import fetch
    target = home / "runtime"
    record = home / "active_runtime.json"
    manual = home / "dapao-tela.json"
    installed = (target / "bin/tela.exe").is_file()
    managed = (home / "auto_deps.json").exists()
    # The shared node contains the multi-architecture engine and the R2 helper.
    # Do not install a legacy SM120 binary on a different card.
    if not candidate and ((ROOT / "studio_bundle/r2-rtx").is_dir() or
                          ((ROOT / "studio_bundle/runtime.sha256.json").is_file() and _expected_multi_bundle())):
        from studio_bundle.prepare_studio import prepare_locked
        return prepare_locked(home, offline, comfy_port, roots=roots, automatic=True)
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
    device = detect_device()
    require_build(device, release.get("sm"))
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
    parser.add_argument("--check-gpu", action="store_true", help="只核对显卡、驱动与安装包，不下载或安装")
    parser.add_argument("--candidate", help="把固定发行包放到新候选目录，保留当前版本")
    opts = parser.parse_args()
    if opts.check_gpu:
        device = detect_device()
        print(describe(device))
        if (ROOT / "studio_bundle/r2-rtx").is_dir():
            import runtime_manager as mgr
            if mgr.fingerprint(ROOT / "studio_bundle/r2-rtx/bin") != mgr._RTX_FILES:
                raise RuntimeError("三架构引擎文件不完整或校验未通过。")
            print("R2 三架构包匹配。")
            home=default_home()
            cfg=home/"auto_deps.json"
            if cfg.is_file():
                check_cuda_image(ROOT / "studio_bundle/r2-rtx", mgr.read(cfg))
            elif (home/"dapao-tela.json").is_file() and mgr.read(home/"dapao-tela.json").get("cuda_bin"):
                check_cuda_image(ROOT / "studio_bundle/r2-rtx", {"cuda_bin":mgr.read(home/"dapao-tela.json")["cuda_bin"]})
            else:
                print("首次准备环境时会进一步执行 CUDA 内核检查。")
        elif (ROOT / "studio_bundle/runtime.sha256.json").is_file() and _expected_multi_bundle():
            print("显卡架构匹配。首次准备环境时会下载并校验 R2 运行包，再检查 CUDA 内核。")
        else:
            require_build(device, json.loads((ROOT / "runtime_release.json").read_bytes())["sm"])
            print("旧版自动下载引擎架构匹配。")
        return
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
