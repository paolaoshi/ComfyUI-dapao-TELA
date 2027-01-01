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
_VRAM_MODES = {"自动": "auto", "低显存": "low", "高显存": "high"}


def _service_dir():
    import folder_paths
    default = Path(folder_paths.base_path).resolve().parent / "MAGI2_Tela_Lab"
    return Path(os.environ.get("DAPAO_TELA_MAGI2_HOME", str(default))).resolve()


def _acceleration_tip():
    """Read only the configured filename and strength. Never start or load TELA here."""
    try:
        home = _service_dir()
        cfg = json.loads((home / "dapao-tela.json").read_bytes())
        if not cfg.get("lora"):
            return "尚未配置加速 LoRA。请先安装加速模型或关闭此项。"
        path = home / os.path.expandvars(cfg["lora"])
        strength = float(cfg.get("lora_strength", 1))
        if not path.is_file():
            return f"未找到 {path.name}。请安装加速模型或关闭此项。"
    except (OSError, AttributeError, ValueError, ImportError, TypeError):
        return "未读取到加速模型配置。请先检查 TELA 运行环境。"
    tip = f"{path.name} · 强度 {strength}。"
    if "dmd2_v3_4-6step" in path.name.lower():
        tip += "DMD2 V3 建议 6 步，细节可试 8 步。快速动作使用 4 步易重影。"
    elif "dmd2_v4_4-6step" in path.name.lower():
        tip += "DMD2 V4 为实验版，建议 6 步。画面偏暗可换 V3。"
    return tip + "只影响主模型生成。切换时会在空闲后重新加载服务。"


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


def _prepare_studio(root):
    """Run the same installer for CLI drafts and HTTP renders, before encoding."""
    here = Path(__file__).resolve().parent
    if not (here / "studio_bundle/r2-rtx").is_dir():
        manifest = here / "studio_bundle/runtime.sha256.json"
        if not manifest.is_file() or not any(k.startswith("r2-rtx/") for k in json.loads(manifest.read_bytes())):
            return
    from comfy.cli_args import args
    cmd = [sys.executable, "-s", "-B", "-X", "utf8", str(here / "runtime_manager.py"),
           "--home", str(root), "prepare", "--comfy-port", str(args.port)]
    if not (root / "dapao-tela.json").is_file():
        for directory in _model_roots():
            cmd.extend(["--models-root", directory])
    result = subprocess.run(cmd, cwd=here, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), timeout=2400)
    if result.returncode or not result.stdout.strip():
        raise RuntimeError("TELA 多架构环境检查失败。"+result.stdout[-1500:])
    if not json.loads(result.stdout.strip().splitlines()[-1]).get("prepared"):
        raise RuntimeError("TELA 环境尚未准备完成。")


def _ensure(vram_mode="自动", auto_release=True, task_rows=None, use_lora=True,model_overrides=None):
    if not isinstance(use_lora, bool):
        raise ValueError("LoRA 请选择开启或关闭。")
    if vram_mode not in _VRAM_MODES or not isinstance(auto_release, bool):
        raise ValueError("显存模式请选择自动、低显存或高显存，自动释放显存请使用开关。")
    root = _service_dir()
    bridge = Path(__file__).with_name("runtime_manager.py")
    from comfy.cli_args import args
    cmd = [sys.executable, "-s", "-X", "utf8", str(bridge), "--home", str(root),
           "ensure", "--comfy-port", str(args.port), "--vram-mode", _VRAM_MODES[vram_mode]]
    if model_overrides:
        cmd.extend(["--task-models",json.dumps(model_overrides,ensure_ascii=False)])
    if not use_lora:
        cmd.append("--without-lora")
    if task_rows is not None:
        cmd.extend(["--task-rows", str(task_rows)])
    if not auto_release:
        cmd.append("--keep-loaded")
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
    DESCRIPTION = ("仅执行本分支时启动或复用 MAGI-2。server 接视频节点，释放控制接作者释放节点的 server，"
                   "视频路径接释放节点的 trigger。关闭自动释放后保留可复用缓存，可能影响其他显存任务。")
    RETURN_TYPES = ("TELA_SERVER", "TELA_SERVER")
    RETURN_NAMES = ("server", "释放控制")
    FUNCTION = "start"

    @classmethod
    def INPUT_TYPES(cls):
        if __package__:
            from .refinement import STAGES, PRESETS
        else:
            from refinement import STAGES, PRESETS
        return {"required": {}, "hidden": {"graph_prompt":"PROMPT", "node_id":"UNIQUE_ID"}, "optional": {
            "vram_mode": (list(_VRAM_MODES), {
                "default": "自动", "display_name": "显存模式",
                "tooltip": "自动根据已验证引擎、画面、时长、帧率、参考素材及空闲显存分配权重预算。明细看实际素材输出。低显存和高显存保留手动策略。",
            }),
            "auto_release": ("BOOLEAN", {
                "default": True, "display_name": "自动释放显存", "label_on": "开启", "label_off": "关闭",
                "tooltip": "将释放控制接到 TelaFreeVRAM 的 server。开启时出片后释放，关闭时跳过释放。引擎解码前仍会回收采样临时显存。",
            }),
            "use_lora": ("BOOLEAN", {
                "default": True, "display_name": "加速 LoRA", "label_on": "开启", "label_off": "关闭",
                "tooltip": _acceleration_tip(),
            }),
            "phase": (STAGES, {"default":STAGES[0],"display_name":"视频任务",
                "tooltip":"一次生成完整视频，选「不分段」和「直接出片」。只有选「分段生成」才设置每段时长。"}),
            "draft_preset": (PRESETS, {"default":PRESETS[0],"display_name":"精修目标",
                "tooltip":"只在生成底片时生效。横版用 896×512，竖版用 512×896。两阶段以 12.5 fps 采样、25 fps 精修，进程用后释放。720P 精修易拖影，已停用。"}),
            "segment_seconds": ("INT",{"display_name":"每段时长（秒）","default":5,"min":2,"max":10,"step":1,
                "tooltip":"#21 设总秒数和实际尺寸。每段目标 5 秒时，15 秒自动分成三段。分镜优先会微调边界。失败后保持参数与固定种子重试。"}),
            "seam_frames": ("INT",{"display_name":"接缝两侧帧数","default":4,"min":0,"max":12,"step":1,
                "tooltip":"每处提前保留前后余帧，按画面变化选择切点。0 只去重。调整接缝时只能用已保留的帧。"}),
            "prefer_shots": ("BOOLEAN",{"display_name":"按分镜切分","default":True,
                "label_on":"分镜优先","label_off":"固定时长",
                "tooltip":"有参考图和连续编号分镜时，尽量在分镜之间切段。新镜头从参考图独立生成，避免用上一镜的近脸反复编码。一镜到底、无图或无分镜时保持首帧续拍。"}),
        }}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # Never start a service during graph inspection or skip a later cold run.
        return float("nan")

    def start(self, vram_mode="自动", auto_release=True, graph_prompt=None, node_id=None, use_lora=True,
              phase="直接出片 · 原流程",draft_preset="跟随素材节点尺寸",segment_seconds=5,seam_frames=4,prefer_shots=True):
        if phase!="直接出片 · 原流程":
            from .refinement import make_stage
            from comfy_execution.graph import ExecutionBlocker
            plan=make_stage(graph_prompt,node_id,phase,draft_preset,vram_mode,use_lora)
            if plan["phase"] in ("segments","rejoin"):
                from .seams import radius
                plan["seam_frames"]=radius(seam_frames)
            if plan["phase"]=="segments":
                plan["segment_seconds"]=segment_seconds
                if prefer_shots:plan["prefer_shots"]=True
            # A separate CLI run owns its GPU allocation. Never wake or release a different server.
            return {"server_url":"http://127.0.0.1:8912","dapao_stage":plan},ExecutionBlocker(None)
        if not auto_release and graph_prompt and node_id is not None:
            for node in graph_prompt.values():
                owner = node.get("inputs", {}).get("server")
                if (node.get("class_type") == "TelaFreeVRAM" and isinstance(owner, (list, tuple))
                        and len(owner) == 2 and str(owner[0]) == str(node_id) and owner[1] == 0):
                    raise ValueError("这是旧版接线。请把 TelaFreeVRAM 的 server 改接本节点第二个输出「释放控制」，再关闭自动释放。")
        _check_upstream()
        rows = None
        if vram_mode == "自动" and auto_release and graph_prompt and node_id is not None:
            from .media import estimate_task_rows
            rows = estimate_task_rows(graph_prompt, node_id)
        options = {"task_rows": rows} if rows is not None else {}
        if use_lora is not True:
            options["use_lora"] = use_lora
        with _lock:
            state = _ensure(vram_mode, auto_release, **options)
        _log.info("[dapao-TELA] MAGI-2 %s PID=%s %s ABI=%s version=%s vram_mode=%s auto_release=%s budget=%s idle_s=%s",
                  state["action"], state["pid"], state["url"], state["abi"], state["version"],
                  vram_mode, auto_release, state.get("vram_budget"), state.get("idle_unload_seconds"))
        server = {"server_url": state["url"], "model": "", "api_key": ""}
        if vram_mode == "自动" and state.get("vram_budget"):
            source = "按任务" if state.get("task_plan") else "沿用配置"
            budget = state["vram_budget"]
            server["dapao_vram"] = f"自动显存 · {source} · 常驻权重预算 {budget}（非显存峰值）"
            _log.info("[dapao-TELA] %s · 预估行数=%s · 启动前空闲 MiB=%s",
                      server["dapao_vram"], rows, state.get("free_vram_mib"))
        if "lora_loaded" in state:
            note = "LoRA 已启用" if state["lora_loaded"] else ("LoRA 已停用" if not use_lora else "未配置 LoRA")
            server["dapao_vram"] = (server.get("dapao_vram", "") + " · " + note).lstrip(" ·")
            _log.info("[dapao-TELA] %s", note)
        if not auto_release:
            from comfy_execution.graph import ExecutionBlocker
            return server, ExecutionBlocker(None)
        return server, server
