"""Local server adapter only. The upstream nodes still render and free VRAM."""
from pathlib import Path
import json
import logging
import os
import subprocess
import sys
import threading

_lock = threading.Lock()
_log = logging.getLogger("dapao-TELA")


def _service_dir():
    import folder_paths
    default = Path(folder_paths.base_path).resolve().parent / "MAGI2_Tela_Lab"
    return Path(os.environ.get("DAPAO_TELA_MAGI2_HOME", str(default))).resolve()


def _check_upstream():
    from nodes import NODE_CLASS_MAPPINGS
    for node_type, required in (
        ("TelaVideoRender", ("server", "ref_image", "advanced")),
        ("TelaFreeVRAM", ("server", "trigger")),
    ):
        node = NODE_CLASS_MAPPINGS.get(node_type)
        if node is None:
            raise RuntimeError(f"缺少 TELA 官方节点 {node_type}，请检查 ComfyUI-Tela-Official。")
        schema = node.INPUT_TYPES()
        inputs = {**schema.get("required", {}), **schema.get("optional", {})}
        if not all(k in inputs for k in required) or inputs["server"][0] != "TELA_SERVER":
            raise RuntimeError(f"{node_type} 的接口已更新，请适配 dapao-TELA 的服务连接后再运行。")
    if NODE_CLASS_MAPPINGS["TelaVideoRender"].RETURN_TYPES[0] != "STRING":
        raise RuntimeError("官方视频节点已改变视频路径输出，请检查显存释放连线。")


def _model_roots():
    import folder_paths
    roots = [Path(folder_paths.models_dir)]
    for category in ("diffusion_models", "text_encoders", "loras", "vae"):
        try:
            for raw in folder_paths.get_folder_paths(category):
                roots.extend([Path(raw), Path(raw).parent])
        except KeyError:
            pass
    return list(dict.fromkeys(str(p.resolve()) for p in roots if p.is_dir()))


def _ensure():
    root = _service_dir()
    bridge = Path(__file__).with_name("runtime_manager.py")
    from comfy.cli_args import args
    cmd = [sys.executable, "-s", "-X", "utf8", str(bridge), "--home", str(root),
           "ensure", "--comfy-port", str(args.port)]
    if not (root / "dapao-tela.json").exists():
        for directory in _model_roots():
            cmd.extend(["--models-root", directory])
    if not (root / "runtime/bin/tela.exe").is_file():
        _log.info("[dapao-TELA] 首次运行正在准备固定版本的本机环境，不下载模型。")
    # Keep the launcher, CUDA search paths and process working directory isolated.
    try:
        r = subprocess.run(cmd, cwd=bridge.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=2400)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"等待 TELA 服务超时，请查看 {root / 'logs'}。") from exc
    if r.returncode:
        raise RuntimeError(f"MAGI-2 TELA 启动检查失败\n{r.stdout[-3500:]}")
    status = json.loads(r.stdout.strip().splitlines()[-1])
    if status.get("protocol") != 1 or status.get("url") != "http://127.0.0.1:8912" or not status.get("ready"):
        raise RuntimeError("本地 TELA 服务返回了不兼容的管理接口。")
    return status


class DapaoTelaMagi2AutoStart:
    CATEGORY = "dapao-TELA"
    DESCRIPTION = ("仅在执行这条分支时启动或复用本机 MAGI-2。将 server 同时接到作者的视频和释放节点，"
                   "将视频路径接到释放节点的 trigger。空闲 45 秒兜底卸载，不联网查更新。")
    RETURN_TYPES = ("TELA_SERVER",)
    RETURN_NAMES = ("server",)
    FUNCTION = "start"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    @classmethod
    def IS_CHANGED(cls):
        # Never start a service during graph inspection or skip a later cold run.
        return float("nan")

    def start(self):
        _check_upstream()
        with _lock:
            state = _ensure()
        _log.info("[dapao-TELA] MAGI-2 %s PID=%s %s ABI=%s version=%s",
                  state["action"], state["pid"], state["url"], state["abi"], state["version"])
        return ({"server_url": state["url"], "model": "", "api_key": ""},)
