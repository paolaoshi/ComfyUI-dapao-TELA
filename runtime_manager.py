"""Offline MAGI-2 TELA server lifecycle. Runs outside ComfyUI's Python process."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import psutil

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

PORT = 8912
SUPPORTED_ABIS = {5}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def url(port):
    return f"http://127.0.0.1:{port}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("拒绝本地服务重定向")


def request(port, route, data=None):
    payload = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url(port) + route, data=payload, headers={"Content-Type": "application/json"})
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open(req, timeout=5) as resp:
        return json.load(resp)


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


@contextmanager
def lock(home):
    # Windows releases this lock if the launcher dies.
    import msvcrt
    with (home / ".dapao-tela.lock").open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            raise RuntimeError("另一项 TELA 启动或升级正在进行，请稍后重试。") from e
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def bin_dir(home, version):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", version), "无效的本地版本名")
    directory = home / "runtime" if version == "runtime" else home / "versions" / version
    folder = (directory / "bin").resolve()
    require(folder.is_relative_to(home), "版本目录超出本机运行目录")
    require((folder / "tela.exe").is_file(), f"找不到 {folder / 'tela.exe'}")
    return folder


def fingerprint(folder):
    files = [folder / "tela.exe", *sorted(folder.glob("*.dll"))]
    hashes = {}
    for f in files:
        with f.open("rb") as stream:
            hashes[f.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def paths(home, without_lora=False, model_overrides=None):
    path = home / "dapao-tela.json"
    require(path.is_file(), f"缺少 {path}，请按节点仓库的 config.example.json 配置本机模型。")
    cfg = read(path)
    if model_overrides:
        require(isinstance(model_overrides,dict) and set(model_overrides)<={"checkpoint","text-encoder","lora","lora_strength","turbo-vae"},
                "本次所选模型类型无效。")
        for k,v in model_overrides.items():
            if k=="lora_strength":
                require(isinstance(v,(int,float)) and 0<=v<=2,"加速 LoRA 强度超出范围。")
            else:
                require(isinstance(v,str) and Path(v).is_absolute() and Path(v).is_file() and
                        (v.endswith(".safetensors") or (k=="checkpoint" and v.endswith(".safetensors.index.json"))),
                        "所选权重无效，请重新选择本机文件。")
        cfg.update(model_overrides)
    require(cfg.get("schema") == 1, "本地配置版本不兼容")
    def resolve(value):
        return (home / os.path.expandvars(value)).resolve()
    model = resolve(cfg["checkpoint"])
    require(model.is_file(), f"主模型索引不存在 {model}")
    if model.name.endswith(".index.json"):
        for name in set(read(model)["weight_map"].values()):
            shard = model.parent / name
            require(shard.is_file() and shard.stat().st_size > 0, f"缺少主模型分片 {name}")
    manifest = home / "modelscope_plan.json"
    if manifest.exists() and model == home / "models/w4a8_sharded/model.safetensors.index.json":
        for item in read(manifest):
            f = home / "models" / item["dst"]
            require(f.is_file() and f.stat().st_size == item["size"], f"分片大小异常 {f.name}")
    options = ["--checkpoint", model.as_posix()]
    for key in ("text-encoder", "tokenizer", "video-vae", "turbo-vae", "audio-vae", "audio-latent-stats"):
        file = resolve(cfg[key])
        require(file.is_file(), f"找不到 {key} 文件 {file}")
        options.extend(["--" + key, file.as_posix()])
    options.extend(["--vram-budget", cfg["vram_budget"], "--ram-budget", cfg["ram_budget"]])
    if not without_lora and cfg.get("lora"):
        file = resolve(cfg["lora"])
        require(file.is_file(), f"找不到 LoRA {file}")
        options.extend(["--lora", file.as_posix() + ":" + str(float(cfg.get("lora_strength", 1))) + ":branch"])
    options.extend(["--spark", "on", "--spark-topk", "0.25", "--fps", "25",
                    "--steps", "6", "--pix-fmt", "yuv420p"])
    env = os.environ.copy()
    auto = read(home / "auto_deps.json") if (home / "auto_deps.json").is_file() else {}
    if auto:
        env.update(TELA_FFMPEG=auto["ffmpeg_exe"], TELA_FFPROBE=auto["ffprobe_exe"])
        env["PATH"] = os.pathsep.join([auto["cuda_bin"], auto["ffmpeg_bin"], env["PATH"]])
    elif cfg.get("cuda_bin"):
        cuda = resolve(cfg["cuda_bin"])
        require(cuda.is_dir(), f"CUDA 运行目录不存在 {cuda}")
        env["PATH"] = os.pathsep.join([str(cuda / "x64"), str(cuda), env["PATH"]])
    env.update(TELA_OFFLINE="1", TELA_CACHE=str(home / "cache"), NO_PROXY="127.0.0.1,localhost")
    return options, env


def command(home, folder, port, options):
    work = home / ("jobs" if port == PORT else "compat-test")
    return [str(folder / "tela.exe"), "serve", "--listen", f"127.0.0.1:{port}",
            "--work-dir", str(work), "--models", str(home / "models"),
            "--start-free", "--offline", "--no-preload-codecs", "--idle-unload-seconds", "45",
            "--max-queue", "2", "--job-ttl-s", "1800", *options]


class WarmingUp(RuntimeError):
    pass


def health(port, pid, exe):
    process = psutil.Process(pid)
    require(Path(process.exe()).samefile(exe), "端口进程不是指定的 TELA 程序。")
    require(any(c.laddr.ip == "127.0.0.1" and c.laddr.port == port and c.status == "LISTEN"
                for c in process.net_connections(kind="tcp")), f"{port} 端口不属于当前 TELA 实例。")
    data = request(port, "/health")
    if data.get("ready") is False:
        raise WarmingUp("TELA 尚未就绪")
    require(data.get("ok") and data.get("ready"), "TELA 状态异常")
    require(data.get("abi_version") in SUPPORTED_ABIS, "TELA ABI 变更，请先更新兼容适配层。")
    require(data.get("idle_unload_seconds") in (0, 45) and "vram_loaded" in data,
            "本机 TELA 释放策略或状态接口不一致")
    return data


def start(home, cmd, env, port):
    now = datetime.now().astimezone()
    (home / "logs").mkdir(exist_ok=True)
    Path(cmd[cmd.index("--work-dir") + 1]).mkdir(exist_ok=True)
    log = home / "logs" / (f"tela_{port}_" + now.strftime("%Y%m%d_%H%M%S_%f") + ".log")
    with log.open("xb") as out:
        proc = subprocess.Popen(cmd, cwd=home, env=env, creationflags=NO_WINDOW,
                                stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 65
        while time.monotonic() < deadline:
            require(proc.poll() is None, f"TELA 启动失败，请查看 {log}")
            if listening(port):
                try:
                    data = health(port, proc.pid, cmd[0])
                    require(data["idle_unload_seconds"] == int(cmd[cmd.index("--idle-unload-seconds") + 1]),
                            "TELA 未采用请求的自动卸载设置。")
                    return proc, data, dict(pid=proc.pid, log=str(log), params=cmd, started=now.isoformat())
                except (urllib.error.URLError, TimeoutError, WarmingUp):
                    pass
            time.sleep(0.3)
        raise RuntimeError(f"等待 TELA 就绪超时，请查看 {log}")
    except BaseException:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        raise


def free_vram_mib():
    """Query the same physical device used by the local CUDA launcher."""
    device = (os.environ.get("CUDA_VISIBLE_DEVICES") or "0").split(",")[0].strip()
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "-i", device, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            text=True, timeout=6, creationflags=NO_WINDOW, stderr=subprocess.DEVNULL)
        return max(0, int(output.strip()))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


# Local R2 W4A8 build with workspace auto-rebudget and a hard 4 GiB engine guard.
# Re-calibrate the workspace bound before opting another engine into increased residency.
_R2_FILES = {
    "tela.exe": "1b94f87f521d80ccd5f4ca318e5ea78f8f2c01a73db0b324f008a38f33fc53b9",
    "tela.dll": "c4a2e8e2ca119ca6a7c6eab01d969dea67634e2b080f8dc12f7285838f6f8834",
    "tela_w4a4.dll": "55f1283a9e2fc27781b9adab0cfb09df8a3c6a458b6c47dba435d96318dcc1bf",
}



# Release R2 with native SM86, SM89 and SM120 kernels. Pin all binaries together.
_RTX_FILES = {
    "tela.exe": "9a151a49f342df20c4f543dca318ab7295fd4cb77be42070e34be3e970263e94",
    "tela.dll": "37c35ba8785779dcd6edc2010823ec692ee14fefd8e101e0e35ed987fe6773a1",
    "tela_w4a4.dll": "9bc884edd11177576cbe4ddb5a6bedd45fd5eba9fb2a61eacd666831cdd85636"
}


def is_r2(record, folder=None):
    """Recognise the original SM120 R2 and the verified three-architecture R2 only."""
    files = record.get("sha256")
    if record.get("reference_format") != 2 or record.get("abi") != 5:
        return False
    if files != _R2_FILES and not (_RTX_FILES and files == _RTX_FILES):
        return False
    return folder is None or fingerprint(folder) == files


def task_budget(free_mib, rows):
    """Return only a residency budget. Never change the request to fit the GPU."""
    if type(rows) is not int or not 1 <= rows <= 262143 or free_mib is None:
        return None
    if free_mib < 26 * 1024:
        return "1gb"
    # R2 empirical working space = 120 KiB per estimated row + 2 GiB for
    # fixed overhead, plus 4 GiB engine reserve and 512 MiB of headroom.
    reserve_mib = (rows * 120 + 1023) // 1024 + 6656
    gib = (free_mib - reserve_mib) // 1024
    return f"{min(6, max(1, gib))}gb"


def high_budget(free_mib):
    # Retain 24 GiB for the sampler, codec workspace and CUDA overhead.
    return "2gb" if free_mib is None else f"{min(6, max(1, free_mib // 1024 - 24))}gb"


def idle_required(data):
    require(data.get("jobs_queued") == 0 and data.get("jobs_in_progress") == 0,
            "当前 TELA 有其他任务，请等候。")


def only_policy_changed(previous, desired):
    if not isinstance(previous, list) or len(previous) != len(desired):
        return False
    policy = {desired.index(key) + 1 for key in ("--vram-budget", "--idle-unload-seconds")
              if key in desired}
    changed = {i for i, (a, b) in enumerate(zip(previous, desired)) if a != b}
    return bool(changed) and changed <= policy


def lora_switch(previous, desired, without_lora, previously_disabled):
    """Allow only removing/reinstating the single configured LoRA on an idle owned process."""
    if without_lora == previously_disabled or not isinstance(previous, list):
        return False
    full, plain = (previous, desired) if without_lora else (desired, previous)
    if full.count("--lora") != 1 or "--lora" in plain:
        return False
    i = full.index("--lora")
    if i + 1 >= len(full) or not str(full[i + 1]).endswith(":branch"):
        return False
    stripped = full[:i] + full[i + 2:]
    return stripped == plain or only_policy_changed(stripped, plain)


def model_switch(previous,desired):
    """Only permit a managed service to swap model arguments after the normal ownership and idle checks."""
    def strip(cmd):
        if not isinstance(cmd,list):return None
        keep=[]
        i=0
        while i<len(cmd):
            if cmd[i] in ("--checkpoint","--text-encoder","--turbo-vae","--lora","--vram-budget","--idle-unload-seconds"):
                if i+1>=len(cmd):return None
                i+=2
            else:keep.append(cmd[i]);i+=1
        return keep
    a,b=strip(previous),strip(desired)
    return bool(a) and a==b


def ensure(home, record, vram_mode="auto", keep_loaded=False, task_rows=None, without_lora=False,model_overrides=None):
    require(vram_mode in {"auto", "low", "high"}, "不支持的显存档位。")
    folder = bin_dir(home, record["name"])
    if model_overrides:
        args,env=paths(home,without_lora=without_lora,model_overrides=model_overrides)
    else:
        args, env = paths(home, without_lora=True) if without_lora else paths(home)
    cmd = command(home, folder, PORT, args)
    idle_seconds = 0 if keep_loaded else 45
    cmd[cmd.index("--idle-unload-seconds") + 1] = str(idle_seconds)
    free_mib = free_vram_mib() if vram_mode != "low" else None
    budget_idx = cmd.index("--vram-budget") + 1 if "--vram-budget" in cmd else None
    plan = None
    if (vram_mode == "auto" and not keep_loaded and budget_idx is not None
            and cmd[budget_idx].lower() == "2gb" and is_r2(record)):
        plan = task_budget(free_mib, task_rows)
    if plan is not None:
        cmd[budget_idx] = plan
    elif budget_idx is not None and vram_mode != "auto":
        cmd[budget_idx] = "1gb" if vram_mode == "low" else high_budget(free_mib)
    elif budget_idx is not None and free_mib is not None and free_mib < 26 * 1024:
        # Only downshift the default. Preserve users' explicit custom budgets.
        if cmd[budget_idx].lower() == "2gb":
            cmd[budget_idx] = "1gb"
    path = home / "service.json"
    restart = False
    running = listening(PORT)
    if running:
        require(path.exists(), "8912 已被占用，找不到本机服务记录。")
        entry = read(path)
        pid = entry["pid"]
        process = psutil.Process(pid)
        data = health(PORT, pid, cmd[0])
        previous = entry["params"]
        require(process.cmdline() == previous, "服务进程与本机托管记录不一致，未切换。")
        idle_required(data)
        # Cached pages reduce reported free memory. Keep identical keep-loaded requests
        # on this server instead of restarting it in response to its own allocation.
        if (keep_loaded and data.get("vram_loaded") and entry.get("vram_mode") == vram_mode
                and data.get("idle_unload_seconds") == 0 and budget_idx is not None
                and only_policy_changed(previous, cmd)
                and entry.get("base_vram_budget") == args[args.index("--vram-budget") + 1]):
            cmd[budget_idx] = previous[budget_idx]
        if previous != cmd:
            require(only_policy_changed(previous, cmd)
                    or lora_switch(previous, cmd, without_lora, entry.get("without_lora", False))
                    or ((model_overrides or entry.get("task_models")) and model_switch(previous,cmd)),
                    "已运行的服务与当前配置不一致，请在空闲时停止旧服务再运行。")
            restart = True
        action = "reused"
    if not running or restart:
        require("sha256" in record, "未找到可信引擎记录，请核查来源后用 activate runtime 手动验证。")
        require(fingerprint(folder) == record["sha256"], "运行库有变动，请先进行版本兼容检查。")
        if restart:
            # The calling ComfyUI job is active. Only the managed TELA queue must be idle.
            require(process.is_running() and read(path) == entry and process.cmdline() == previous,
                    "托管记录或进程已变化，未切换。")
            latest = health(PORT, pid, cmd[0])
            require(latest.get("idle_unload_seconds") == int(previous[previous.index("--idle-unload-seconds") + 1]),
                    "服务释放设置与托管记录不一致，未切换。")
            idle_required(latest)
            process.terminate()
            process.wait(timeout=12)
            require(not listening(PORT), "旧服务端口仍被占用，请稍后重试。")
        proc, data, entry = start(home, cmd, env, PORT)
        entry.update(vram_mode=vram_mode, without_lora=without_lora, task_models=bool(model_overrides),
                     base_vram_budget=args[args.index("--vram-budget")+1] if budget_idx is not None else None)
        try:
            write(path, entry)
        except BaseException:
            proc.terminate()
            proc.wait(timeout=10)
            raise
        pid, action = proc.pid, "started"
    idle_required(data)
    require(data.get("idle_unload_seconds", idle_seconds) == idle_seconds, "服务释放设置与请求不一致。")
    return dict(protocol=1, ready=True, action=action, pid=pid, url=url(PORT),
                version=data["version"], abi=data["abi_version"], runtime=record["name"],
                vram_mode=vram_mode, vram_budget=cmd[budget_idx] if budget_idx is not None else None,
                idle_unload_seconds=idle_seconds, auto_release=not keep_loaded, restarted=restart,
                free_vram_mib=free_mib, task_plan=bool(plan), task_rows=task_rows,
                lora_loaded="--lora" in cmd)


def probe(home, name):
    """Test a separately installed, trusted local build without generating a clip."""
    folder = bin_dir(home, name)
    args, env = paths(home)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc, data, entry = start(home, command(home, folder, port, args), env, port)
    try:
        require(data.get("renders") == 0 and not data["vram_loaded"], "候选版本未按需加载")
        try:
            # This invalid value must be rejected during MAGI-2 parameter validation.
            request(port, "/v1/videos", dict(prompt="compatibility check", frames=250,
                             size="768x432", steps=6, audio="generate", spark="on", **{"spark-topk": 1.2}))
        except urllib.error.HTTPError as e:
            message = e.read().decode("utf8", "replace")
            require(e.code == 400 and "magi2: spark-topk" in message, "候选版未通过 MAGI-2 接口检查 " + message[:240])
        else:
            raise RuntimeError("候选版本未按预期拒绝无效的 Spark 参数，暂不切换。")
        # Do not infer support from the version string. A bad digest must be
        # rejected by the V2 parser. The bad top-k also prevents older engines
        # that ignore extra options from ever starting a render.
        reference_format = 0
        try:
            request(port, "/v1/videos", dict(prompt="compatibility check", frames=250,
                             size="768x432", steps=6, audio="generate", spark="on",
                             options=["reference-id=invalid"], **{"spark-topk": 1.2}))
        except urllib.error.HTTPError as e:
            message = e.read().decode("utf8", "replace")
            require(e.code == 400, "候选版本未通过参考接口检查 " + message[:240])
            if "magi2: expected one lowercase SHA-256 reference-id" in message:
                reference_format = 2
        else:
            raise RuntimeError("参考接口未按预期拒绝不完整的条件，暂不切换。")
        request(port, "/free", {})
        after = health(port, proc.pid, entry["params"][0])
        require(not after["vram_loaded"] and after.get("renders") == 0, "候选版显存释放检查失败")
        return dict(name=name, version=data["version"], abi=data["abi_version"], sha256=fingerprint(folder),
                    reference_format=reference_format)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("DAPAO_TELA_MAGI2_HOME",
                        str(Path(__file__).resolve().parents[3] / "MAGI2_Tela_Lab"))))
    parser.add_argument("command", choices=["prepare", "ensure", "check", "activate", "rollback", "stop"])
    parser.add_argument("version", nargs="?")
    parser.add_argument("--models-root", type=Path, action="append", default=[])
    parser.add_argument("--comfy-port", type=int, default=8188)
    parser.add_argument("--vram-mode", choices=("auto", "low", "high"), default="auto")
    parser.add_argument("--keep-loaded", action="store_true")
    parser.add_argument("--without-lora", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--task-rows", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--task-models",default=None,help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.command in ("prepare", "ensure"):
        args.home.mkdir(parents=True, exist_ok=True)
    home = args.home.resolve(strict=True)
    with lock(home):
        if args.command in ("prepare", "ensure"):
            from install import bootstrap
            bootstrap(home, offline=os.environ.get("DAPAO_TELA_OFFLINE") == "1",
                      comfy_port=args.comfy_port, roots=args.models_root)
            if not (home / "dapao-tela.json").exists():
                from model_setup import prepare_models
                deps = read(home / "auto_deps.json")
                roots = args.models_root or [home.parent / "ComfyUI/models"]
                prepare_models(home, roots, deps["cuda_bin"], args.comfy_port)
        index = home / "active_runtime.json"
        state = read(index) if index.exists() else {"active": {"name": "runtime"}}
        current = state["active"]
        if args.command == "prepare":
            require(is_r2(current, bin_dir(home, current["name"])), "请安装完整的 R2 多架构节点包。")
            result = dict(protocol=1, prepared=True, version=current["name"])
        elif args.command == "ensure":
            hints = {"task_rows": args.task_rows} if args.task_rows is not None else {}
            if args.without_lora:
                hints["without_lora"] = True
            if args.task_models:hints["model_overrides"]=json.loads(args.task_models)
            result = ensure(home, current, vram_mode=args.vram_mode, keep_loaded=args.keep_loaded, **hints)
        elif args.command == "stop":
            require(listening(PORT), "TELA 未运行。")
            pid = read(home / "service.json")["pid"]
            data = health(PORT, pid, bin_dir(home, current["name"]) / "tela.exe")
            require(not data["jobs_queued"] and not data["jobs_in_progress"], "TELA 有任务，未停止。")
            try:
                comfy_port = int(read(home / "dapao-tela.json").get("comfy_port", 8188))
                require(0 < comfy_port < 65536, "请检查配置中 comfy_port 端口。")
                queue = request(comfy_port, "/queue")
                require(not queue["queue_running"] and not queue["queue_pending"], "ComfyUI 有任务，未停止。")
            except urllib.error.URLError as e:
                if not isinstance(e.reason, ConnectionRefusedError):
                    raise
            proc = psutil.Process(pid)
            require(proc.cmdline() == read(home / "service.json")["params"], "服务进程已变化。")
            latest = health(PORT, pid, bin_dir(home, current["name"]) / "tela.exe")
            require(not latest["jobs_queued"] and not latest["jobs_in_progress"], "有新任务，未停止。")
            proc.terminate()
            proc.wait(timeout=12)
            result = dict(stopped=pid)
        else:
            if args.command != "check":
                require(not listening(PORT), "请先在空闲时关闭本机 TELA 再切换版本。")
            if args.command == "rollback":
                require("previous" in state, "没有可回退的旧版本。")
                name = state["previous"]["name"]
                require(fingerprint(bin_dir(home, name)) == state["previous"].get("sha256"),
                        "旧版文件校验不匹配，停止回退。")
            else:
                name = args.version or current["name"]
            result = probe(home, name)
            if args.command != "check":
                if args.command == "rollback" and "sha256" in state["previous"]:
                    require(result["sha256"] == state["previous"]["sha256"], "旧版本文件已更改，停止回退。")
                if name != current["name"] and "sha256" not in current:
                    current["sha256"] = fingerprint(bin_dir(home, current["name"]))
                previous = current if name != current["name"] else state.get("previous")
                write(index, {"active": result, **({"previous": previous} if previous else {})})
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"dapao-TELA: {exc}", file=sys.stderr)
        sys.exit(1)
