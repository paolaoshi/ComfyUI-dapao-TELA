"""QTIP: two ComfyUI nodes. All neural operations are delegated to MAGI-2-ComfyUI."""
from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import re
import tempfile

from . import media
from .quick import _stage

CAT = "大炮/MAGI-2 原版"
TRAINED = "模型推荐（标准画幅裁至 1080P）"
KEEP = "按模型比例（不裁边）"
DOUBLE = "宽高各 2 倍"
LOAD = "MAGI2LoadModel"
LORA = "MAGI2W4A8LoadLoRA"
TEXT = "MAGI2W4A8TextEncode"
REFS = "MAGI2W4A8EncodeReferences"
LATENT = "MAGI2EmptyLatent"
SAMPLE = "MAGI2Sampler"
DECODE = "MAGI2Decode"
REFINE = "MAGI2Refiner"
MEMORY = ("ram_gb", "vram_cache_gb", "experts_per_batch", "token_chunk", "prefetch",
          "fast_grouped_mm", "direct_io", "progressive_experts_dir", "progressive_bpw")
SAMPLING = ("sampler_name", "scheduler", "speed_mode", "top_k", "video_shift", "audio_shift",
            "save_resume_checkpoint")
NO_LORA = "未检测到 MAGI-2 加速 LoRA"
MISSING = "未找到模型或作者节点"

def _node(name):
    import nodes
    return nodes.NODE_CLASS_MAPPINGS.get(name)

def _call(name, **options):
    cls = _node(name)
    if cls is None:
        raise RuntimeError(f"原版需要 MAGI-2-ComfyUI 提供 {name}，请安装或更新作者节点。")
    return getattr(cls(), cls.FUNCTION)(**options)

def _schemas(*names):
    # A machine with only the TELA engine must still be able to load the pack.
    out = {}
    for name in names:
        cls = _node(name)
        try:
            schema = cls.INPUT_TYPES() if cls else {}
            out[name] = {**schema.get("required", {}), **schema.get("optional", {})}
        except Exception:
            out[name] = {}
    return out

def _choices(schema, node, key, title, preferred=None, matches=None, empty=MISSING):
    items = schema[node].get(key, ([],))[0]
    items = [v for v in items if not matches or re.search(matches, v, re.I)] if isinstance(items, (list, tuple)) else []
    items = items or [empty]
    selected = next((v for v in items if preferred and preferred.lower() in v.lower()), items[0])
    return (items, {"default": selected, "display_name": title})

def _advanced(schema, src, key):
    value = schema[src].get(key)
    if value:
        return (value[0], {**(value[1] if len(value) > 1 else {}), "advanced": True})
    return None

def _make_video(images, audio, fps):
    from comfy_api.latest import InputImpl, Types
    return InputImpl.VideoFromComponents(Types.VideoComponents(
        images=images, audio=audio, frame_rate=Fraction(float(fps)).limit_denominator(1000)))

def _sources(mode, track, assets):
    data = media._read_assets(assets)
    if data.get("page") == "shots":
        raise ValueError("原版按整条视频采样。请将图片放进「全能参考」，在提示词中描述换镜。")
    mode = media._resolve_mode(mode, track, assets)
    first, guide, groups = media._selected(mode, track, assets, False, False, None)
    return mode, first, guide, groups

def _ui(stage, seed, *values):
    return {"ui": {"stage": [stage], "seed": [int(seed)]}, "result": tuple(values)}

class DapaoMagi2OriginalStudio:
    CATEGORY = CAT
    RETURN_TYPES = ("VIDEO", "DAPAO_QTIP_SOURCE")
    RETURN_NAMES = ("原片", "精修数据")
    FUNCTION = "generate"
    DESCRIPTION = "原作者 QTIP 2-bit。文生、单图首帧或多图音视频参考。12.5 帧可接原生精修，25 帧直接保存。"

    @classmethod
    def INPUT_TYPES(cls):
        schema = _schemas(LOAD, LORA, TEXT, REFS, DECODE, SAMPLE)
        fields = dict(media.DapaoTelaMagi2Media.INPUT_TYPES()["required"])
        for key, value in (("width", 512), ("height", 896), ("seconds", 15.0)):
            t, attr = fields[key]
            fields[key] = (t, dict(attr, default=value, **({"max": 30.0} if key == "seconds" else {})))
        fields.update(
            fps=([12.5, 25.0], {"default": 12.5, "display_name": "帧率", "tooltip": "12.5 可精修到 25 帧/秒。25 为原片直出。"}),
            seed=("INT", {"default": 42, "min": 0, "max": 4294967295, "control_after_generate": True}),
            steps=("INT", {"default": 6, "min": 1, "max": 32}),
            use_lora=("BOOLEAN", {"default": True}),
            vram_mode=_choices(schema, LOAD, "vram_preset", "显存模式", "Auto"),
            spark_enabled=("BOOLEAN", {"default": True}),
            spark_topk=("FLOAT", {"default": 0.25, "min": .05, "max": .95, "step": .05}),
            checkpoint=_choices(schema, LOAD, "model", "原版主模型", "qtip_2bit_sharded", "qtip"),
            text_encoder=_choices(schema, TEXT, "text_encoder", "文本编码器", "27b_w4a8", r"^auto$|27b|27-b"),
            vae=_choices(schema, REFS, "vae", "图像 VAE", "Wan2.2"),
            audio_decoder=_choices(schema, REFS, "audio_decoder", "音频 VAE", "ear_vae"),
            turbo_vae=_choices(schema, DECODE, "video_decoder", "视频解码器", "turbo_vae"),
            lora=_choices(schema, LORA, "lora", "加速 LoRA", "dmd2_v3", r"magi.?2.*(?:dmd|speed|accel)|dmd2", NO_LORA),
            lora_strength=("FLOAT", {"default": 1., "min": 0., "max": 2., "step": .05}))
        extra = {}
        for src, names in [(LOAD, MEMORY), (SAMPLE, SAMPLING + ("attention_backend",)),
                           (LORA, ("skip_layers",)), (DECODE, ("tile_size",))]:
            for k in names:
                opt = _advanced(schema, src, k)
                if opt:
                    extra[k] = opt
        if "attention_backend" in extra:
            values, cfg = extra["attention_backend"]
            extra["attention_backend"] = ([x for x in values if x != "Spark"], cfg)
        return {"required": fields, "optional": extra, "hidden": {"node_id": "UNIQUE_ID"}}

    @classmethod
    def VALIDATE_INPUTS(cls, use_lora, lora, width, height):
        if width % 16 or height % 16:
            return "请将宽高对齐到 16 的倍数。"
        if use_lora and lora == NO_LORA:
            return "请安装 MAGI-2 的 DMD2 加速 LoRA 或关闭加速 LoRA。"
        return True

    @classmethod
    def IS_CHANGED(cls, mode, track, assets, **kwargs):
        # Comfy's own cache also keys on every input. Invalidate files overwritten in place.
        _, first, guide, groups = _sources(mode, track, assets)
        paths = [first, guide] + [path for _, source, dub in groups for path in (source, dub)]
        return tuple((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in paths if p)

    def generate(self, mode, track, assets, prompt, width, height, seconds, fps, seed, steps, use_lora,
                 vram_mode, spark_enabled, spark_topk, checkpoint, text_encoder, vae, audio_decoder,
                 turbo_vae, lora, lora_strength, node_id=None, **extra):
        _stage(node_id, "media")
        mode, first, guide, groups = _sources(mode, track, assets)
        if not prompt.strip():
            raise ValueError("请填写提示词，描述人物、动作和场景。")
        if not re.search("qtip", checkpoint, re.I):
            raise ValueError("请安装 MAGI-2-ComfyUI，并在主模型中选择 QTIP 权重。")
        for tag in re.findall(r"(?<![A-Za-z0-9_])ref_(\d+)(?![A-Za-z0-9_])", prompt, re.I):
            if not 1 <= int(tag) <= len(groups):
                raise ValueError(f"ref_{tag} 没有对应的参考素材。首帧不计入编号。")
        model = _call(LOAD, model=checkpoint, vram_preset=vram_mode,
                      **{k: extra[k] for k in MEMORY if k in extra})[0]
        if use_lora:
            model = _call(LORA, model=model, lora=lora, strength=lora_strength,
                          skip_layers=extra.get("skip_layers", "auto"))[0]
        with tempfile.TemporaryDirectory(prefix="dapao_qtip_") as work:
            groups, guide, _ = media._segments(mode, track, assets, groups, guide, Path(work))
            refs, _ = media._references(groups)
            frames = media._first_frame(first) if first else None
            audio = media._guide(guide, None, track, seconds, fps)[0] if guide else None
            latent = _call(LATENT, width=width, height=height, seconds=seconds, fps=fps, batch_size=1,
                           first_frame=frames, vae_name=vae, guide_audio=audio)[0]
            positive = _call(TEXT, text_encoder=text_encoder, prompt=prompt, references=refs)[0]
            ref_latents = _call(REFS, references=refs, vae=vae, audio_decoder=audio_decoder)[0] if refs else None
        _stage(node_id, "base")
        samples, report = _call(SAMPLE, model=model, positive=positive, latent_image=latent, ref_latents=ref_latents,
                                seed=seed, steps=steps, unique_id=node_id, live_metrics=False, preview_step=0,
                                attention_backend="Spark" if spark_enabled else extra.get("attention_backend","Default"),
                                spark_keep_percent=round(100 * spark_topk, 5),
                                **{k: extra[k] for k in SAMPLING if k in extra})
        print("[大炮 MAGI-2 原版]", report, flush=True)
        decoder = dict(video_decoder=turbo_vae, audio_decoder=audio_decoder, tile_size=extra.get("tile_size",-1))
        images, sound, rate = _call(DECODE, samples=samples, **decoder)
        source = dict(samples=samples, positive=positive, decoder=decoder, seed=seed, audio=sound)
        return _ui("base", seed, _make_video(images, sound, rate), source)

class DapaoMagi2OriginalRefine:
    CATEGORY = CAT
    RETURN_TYPES = ("VIDEO",)
    RETURN_NAMES = ("视频",)
    FUNCTION = "refine"
    DESCRIPTION = "直接使用原片采样。只接 12.5 帧/秒原片，保留声音，输出 25 帧/秒。Ctrl+B 旁路。"

    @classmethod
    def INPUT_TYPES(cls):
        schema = _schemas(REFINE)
        return {"required": {
            "video": ("VIDEO", {"display_name": "原片"}),
            "source": ("DAPAO_QTIP_SOURCE", {"display_name": "精修数据"}),
            "strength": ("INT", {"default": 220, "min": 1, "max": 600, "display_name": "精修强度",
                                 "tooltip": "220 是训练值。降低会更贴近原片，如 120。"}),
            "output_size": ([TRAINED, KEEP, DOUBLE], {"display_name": "输出尺寸"}),
            "refiner_model": _choices(schema, REFINE, "refiner", "精修模型", "int8_convrot"),
            "adapter": _choices(schema, REFINE, "one_step_lora", "一步精修 LoRA", "1step"),
            "text_mode": (["复用原片编码", "重新编码纯文本"], {"display_name": "提示词处理"})},
            "hidden": {"node_id": "UNIQUE_ID"}}

    def refine(self, video, source, strength, output_size, refiner_model, adapter, text_mode, node_id=None):
        data = source["samples"]
        if float(data["fps"]) != 12.5:
            raise ValueError("原版精修需要 12.5 帧/秒原片。25 帧直出请按 Ctrl+B 旁路精修节点。")
        if MISSING in (refiner_model, adapter):
            raise ValueError("请补齐作者的 MAGI2Refiner 节点、精修模型与一步 LoRA，或按 Ctrl+B 只出原片。")
        _stage(node_id, "refine")
        result = _call(REFINE, samples=data, positive=source["positive"], refiner=refiner_model,
                       one_step_lora=adapter, seed=source["seed"], noise=strength,
                       size="Exactly 2x" if output_size == DOUBLE else "Trained size (about 2.1x)",
                       text="Plain prompt" if text_mode == "重新编码纯文本" else "Same as the Sampler")[0]
        images, _, fps = _call(DECODE, samples=result, **source["decoder"])
        if output_size == TRAINED:
            h, w = images.shape[1:3]
            if (w,h) == (1088,1920):
                images = images[:, :, 4:-4, :]
            elif (w,h) == (1920,1088):
                images = images[:, 4:-4, :, :]
        return _ui("refine", source["seed"], _make_video(images, source["audio"], fps))
