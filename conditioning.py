"""MAGI-2-ComfyUI encoders -> local TELA V2 conditioning file.

Only the three encoder-side node methods below run in Comfy. Their normal
Windows isolation wrappers remain active. No loader or sampler is used here.
"""
from __future__ import annotations

import hashlib
import logging
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import time


_LOG = logging.getLogger("dapao-TELA")
_MAGIC = 0x52325632
_MAX_ROWS = 262143  # TELA uses signed 32-bit indexing for 8192-wide rows.
_OUTPUTS = {
    "MAGI2W4A8EncodeReferences": "MAGI2_REF_LATENTS",
    "MAGI2W4A8TextEncode": "MAGI2_COND",
    "MAGI2EmptyLatent": "MAGI2_LATENT",
}


def _node(name):
    from nodes import NODE_CLASS_MAPPINGS

    cls = NODE_CLASS_MAPPINGS.get(name)
    if cls is None:
        raise RuntimeError(f"缺少 {name}，请先安装 MAGI-2-ComfyUI 与作者编码依赖，保留原始 Wan2.2_VAE.pth、EAR 的 ear_vae_44k.pyt 和音频统计。文生、单独首帧无需这组编码器。")
    if tuple(getattr(cls, "RETURN_TYPES", ())) != (_OUTPUTS[name],):
        raise RuntimeError(f"{name} 输出接口已更新，请核对 MAGI-2-ComfyUI 版本。")
    return cls


def _call(cls, **inputs):
    result = getattr(cls(), cls.FUNCTION)(**inputs)
    if not isinstance(result, (list, tuple)) or len(result) != 1 or not isinstance(result[0], dict):
        raise RuntimeError(f"{cls.__name__} 返回了不兼容的编码格式。")
    return result[0]


def _groups(references):
    if references is None:
        return []
    if not isinstance(references, dict) or not isinstance(references.get("groups"), list):
        raise ValueError("参考素材需要接入 MAGI2_REF_SPEC。")
    groups = []
    for i, item in enumerate(references["groups"], 1):
        if not isinstance(item, dict) or set(item) not in (
            {"image_path"}, {"audio_path"}, {"video_path"}, {"video_path", "audio_path"}
        ):
            raise ValueError(f"第 {i} 组应为参考图、独立音频或视频，可给视频另配一路声音。")
        group = {}
        for key, value in item.items():
            if not isinstance(value, str) or not value or not Path(value).is_file():
                raise FileNotFoundError(f"第 {i} 组 {key} 的本地素材不存在，请重新加载。")
            group[key] = str(Path(value).resolve())
        groups.append(group)
    ni = sum("image_path" in g for g in groups)
    nv = sum("video_path" in g for g in groups)
    if ni > 50 or nv > 10 or len(groups) - ni - nv > 10:
        raise ValueError("MAGI-2 最多支持 50 张图、10 段视频和 10 段独立音频。")
    return groups


def _validate_groups(requested, encoded):
    """The author drops a video's own audio entry if it has no audio track."""
    groups = encoded["groups"]
    if len(groups) != len(requested):
        raise RuntimeError("参考编码返回的分组数量与输入不符。")
    ni = nv = 0
    parents = []
    for i, (want, got) in enumerate(zip(requested, groups), 1):
        if want != got:
            if not ("video_path" in want and want["video_path"] == want.get("audio_path")
                    and got == {"video_path": want["video_path"]}):
                raise RuntimeError(f"第 {i} 组素材或顺序在参考编码过程中发生变化。")
            _LOG.info("[dapao-TELA] 第 %d 组视频没有音轨，按静音视频编码。", i)
        ni += int("image_path" in got)
        nv += int("video_path" in got)
        if "audio_path" in got:
            parents.append(nv - 1 if "video_path" in got else -1)
    if (len(encoded["ref_images"]) != ni or len(encoded["ref_videos"]) != nv
            or len(encoded["ref_audios"]) != len(parents) or list(encoded["audio_parents"]) != parents):
        raise RuntimeError("作者编码器的素材数量或视频与声音的配对关系不符。")
    return groups


def _target_rows(width, height, seconds, fps):
    if any(not isinstance(v, int) or v % 16 or not 64 <= v <= 2048 for v in (width, height)):
        raise ValueError("宽高须为 64 到 2048 之间的 16 倍数。")
    if fps not in (12.5, 25.0) or not 0 < seconds <= 30:
        raise ValueError("请使用 12.5 或 25 fps，时长应大于 0 且不超过 30 秒。")
    tail = int(fps == 25.0)
    frames = seconds * fps
    if abs(frames - round(frames)) <= 1e-6:
        frames = round(frames)
    t = max(1, math.ceil((frames - 1 - tail) / 4) + 1)
    audio = math.ceil((1 + 4 * (t - 1) + tail) / fps * 44100 / 1024)
    return t * (height // 16) * (width // 16) + audio


def _limit(rows):
    if rows > _MAX_ROWS:
        raise ValueError(f"生成与参考素材共需 {rows} 行，超过此 TELA 引擎 {_MAX_ROWS} 行上限。"
                         "可在 #21 容量预检中缩小参考视频、裁短选段或减少图片。仅目标超限时请在 #18 缩短每段或降低输出尺寸。")


def _shape(tensor, *limits):
    """Positive bounds are maxima. Negative entries denote exact sizes."""
    import torch

    if not isinstance(tensor, torch.Tensor):
        raise TypeError("MAGI-2 编码器未返回张量，请检查作者节点版本。")
    if tensor.ndim != len(limits) or any(
            not (1 <= n <= cap if cap > 0 else n == -cap) for n, cap in zip(tensor.shape, limits)):
        bounds = " × ".join(f"1–{cap}" if cap > 0 else str(-cap) for cap in limits)
        raise ValueError(f"MAGI-2 编码尺寸不兼容或超限，收到 {tuple(tensor.shape)}，要求 {bounds}。")


def _save(root, prefix, tensors):
    """One writer per request. No path is sent to the engine, only a SHA-256."""
    import torch

    if sys.byteorder != "little":
        raise RuntimeError("TELA V2 条件文件要求小端系统。")
    root.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256()
    out = tempfile.NamedTemporaryFile(dir=root, prefix="magi2-", suffix=".tmp", delete=False)
    tmp = Path(out.name)
    try:
        with out as f:
            f.write(prefix)
            sha.update(prefix)
            for label, src, dtype in tensors:
                data = src.detach().to(device="cpu", dtype=dtype).contiguous()
                if not torch.isfinite(data).all().item():
                    raise ValueError(f"{label} 含 NaN 或 Inf，已停止写入。")
                buf = memoryview(data.view(torch.uint8).numpy()).cast("B")
                f.write(buf)
                sha.update(buf)
        key = sha.hexdigest()
        os.replace(tmp, root / f"{key}.bin")
        return key
    finally:
        tmp.unlink(missing_ok=True)


def prepare_condition(lab_dir, prompt, references=None, *, first_frame=None, guide_audio=None,
                      width=640, height=352, seconds=5.0, fps=25.0, text_encoder="auto",
                      vae="auto", audio_decoder="auto", cache_text=False):
    """Return the lowercase reference-id. Feed exactly the same prompt to TELA.

    references: MAGI2_REF_SPEC. first_frame: Comfy IMAGE. guide_audio: AUDIO.
    For plain text generation skip this call and leave reference-id unset.
    """
    import torch

    started = time.monotonic()
    groups = _groups(references)
    if not cache_text and not groups and first_frame is None and guide_audio is None:
        raise ValueError("没有参考素材、首帧或固定音频。纯文生请直接使用 TELA。")
    if not isinstance(prompt, str) or not prompt.strip() or "\0" in prompt:
        raise ValueError("请输入有效的 MAGI-2 提示词。")
    raw = prompt.encode("utf-8")
    if len(raw) > 1048576:
        raise ValueError("提示词 UTF-8 字节数超过 1 MiB。")
    rows = _target_rows(width, height, seconds, fps)
    _limit(rows + 1)
    if first_frame is not None:
        if (not isinstance(first_frame, torch.Tensor) or first_frame.ndim != 4
                or first_frame.shape[0] != 1 or first_frame.shape[-1] not in (3, 4)):
            raise ValueError("首帧仅支持单张 RGB 或 RGBA 图像。")
        first_frame = first_frame[..., :3].float().contiguous()
    if guide_audio is not None:
        wav = guide_audio.get("waveform") if isinstance(guide_audio, dict) else None
        if (not isinstance(wav, torch.Tensor) or wav.ndim not in (2, 3)
                or (wav.ndim == 3 and wav.shape[0] != 1) or not wav.numel()
                or not isinstance(guide_audio.get("sample_rate"), int) or guide_audio["sample_rate"] <= 0):
            raise ValueError("固定音轨请接入单条 ComfyUI AUDIO。")

    text_cls = _node("MAGI2W4A8TextEncode")
    frame_cls = _node("MAGI2EmptyLatent") if first_frame is not None or guide_audio is not None else None
    images, videos, audios, parents = [], [], [], []
    if groups:
        ref_cls = _node("MAGI2W4A8EncodeReferences")
        # Only Qwen supports the literal 'auto'. For the two VAEs use the
        # author's preferred available dropdown selections, as EmptyLatent does.
        options = ref_cls.INPUT_TYPES()["required"]
        if vae == "auto":
            vae = options["vae"][0][0]
        if audio_decoder == "auto":
            audio_decoder = options["audio_decoder"][0][0]
        refs = _call(ref_cls, references={"groups": groups}, vae=vae, audio_decoder=audio_decoder)
        groups = _validate_groups(groups, refs)
        images, videos = refs["ref_images"], refs["ref_videos"]
        audios, parents = refs["ref_audios"], refs["audio_parents"]

    meta = bytearray()
    payload = []
    for a, parent in zip(audios, parents):
        _shape(a, 1335, -64)
        meta.extend(struct.pack("<Ii", len(a), parent))
        payload.append(("参考声音", a, torch.float32))
        rows += len(a)
    for image in images:
        _shape(image, -48, -1, 128, 128)
        meta.extend(struct.pack("<II", *image.shape[2:]))
        payload.append(("参考图", image.flatten(1).T, torch.float32))
        rows += image.numel() // 48
    for video in videos:
        _shape(video, -48, 100, 256, 256)
        meta.extend(struct.pack("<III", *video.shape[1:]))
        payload.append(("参考视频", video.flatten(1).T, torch.float32))
        rows += video.numel() // 48
    _limit(rows + 1)

    h0 = w0 = g = samples = 0
    if frame_cls:
        base = _call(frame_cls, width=width, height=height, seconds=seconds, fps=fps,
                     first_frame=first_frame, guide_audio=guide_audio, vae_name=vae)
        if first_frame is not None:
            first = base["first_frame"]
            h0, w0 = height // 16, width // 16
            _shape(first, -48, -1, -h0, -w0)
            payload.append(("首帧", first, torch.float32))  # C-first, unlike references
        if guide_audio is not None:
            guide = base["guide_audio"]
            lat, wave = guide["latents"], guide["waveform"]
            _shape(lat, 1335, -64)
            g, samples = len(lat), len(lat) * 1024
            _shape(wave, -2, -samples)
            if guide["sample_rate"] != 44100:
                raise ValueError("作者的固定音轨编码器未输出 44100 Hz 音频。")
            payload.extend([("固定音频编码", lat, torch.float32), ("固定音频波形", wave, torch.float32)])

    # The author may normalize @Image1 and other aliases or render enhancer
    # JSON internally. Preserve the original bytes for the engine's prompt check.
    cond = _call(text_cls, text_encoder=text_encoder, prompt=prompt,
                 references={"groups": groups} if groups else None)
    text = cond["text"]
    _shape(text, 65536, -5120)
    _limit(rows + len(text))
    payload.insert(0, ("文本", text, torch.bfloat16))
    header = struct.pack("<12I", _MAGIC, len(raw), len(text), len(audios), len(images), len(videos),
                         h0, w0, g, samples, 0, 0)
    key = _save(Path(lab_dir) / "conditions", header + meta + raw, payload)
    _LOG.debug("[dapao-TELA] MAGI-2 V2 %s images=%d videos=%d audio_parents=%s first=%s "
              "guide_rows=%d text_rows=%d total_rows=%d elapsed=%.2fs", key[:12], len(images),
              len(videos), list(parents), bool(h0), g, len(text), rows + len(text), time.monotonic() - started)
    return key
