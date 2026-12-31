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


def _guide_wave(path, override, limit=31):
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
        wave = wave[:2, :limit * rate].detach().float().cpu()
        channels = wave.shape[0]
        cmd.extend(["-f", "f32le", "-ar", str(rate), "-ac", str(channels), "-i", "pipe:0"])
        stdin = wave.t().contiguous().numpy().tobytes()
    cmd.extend(["-t", str(limit), "-map", "0:a:0", "-vn", "-ac", "1" if channels == 1 else "2",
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

AUTO = "智能识别"
MODES.append(AUTO)


def _resolve_mode(mode, track, assets, first_override=None, guide_override=None, extra_refs=None):
    """Infer the request from the active page only. Old fixed-mode workflows still work."""
    if mode != AUTO:
        return mode
    plan = _read_assets(assets)
    items = plan.get("items", [])
    if not isinstance(items, list) or any(not isinstance(i, dict) or
            not isinstance(i.get("enabled", True), bool) for i in items):
        raise ValueError("素材列表无效，请重新选择文件。")
    first = bool(plan.get("first")) or first_override is not None
    refs = any(i.get("enabled", True) for i in items) or bool(extra_refs and extra_refs.get("groups"))
    return MODES[int(first) + 2 * int(refs)]


def _cut(path, clip, kind, folder, name, *, reference=False, muted=False):
    if clip is None:
        return path, ""
    if kind not in ("video","audio") or not isinstance(clip, list) or len(clip)!=2 or not all(
            type(v) in (float,int) and math.isfinite(v) for v in clip):
        raise ValueError("剪辑范围应为有效的开始和结束时间。")
    a,b=clip
    duration,has_video,channels=_probe(path)
    if a < 0 or b <= a or b > duration + 0.1 or a >= duration:
        raise ValueError(f"「{path.name}」的选段超出文件时长 {duration:.3f} 秒，请重新截取。")
    b=min(b,duration)
    if b-a > 30.001 or b-a < (1.9999 if reference else 0.05):
        raise ValueError(f"「{path.name}」选段需在 {'2' if reference else '0.05'} 至 30 秒之间。")
    if kind=="video" and not has_video or kind=="audio" and not channels:
        raise ValueError(f"「{path.name}」找不到所需的画面或声音。")
    from .magi2 import _service_dir
    deps=_service_dir()/"auto_deps.json"
    ffmpeg=json.loads(deps.read_bytes()).get("ffmpeg_exe") if deps.is_file() else None
    if not ffmpeg or not Path(ffmpeg).is_file():
        import imageio_ffmpeg
        ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
    target=folder/(name+('.mp4' if kind=='video' else '.wav'))
    cmd=[ffmpeg,'-loglevel','error','-nostdin','-n','-threads','2','-protocol_whitelist','file',
         '-format_whitelist',DEMUXERS,'-ss',f'{a:.6f}','-i',str(path),'-t',f'{b-a:.6f}',
         '-map_metadata','-1','-map_chapters','-1','-sn','-dn']
    if kind=='video':
        cmd.extend(['-map','0:v:0','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-pix_fmt','yuv420p',
                    '-c:v','libx264','-threads','2','-preset','veryfast','-crf','14'])
        if muted or not channels:
            cmd.append('-an')
        else:
            cmd.extend(['-map','0:a:0','-c:a','aac','-b:a','224k','-ar','44100','-ac','2'])
    else:
        cmd.extend(['-vn','-map','0:a:0','-c:a','pcm_f32le','-ar','44100','-ac','2'])
    try:
        subprocess.run([*cmd,str(target)],capture_output=True,timeout=180,check=True,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except (OSError,subprocess.SubprocessError) as e:
        raise ValueError(f"「{path.name}」选段解码失败，请检查格式和时间范围。") from e
    return target, f"{path.name}  {a:.3f}–{b:.3f} 秒"


def _segments(mode, track, assets, groups, guide, folder):
    if mode not in USE_REFS and not guide:
        return groups,guide,{}
    opts=_read_assets(assets)
    local=[i for i in opts.get("items",[]) if i.get("enabled",True)] if mode in USE_REFS else []
    names={}
    def cut(file,span,kind,name,**flags):
        sliced,caption=_cut(file,span,kind,folder,name,**flags)
        if caption:
            names[sliced.name]=caption
        return sliced
    result=[]
    for i,(kind,path,dub) in enumerate(groups):
        item=local[i] if i<len(local) else {}
        src=cut(path,item.get("clip"),kind,f"source_{i+1}",reference=True,muted=dub!=path)
        if dub == path:
            dub=src
        elif dub is not None:
            dub=cut(dub,item.get("dubClip"),'audio',f"dub_{i+1}")
        result.append((kind,src,dub))
    if guide is not None:
        guide=cut(guide,opts.get("guideClip"),'audio','guide')
    return result,guide,names



def estimate_task_rows(graph, server_id):
    """Only plan for an unambiguous local Media -> Render chain, before starting TELA."""
    def connected(value, source, slot):
        return (isinstance(value, (tuple, list)) and len(value) == 2
                and str(value[0]) == str(source) and value[1] == slot)

    if (not isinstance(graph, dict) or server_id is None
            or any(not isinstance(node, dict) or not isinstance(node.get("inputs", {}), dict)
                   for node in graph.values())):
        return None
    consumers = [(k, node) for k, node in graph.items()
                 if connected(node.get("inputs", {}).get("server"), server_id, 0)]
    media = [(k, node["inputs"]) for k, node in consumers if node.get("class_type") == "DapaoTelaMagi2Media"]
    renders = [node["inputs"] for _, node in consumers if node.get("class_type") == "TelaVideoRender"]
    if len(consumers) != 2 or len(media) != 1 or len(renders) != 1:
        return None
    (mid, values), render = media[0], renders[0]
    slots = {"advanced": 1, "prompt": 2, "size": 3, "frames": 4}
    if not all(connected(render.get(key), mid, slot) for key, slot in slots.items()):
        return None
    if any(render.get(key) for key in ("seconds", "control_video_path", "remake", "pins", "window_frames",
                                       "model", "quant", "prompt_neg")):
        return None
    if render.get("ref_image") and not connected(render["ref_image"], mid, 0):
        return None
    advanced = values.get("advanced")
    if advanced:
        if not isinstance(advanced, (tuple, list)) or len(advanced) != 2 or advanced[1] != 0:
            return None
        opts = graph.get(str(advanced[0]), {})
        if (opts.get("class_type") != "TelaAdvancedOptions"
                or any(opts.get("inputs", {}).get(k) for k in
                       ("extra_options", "latent_upscaler", "controlnet", "ref_tokens", "ref_cache", "step_cache"))):
            return None
    width, height = values.get("width"), values.get("height")
    seconds, fps = values.get("seconds"), values.get("fps")
    mode, track, prompt = values.get("mode"), values.get("track"), values.get("prompt")
    if (any(type(side) is not int or side % 16 or not 128 <= side <= 2048 for side in (width, height))
            or type(seconds) not in (float, int) or not 1 <= seconds <= 30 or fps not in (12.5, 25)
            or mode not in MODES or track not in TRACKS or not isinstance(prompt, str)
            or values.get("extra_refs")):
        return None
    try:
        from .conditioning import _target_rows
        frames = math.ceil(seconds * fps - 1e-6)
        rows = _target_rows(width, height, frames / fps, fps)
        # UTF-8 byte bound for ordinary text. Actual encoded sizes are rechecked in the engine.
        rows += 512 + len(prompt.encode("utf-8"))
        assets = values.get("assets", "{}")
        mode = _resolve_mode(mode, track, assets, values.get("first_override"))
        if mode in USE_FIRST:
            rows += width // 16 * (height // 16)
        if mode in USE_REFS:
            for item in _read_assets(assets).get("items", []):
                if not item.get("enabled", True):
                    continue
                kind = item["kind"]
                if kind == "image":
                    rows += 4200  # largest Wan image bucket, including padding
                elif kind == "audio":
                    rows += 1335
                elif kind == "video":
                    # Upper bounds from the reference encoder. Do not open files or run encoders here.
                    span = item.get("clip")
                    if span is None:
                        duration = 30.1
                    else:
                        start, end = span
                        duration = float(end) - float(start)
                        if not 1.9 <= duration <= 30.1:
                            return None
                    rows += 1792 * (1 + math.ceil((duration + 0.1) * 12.5 / 4)) + 1335
                else:
                    return None
        return min(rows, 262143)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        # Optional sizing must not bypass or replace the regular media validation.
        return None


class DapaoTelaMagi2Media:
    CATEGORY = "dapao-TELA"
    FUNCTION = "route"
    RETURN_TYPES = ("IMAGE", "TELA_OPTS", "STRING", "STRING", "INT", "STRING")
    RETURN_NAMES = ("首帧", "高级选项", "提示词", "尺寸", "帧数", "实际素材")
    DESCRIPTION = "无素材直接文生，首帧单独固定，拖入图片、视频或声音自动组成参考。点素材插入编号。剪辑只作用于本次输入，提示词原文传入。"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "mode": (MODES, {"default": AUTO, "display_name": "生成模式"}),
            "track": (TRACKS, {"default": TRACKS[0], "display_name": "声音方式"}),
            "assets": ("STRING", {"default": "{}", "multiline": True, "dynamicPrompts": False, "display_name":"素材清单"}),
            "prompt": ("STRING", {"default": "", "multiline": True, "dynamicPrompts":False, "display_name":"提示词"}),
            "width": ("INT", {"default": 768, "min": 128, "max": 2048, "step": 16, "display_name": "宽度"}),
            "height": ("INT", {"default": 432, "min": 128, "max": 2048, "step": 16, "display_name":"高度"}),
            "seconds": ("FLOAT", {"default": 10.0, "min": 1.0, "max":60.0, "step":0.5, "display_name":"总秒数","tooltip":"单次最长 30 秒。可生成时长还受尺寸、参考素材和显存限制。"}),
            "fps": ([25.0, 12.5], {"default":25.0, "display_name":"帧率","tooltip":"原片可以选择 12.5 或 25 帧/秒。12.5 可直接保留采样，25 需在精修时重编码。精修输出 25 帧/秒。"}),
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
        if (kwargs.get("server") or {}).get("dapao_stage",{}).get("phase") in ("finish","rejoin","movie"):
            return []
        need={"first_override":mode == AUTO or mode in USE_FIRST,"guide_override":track!=TRACKS[0],"extra_refs":mode == AUTO or mode in USE_REFS}
        return [k for k,v in need.items() if v and k in kwargs and kwargs[k] is None]

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def route(self,mode,track,assets,prompt,width,height,seconds,fps,advanced=None,server=None,first_override=None,guide_override=None,
              extra_refs=None,text_encoder="qwen3.5_27b_w4a8_int.safetensors",vae="Wan2.2_VAE.pth",audio_decoder="ear_vae"):
        from .magi2 import _service_dir
        import logging
        import time
        plan=(server or {}).get("dapao_stage")
        sequence=bool(plan and plan["phase"]=="segments")
        quick=bool(plan and plan["phase"]=="quick")
        requested_seconds=seconds
        if quick and fps not in (12.5,25):
            raise ValueError("请选择 12.5 或 25 帧/秒。")
        if plan:
            from .refinement import FINISH,block_render,draft_spec,base_options
            if plan["phase"]=="movie":
                return block_render(plan,"成片二阶 · 仅复用选择的续拍成片、分段文字编码与音轨，不运行主模型。")
            if plan["phase"]=="rejoin":
                return block_render(plan,"只修接缝 · 仅读历史分段，不启动主模型，不重新生成。")
            if plan["phase"]==FINISH:
                return block_render(plan,"只做精修 · 复用所选底片的原声与图文条件，不读当前素材，不启动主模型。")
            if sequence:
                from .segments import frame_plan,scripts
                parts=frame_plan(seconds,fps,plan['segment_seconds'],plan.get('seam_frames',0))
                scripts(prompt,parts,fps)
            elif not quick or fps==12.5:
                width,height,native=draft_spec(plan["preset"],width,height,seconds)
                seconds,fps=native/12.5,12.5
            if not quick or fps==12.5:
                base_options(advanced or {})
        if not prompt.strip():
            raise ValueError("请填写提示词。")
        if width%16 or height%16 or not (1<=seconds<=(60 if sequence else 30) and fps in (12.5,25.0)):
            raise ValueError("宽高应为 16 的整倍数，时长 1 至 30 秒（分段总长可至 60 秒），帧率 12.5 或 25。")
        frames=math.ceil(seconds*fps-1e-6)
        if not sequence:seconds=frames/fps
        total=(width//16)*(height//16)*(1+math.ceil((frames-1-int(fps==25))/4))
        if not sequence and total>262143:
            raise ValueError(f"仅目标画面就需要 {total} 行，已超过本机 TELA 的 262143 行上限。请缩短时长、降低分辨率或帧率。")
        opts=dict(advanced or {})
        extras=list(opts.get("extra_options",[]))
        for arg in extras:
            if arg.lstrip('-').split('=',1)[0].strip().replace('_','-') in {'reference-id','reference-pair','fps','seconds','frames'}:
                raise ValueError("参考和时长参数由模式节点管理，请清除高级节点里的重复选项。")
        extras.append(f"fps={fps:g}")
        start=time.monotonic()
        auto = mode == AUTO
        mode=_resolve_mode(mode,track,assets,first_override,guide_override,extra_refs)
        first,guide,groups=_selected(mode,track,assets,first_override is not None,guide_override is not None,extra_refs)
        if quick:
            from .quick import generation_id,lookup
            settings=dict(mode=mode,track=track,assets=_read_assets(assets),prompt=prompt,width=width,height=height,
                          seconds=requested_seconds,fps=fps,encoder=text_encoder,vae=vae,audio_decoder=audio_decoder,
                          advanced=advanced or {})
            sig=generation_id(_service_dir(),plan,settings,first,guide,groups,
                              first_override if mode in USE_FIRST else None,guide_override if track!=TRACKS[0] else None)
            hit=lookup(_service_dir(),sig)
            plan=dict(plan,signature=sig,source_fps=fps,vae=vae,audio_decoder=audio_decoder)
            if hit is not None:
                return block_render(dict(plan,reuse=True),f"种子 {plan['seed']} · 已找到原片，本次跳过视频生成和素材编码。")
        import tempfile
        with tempfile.TemporaryDirectory(prefix="dapao-magi2-clips-") as temp:
            groups,guide,labels=_segments(mode,track,assets,groups,guide,Path(temp))
            spec,refs=_references(groups)
            budget_note=""
            if spec:
                from .capacity import preprocess
                spec,budget_note=preprocess(spec,Path(temp),_service_dir(),prompt,width,height,seconds,fps,plan,
                                             _read_assets(assets).get("budget","keep") if mode in USE_REFS else "keep")
                refs.append(budget_note)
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
                if sequence:
                    sound={"waveform":_guide_wave(guide,guide_override,61).unsqueeze(0),"sample_rate":44100}
                    note="各段按时间轴读取引导声音"
                else:
                    sound,note=_guide(guide,guide_override,track,seconds,fps)
                lines.append(note)
            lines+=refs
            if auto:
                for n in re.findall(r"(?<![a-zA-Z0-9_])ref_(\d+)(?![a-zA-Z0-9_])",prompt,flags=re.I):
                    if not 1<=int(n)<=len(groups):
                        raise ValueError(f"提示词里的 ref_{n} 找不到对应素材，请点击素材重新插入编号。")
            has_condition=bool(spec) or sound is not None or image is not None
            if sequence:
                from .segments import generate
                job=generate(_service_dir(),plan,prompt,spec,image,sound,track,width,height,seconds,fps,
                             text_encoder,vae,audio_decoder,opts)
                return block_render(job,job["msg"]+"\n"+"\n".join(refs))
            if spec or sound is not None or plan:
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
                                      seconds=seconds,fps=fps,text_encoder=text_encoder,vae=vae,audio_decoder=audio_decoder,
                                      **({"cache_text":True} if plan else {}))
                if not re.fullmatch('[a-f0-9]{64}',key):
                    raise ValueError("参考编码标识无效。")
                image=None
                if not quick or has_condition:
                    extras.append('reference-id='+key)
                from .capacity import actual_rows
                path=home/"conditions"/(key+".bin")
                if path.is_file():
                    cost=actual_rows(path,width,height,seconds,fps)
                    lines.append(f"实际使用 {cost} / 262143 行，剩余 {262143-cost} 行。")
                lines.append(f"条件 {key[:12]} · 编码及准备 {time.monotonic()-start:.2f} 秒")
            opts['extra_options']=extras
        if auto:
            lines[0]="智能识别 · "+lines[0]
        if server and server.get("dapao_vram"):
            lines.append(server["dapao_vram"])
        msg='\n'.join(lines)
        for alias,label in labels.items():
            msg=msg.replace(alias,label)
        logger=logging.getLogger('dapao-TELA')
        (logger.debug if quick else logger.info)('[dapao-TELA] %s',msg)
        if plan:
            from .conditioning import _target_rows
            from .capacity import actual_rows
            rows=actual_rows(home/"conditions"/(key+".bin"),width,height,seconds,fps)
            if quick and fps==25:
                job=dict(plan,advanced=opts,width=width,height=height,frames=frames,key=key,rows=rows,prompt=prompt)
                return block_render(job,msg)
            job=dict(plan,**base_options(opts),width=width,height=height,frames=frames,key=key,
                     has_condition=has_condition,rows=min(rows,262143),prompt=prompt)
            if quick:return block_render(job,msg)
            return block_render(job,"底片 · "+msg+"\n采样后自动释放。底片与精修工作台显示保存路径。")
        return image,opts,prompt,f'{width}x{height}',frames,msg
