"""Prepare local input files for MAGI-2. Inference stays in the installed MAGI-2 nodes."""
import json
import math
import ntpath
import re
import subprocess
import sys
from pathlib import Path, PureWindowsPath


MODES = ["文生视频", "首帧图生", "多模态参考", "首帧＋多模态"]
TRACKS = ["生成声音", "锁定整轨", "前段原声＋续声"]
USE_FIRST = (MODES[1], MODES[3])
USE_REFS = (MODES[2], MODES[3])
SLOTS = {"image": "figure", "video": "video", "audio": "audio"}
LIMITS = {"image": 50, "video": 10, "audio": 10}
LABELS = {"image": "图片", "video": "视频", "audio": "独立音频"}
TEMP_NAMES = {"image": r"img_[a-f0-9]{16}\.png", "video": r"vid_[a-f0-9]{16}\.mp4",
              "audio": r"aud_[a-f0-9]{16}\.wav"}
IMAGES = {".png", ".jpeg", ".jpg", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".avif"}
VIDEOS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".flv", ".mpeg", ".mpg", ".ts", ".m2ts"}
AUDIOS = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aif", ".aiff", ".mka"}
# Only self-contained media containers. No playlists, concat scripts or network protocols.
DEMUXERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,flv,mpeg,mpegts,wav,flac,mp3,aac,ogg,asf,aiff"


def _local_file(name, kind, label, extra=False):
    """UI assets are relative to input. Native reference nodes emit absolute paths."""
    import folder_paths
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{label}还没有选择文件。")
    name = name.strip().removesuffix(" [input]")
    root = Path(folder_paths.get_input_directory()).resolve()
    invalid = ValueError(f"{label}只能选择 ComfyUI 的 input 目录内的本地文件。")
    if any(ord(c) < 32 for c in name) or (name.startswith(("/", "\\")) and (not extra or sys.platform == "win32")):
        raise invalid
    if name.startswith(("//", "\\\\")) or name.endswith(("[output]", "[temp]")):
        raise invalid
    path = Path(name.replace("\\", "/"))
    if extra and path.is_absolute():
        if not path.is_relative_to(root):
            root = Path(folder_paths.get_temp_directory()).absolute() / "magi2_refs"
            if path.parent != root or not re.fullmatch(TEMP_NAMES[kind], path.name) or root.resolve() != root:
                raise invalid
        path = path.relative_to(root)
    elif PureWindowsPath(name).anchor or path.is_absolute():
        raise invalid
    if not path.parts:
        raise invalid
    full = root
    for part in path.parts:
        reserved = ntpath.isreserved(part) if hasattr(ntpath, "isreserved") else PureWindowsPath(part).is_reserved()
        if part == ".." or ":" in part or part.endswith((" ", ".")) or reserved:
            raise invalid
        full = full / part
        if full.is_symlink() or getattr(full, "is_junction", lambda: False)():
            raise invalid
    if not full.resolve().is_relative_to(root):
        raise invalid
    allowed = {"image": IMAGES, "video": VIDEOS, "audio": AUDIOS | VIDEOS}[kind]
    if full.suffix.lower() not in allowed:
        raise ValueError(f"{label}的文件类型不支持，请重新选择。")
    if not full.is_file():
        raise ValueError(f"{label}找不到「{full.name}」，请重新上传或关闭此项。")
    return full


def _read_assets(raw):
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError) as exc:
        raise ValueError("素材列表格式有误，请在工作台重新选择素材。") from exc
    if not isinstance(data, dict) or data.get("version", 1) != 1:
        raise ValueError("素材列表版本不兼容，请更新后重试。")
    return data


def _selected(mode, track, assets, override_first, override_guide, extra_refs):
    """Return first, guide and ordered (kind, file, optional soundtrack) tuples."""
    if mode not in MODES or track not in TRACKS:
        raise ValueError("请选择有效的生成模式和声音方式。")
    first = guide = None
    groups = []
    need_first = mode in USE_FIRST and not override_first
    need_guide = track != TRACKS[0] and not override_guide
    data = _read_assets(assets) if need_first or need_guide or mode in USE_REFS else {}
    if need_first:
        first = _local_file(data.get("first"), "image", "首帧")
    if need_guide:
        guide = _local_file(data.get("guide"), "audio", "引导音轨")
    if mode not in USE_REFS:
        return first, guide, groups

    items = data.get("items", [])
    if not isinstance(items, list):
        raise ValueError("参考素材应为有序列表。")
    for idx, item in enumerate(items, 1):
        label = f"参考素材 {idx}"
        if not isinstance(item, dict) or not isinstance(item.get("enabled", True), bool):
            raise ValueError(f"{label}的启用状态无效。")
        if not item.get("enabled", True):
            continue
        kind = item.get("kind")
        if not isinstance(kind, str) or kind not in SLOTS:
            raise ValueError(f"{label}请选择图片、视频或音频。")
        source = _local_file(item.get("file"), kind, label)
        dub = None
        if kind == "video":
            sound = item.get("sound", "mute")
            if sound == "original":
                dub = source
            elif sound == "replace":
                dub = _local_file(item.get("dub"), "audio", f"{label}的替换音轨")
            elif sound != "mute":
                raise ValueError(f"{label}的声音方式无效。")
        groups.append((kind, source, dub))

    if extra_refs is not None:
        extras = extra_refs.get("groups") if isinstance(extra_refs, dict) else None
        if not isinstance(extras, list):
            raise ValueError("外接参考素材需要 MAGI-2 原生参考节点输出。")
        for idx, group in enumerate(extras, 1):
            label = f"外接参考 {idx}"
            if not isinstance(group, dict) or set(group) not in (
                {"image_path"}, {"video_path"}, {"audio_path"}, {"video_path", "audio_path"}
            ):
                raise ValueError(f"{label}的素材分组无效。")
            kind = next(k for k in SLOTS if k + "_path" in group)
            source = _local_file(group[kind + "_path"], kind, label, extra=True)
            dub = None
            if kind == "video" and "audio_path" in group:
                dub = source if group["audio_path"] == group["video_path"] else _local_file(
                    group["audio_path"], "audio", label + "的配音", extra=True)
            groups.append((kind, source, dub))

    if not groups:
        raise ValueError("多模态参考至少要启用一项图片、视频或音频。只用首帧请切换到「首帧图生」。")
    for kind, limit in LIMITS.items():
        if sum(k == kind for k, _, _ in groups) > limit:
            raise ValueError(f"参考{LABELS[kind]}最多允许 {limit} 项。")
    return first, guide, groups


def _check_image(path):
    from PIL import Image
    try:
        with Image.open(path, formats=["PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF", "AVIF"]) as image:
            image.verify()
    except Exception as exc:
        raise ValueError(f"图片「{path.name}」无法读取，请换成有效的 PNG 或 JPG。") from exc


def _probe(path):
    """Match upstream's use of container duration without decoding video frames."""
    import av
    try:
        with path.open("rb") as handle, av.open(handle, options={
            "format_whitelist": DEMUXERS, "protocol_whitelist": "file",
            "enable_drefs": "0", "use_absolute_path": "0",
        }) as media:
            duration = media.duration / av.time_base if media.duration is not None else None
            if duration is None:
                duration = max((float(s.duration * s.time_base) for s in media.streams
                                if s.duration and s.time_base), default=0.0)
            video = any(not (s.disposition.attached_pic & s.disposition) for s in media.streams.video)
            channels = media.streams.audio[0].codec_context.channels if media.streams.audio else 0
            return duration, video, channels
    except Exception as exc:
        raise ValueError(f"无法识别「{path.name}」，请使用有效的本地视频或音频文件。") from exc


def _references(groups):
    spec, lines, probes = [], [], {}
    counts = dict.fromkeys(SLOTS, 0)
    totals = {"video": 0.0, "audio": 0.0}
    for index, (kind, path, dub) in enumerate(groups, 1):
        counts[kind] += 1
        name = f"ref_{index} / {SLOTS[kind]}_{counts[kind]}"
        group = {kind + "_path": str(path)}
        note = ""
        if kind == "image":
            _check_image(path)
        else:
            if path not in probes:
                probes[path] = _probe(path)
            duration, video, channels = probes[path]
            if kind == "video" and not video:
                raise ValueError(f"{name}「{path.name}」没有视频画面。")
            if kind == "audio" and not channels:
                raise ValueError(f"{name}「{path.name}」没有音轨。")
            if not 1.9 <= duration <= 30.1:
                raise ValueError(f"{name} 时长 {duration:.2f} 秒，每段参考{LABELS[kind]}需 2 到 30 秒。")
            totals[kind] += duration
            if totals[kind] > 60 + 0.1 * counts[kind]:
                raise ValueError(f"参考{LABELS[kind]}总时长不能超过 60 秒。")
            note = f"  {duration:.2f} 秒"
            if kind == "video":
                if dub is None:
                    note += " · 静音参考"
                else:
                    if dub not in probes:
                        probes[dub] = _probe(dub)
                    if dub == path and not probes[dub][2]:
                        note += " · 无音轨，按静音视频参考"
                    else:
                        if not probes[dub][2]:
                            raise ValueError(f"{name}「{dub.name}」没有音轨，请改用静音参考或替换音轨。")
                        group["audio_path"] = str(dub)
                        note += " · 原声参考" if dub == path else f" · 配音 {dub.name}（最多 30 秒）"
        lines.append(f"{name}  {path.name}{note}")
        spec.append(group)
    return ({"groups": spec} if spec else None), lines


def _first_frame(path):
    import folder_paths
    from nodes import LoadImage
    _check_image(path)
    relative = path.relative_to(Path(folder_paths.get_input_directory()).resolve()).as_posix()
    try:
        return LoadImage().load_image(relative)[0][:1]
    except Exception as exc:
        raise ValueError(f"首帧「{path.name}」无法加载，请检查格式。") from exc


def _guide_wave(path, override):
    """Decode only the first soundtrack. Match video timestamps and avoid a torchaudio dependency."""
    import numpy as np
    import torch
    from .magi2 import _service_dir
    deps = _service_dir() / "auto_deps.json"
    ffmpeg = json.loads(deps.read_bytes()).get("ffmpeg_exe") if deps.is_file() else None
    if not ffmpeg or not Path(ffmpeg).is_file():
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-threads", "1"]
    stdin = None
    if override is None:
        _, video, channels = _probe(path)
        if not channels:
            raise ValueError(f"引导文件「{path.name}」没有音轨，请更换文件。")
        cmd.extend(["-protocol_whitelist", "file", "-format_whitelist", DEMUXERS, "-i", str(path)])
        if video:
            cmd.extend(["-af", "aresample=async=1:first_pts=0"])
    else:
        wave, rate = override["waveform"], int(override["sample_rate"])
        if wave.ndim == 3:
            wave = wave[0]
        if wave.ndim != 2 or wave.shape[0] < 1 or rate <= 0:
            raise ValueError("外接音频需要有效的声道和采样率。")
        wave = wave[:2, :31 * rate].detach().float().cpu()
        channels = wave.shape[0]
        cmd.extend(["-f", "f32le", "-ar", str(rate), "-ac", str(channels), "-i", "pipe:0"])
        stdin = wave.t().contiguous().numpy().tobytes()
    cmd.extend(["-t", "31", "-map", "0:a:0", "-vn", "-ac", "1" if channels == 1 else "2",
                "-ar", "44100", "-f", "f32le", "pipe:1"])
    try:
        raw = subprocess.run(cmd, input=stdin, check=True, capture_output=True, timeout=90,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("引导音轨无法解码，请更换为可播放的 WAV 或带声视频。") from exc
    samples = np.frombuffer(raw, dtype="<f4").reshape(-1, min(channels, 2)).T
    if samples.shape[-1] < 1024 or not np.isfinite(samples).all():
        raise ValueError("引导音轨无效或过短，至少需要 1024 个有效采样点。")
    wave = torch.from_numpy(samples.copy())
    return wave.repeat(2, 1) if channels == 1 else wave


def _audio_length(seconds, fps):
    """Match MAGI-2 latent_lengths, the 25 fps tail frame and the EAR 1024-sample hop."""
    seconds, fps = float(seconds), float(fps)
    if not 0 < seconds <= 30 or fps not in (12.5, 25.0):
        raise ValueError("引导音轨需要大于 0 且不超过 30 秒的视频，帧率为 12.5 或 25。")
    tail = int(fps == 25)
    frames = 1 + tail + 4 * max(0, math.ceil((seconds * fps - 1 - tail - 1e-6) / 4))
    samples = round(frames * 44100 / fps)
    return samples, (samples + 1023) // 1024 * 1024


def _guide(path, override, track, seconds, fps):
    import torch
    samples, padded = _audio_length(seconds, fps)
    wave = _guide_wave(path, override)
    size = wave.shape[-1]
    label = path.name if path else "外接音频"
    if track == TRACKS[1]:
        held = min(size, samples)
        wave = torch.nn.functional.pad(wave[:, :held], (0, padded - held))
        action = "尾部补静音" if size < samples else ("裁至成片" if size > samples else "覆盖成片")
    else:
        held = min(size // 1024 * 1024, padded)
        wave = wave[:, :held].contiguous()
        action = "余下由模型续声" if held < samples else "已覆盖成片，没有续声空间"
    return {"waveform": wave.unsqueeze(0), "sample_rate": 44100}, (
        f"{track}  {label} · {held / 44100:.3f} 秒 · {action}")

class DapaoTelaMagi2Media:
    CATEGORY = "dapao-TELA"
    FUNCTION = "route"
    RETURN_TYPES = ("IMAGE", "TELA_OPTS", "STRING", "STRING", "INT", "STRING")
    RETURN_NAMES = ("首帧", "高级选项", "提示词", "尺寸", "帧数", "实际素材")
    DESCRIPTION = "文生与首帧可直接用 TELA。多模态及锁定音轨需要兼容引擎与作者 MAGI-2 编码节点。只读取当前模式启用的素材。"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "mode": (MODES, {"default": MODES[0], "display_name": "生成模式"}),
            "track": (TRACKS, {"default": TRACKS[0], "display_name": "声音方式"}),
            "assets": ("STRING", {"default": "{}", "multiline": True, "dynamicPrompts": False, "display_name":"素材清单"}),
            "prompt": ("STRING", {"default": "", "multiline": True, "dynamicPrompts":False, "display_name":"提示词"}),
            "width": ("INT", {"default": 768, "min": 128, "max": 2048, "step": 16, "display_name": "宽度"}),
            "height": ("INT", {"default": 432, "min": 128, "max": 2048, "step": 16, "display_name":"高度"}),
            "seconds": ("FLOAT", {"default": 10.0, "min": 1.0, "max":30.0, "step":0.5, "display_name":"秒数"}),
            "fps": ([25.0, 12.5], {"default":25.0, "display_name":"帧率"}),
        }, "optional":{
            "advanced": ("TELA_OPTS",),
            "server": ("TELA_SERVER", {"tooltip":"接 #18 的 server。等待本机引擎就绪后再准备参考素材。"}),
            "first_override": ("IMAGE", {"lazy":True, "tooltip":"首帧模式下可选。外接图优先。"}),
            "guide_override": ("AUDIO", {"lazy":True, "tooltip":"锁定整轨或前段续声时可选。外接音频优先。"}),
            "extra_refs": ("MAGI2_REF_SPEC", {"lazy":True,"tooltip":"作者 Reference Media 节点输出，排在面板素材之后。"}),
            "text_encoder": ("STRING", {"default":"qwen3.5_27b_w4a8_int.safetensors","display_name":"参考编码器"}),
            "vae": ("STRING", {"default":"Wan2.2_VAE.pth","display_name":"参考图 VAE"}),
            "audio_decoder": ("STRING", {"default":"ear_vae","display_name":"参考音频 VAE"}),
        }}

    def check_lazy_status(self, mode, track, **kwargs):
        need={"first_override":mode in USE_FIRST,"guide_override":track!=TRACKS[0],"extra_refs":mode in USE_REFS}
        return [k for k,v in need.items() if v and k in kwargs and kwargs[k] is None]

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def route(self,mode,track,assets,prompt,width,height,seconds,fps,advanced=None,server=None,first_override=None,guide_override=None,
              extra_refs=None,text_encoder="qwen3.5_27b_w4a8_int.safetensors",vae="Wan2.2_VAE.pth",audio_decoder="ear_vae"):
        from .magi2 import _service_dir
        import logging
        import time
        if not prompt.strip():
            raise ValueError("请填写提示词。")
        if width%16 or height%16 or not (1<=seconds<=30 and fps in (12.5,25.0)):
            raise ValueError("宽高应为 16 的整倍数，时长 1 至 30 秒，帧率 12.5 或 25。")
        frames=math.ceil(seconds*fps-1e-6)
        seconds=frames/fps
        total=(width//16)*(height//16)*(1+math.ceil((frames-1-int(fps==25))/4))
        if total>262143:
            raise ValueError(f"仅目标画面就需要 {total} 行，已超过本机 TELA 的 262143 行上限。请缩短时长或降低分辨率、帧率。")
        opts=dict(advanced or {})
        extras=list(opts.get("extra_options",[]))
        for arg in extras:
            if arg.lstrip('-').split('=',1)[0].strip().replace('_','-') in {'reference-id','reference-pair','fps','seconds','frames'}:
                raise ValueError("参考和时长参数由模式节点管理，请清除高级节点里的重复选项。")
        extras.append(f"fps={fps:g}")
        start=time.monotonic()
        first,guide,groups=_selected(mode,track,assets,first_override is not None,guide_override is not None,extra_refs)
        spec,refs=_references(groups)
        image=sound=None
        init = 1 + int(fps == 25)
        native = init + 4 * math.ceil((frames - init) / 4)
        lines=[f"{mode} · {track} · {width}×{height} · {frames} 帧请求 · {fps:g} fps · 预计输出 {native} 帧 / {native/fps:g} 秒"]
        if mode in USE_FIRST:
            image=_first_frame(first) if first else first_override[:1]
            if not len(image):
                raise ValueError("首帧没有可用的图片。")
            lines.append("首帧  "+(first.name if first else "外接图片"))
        if track!=TRACKS[0]:
            sound,note=_guide(guide,guide_override,track,seconds,fps)
            lines.append(note)
        lines+=refs
        if spec or sound is not None:
            home=_service_dir()
            if not server or server.get("server_url")!="http://127.0.0.1:8912":
                raise ValueError("多模态与锁音请先把 #18 的 server 接到本节点的 server。")
            index = home/"active_runtime.json"
            if not index.is_file():
                raise RuntimeError("未检测到 #18 管理的本机 TELA，请先完成运行库配置。")
            record=json.loads(index.read_bytes())["active"]
            manifest = json.loads(Path(__file__).with_name("runtime_release.json").read_bytes())
            known = manifest.get("reference_format")==2 and all(
                record.get("sha256",{}).get(name)==manifest.get("files",{}).get("bin/"+name) and bool(record.get("sha256",{}).get(name))
                for name in ("tela.exe","tela.dll","tela_w4a4.dll"))
            if not known and record.get('reference_format') != 2:
                raise RuntimeError("所选 TELA 运行库尚未适配参考输入。请安装支持条件接口的运行库，或选文生/首帧并生成声音。")
            from .conditioning import prepare_condition
            key=prepare_condition(home,prompt,spec,first_frame=image,guide_audio=sound,width=width,height=height,
                                  seconds=seconds,fps=fps,text_encoder=text_encoder,vae=vae,audio_decoder=audio_decoder)
            if not re.fullmatch('[a-f0-9]{64}',key):
                raise ValueError("参考编码标识无效。")
            image=None
            extras.append('reference-id='+key)
            lines.append(f"条件 {key[:12]} · 编码及准备 {time.monotonic()-start:.2f} 秒")
        opts['extra_options']=extras
        msg='\n'.join(lines)
        logging.getLogger('dapao-TELA').info('[dapao-TELA] %s',msg)
        return image,opts,prompt,f'{width}x{height}',frames,msg
