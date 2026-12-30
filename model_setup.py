"""Prepare a local MAGI-2 W4A8 configuration. No downloads or GPU work."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path, PureWindowsPath
import tempfile


_INDEX = "model.safetensors.index.json"
_DIT = ("block.layers.0.mhc_attn.proj.weight", "block.layers.0.attention.sinks",
        "pre_adapter.video_embedder.weight", "post_adapter.final_linear_audio.weight",
        "block.layers.0.attention.linear_qkv.comfy_quant",
        "block.layers.0.attention.linear_qkv.weight_s_rel")
_LORA = "magi2_dmd2_v3_4-6step_WIP_g0042.safetensors"
_WAN = "Wan2.2_VAE.safetensors"
_EAR = "ear_vae_44k.safetensors"

# Match only documented names at known locations, never an arbitrary model.safetensors.
_FILES = {
    "checkpoint": (("diffusion_models", "checkpoints"),
                   ("w4a8_sharded/" + _INDEX, "magi2_w4a8_int.safetensors", _INDEX), _DIT),
    "text-encoder": (("text_encoders", "text_encoder", "clip"),
                     ("qwen3.5_27b_w4a8_int.safetensors",),
                     ("model.language_model.embed_tokens.weight",
                      "model.language_model.layers.0.mlp.gate_proj.comfy_quant")),
    "tokenizer": (("text_encoders", "text_encoder", "clip"),
                  ("Qwen3.5-27B/tokenizer.json", "qwen3.5_27b/tokenizer.json",
                   "Qwen/Qwen3.5-27B/tokenizer.json", "tokenizer.json"), ()),
    "video-vae": (("vae", "aux"), (_WAN, "Wan2.2_VAE.pth"),
                  ("encoder.conv1.weight", "conv1.weight")),
    "turbo-vae": (("vae", "aux"),
                  ("turbo_vae/model.safetensors", "MAGI-2-TurboVAED/model.safetensors",
                   "turbo_vae.safetensors", "model.safetensors"),
                  ("decoder.conv_in.conv.weight", "decoder.conv_out.conv.weight")),
    "audio-vae": (("vae", "audio_vae", "aux"),
                  (_EAR, "ear_vae.safetensors", "ear_vae/" + _EAR,
                   "ear_vae/pretrained_weight/ear_vae_44k.pyt", "pretrained_weight/ear_vae_44k.pyt",
                   "ear_vae/ear_vae_44k.pyt", "ear_vae_44k.pyt", "ear_vae/ear_vae.pyt", "ear_vae.pyt"),
                  ("decoder.layers.0.weight_v", "transformers.layers.0.pre_norm.gamma")),
    "audio-latent-stats": (("diffusion_models", "aux", "w4a8_sharded"),
                           ("audio_latent_stats.safetensors", "w4a8_sharded/audio_latent_stats.safetensors"),
                           ("mean", "std")),
    "lora": (("loras", "lora"), (_LORA,), ("block.layers.2.attention.linear_proj.lora_A",)),
}


def _required(names, keys):
    missing = set(keys).difference(names)
    if missing:
        raise ValueError("模型类型不匹配，缺少 " + ", ".join(sorted(missing)))


def _check_header(path, keys):
    from safetensors import safe_open
    with safe_open(str(path), framework="np") as f:
        _required(f.keys(), keys)


def _validate(path, keys):
    if path.suffix == ".json":
        if path.stat().st_size > 64 * 1024 * 1024:
            raise ValueError("JSON 文件异常大")
        data = json.loads(path.read_text("utf-8-sig"))
        if path.name == "tokenizer.json":
            ids = {t["content"]: t["id"] for t in data["added_tokens"]}
            if (data["model"]["type"] != "BPE" or not data["model"].get("merges")
                    or (ids.get("<|im_start|>"), ids.get("<|im_end|>")) != (248045, 248046)):
                raise ValueError("需要 Qwen3.5 的 tokenizer.json")
            return
        mapping = data["weight_map"]
        _required(mapping, keys)
        fmt = data.get("metadata", {}).get("weight_format", "W4A8")
        if "w4a8" not in fmt.lower():
            raise ValueError("需要 W4A8 分片")
        shards = {}
        for name, file in mapping.items():
            if not file.endswith(".safetensors") or PureWindowsPath(file).name != file or ":" in file:
                raise ValueError("分片索引包含无效文件名")
            shards.setdefault(file, []).append(name)
        missing = [name for name in shards if not (path.parent / name).is_file()]
        if missing:
            raise ValueError("缺少分片 " + ", ".join(sorted(missing)))
        for file, names in shards.items():
            _check_header(path.parent / file, names)
    elif path.suffix == ".safetensors":
        _check_header(path, keys)
    elif not path.stat().st_size:
        raise ValueError("空文件")


def _find(roots):
    paths, problems = {}, []
    for key, (categories, names, keys) in _FILES.items():
        locations = {}
        for root in roots:
            for category in (*categories, ""):
                for sub in ("", "magi2", "MAGI-2-ComfyUI"):
                    locations[root / category / sub] = None
        dirs = [p for p in locations if p.is_dir()]
        errors = []
        for candidate in (d / name for name in names for d in dirs):
            if not candidate.is_file():
                continue
            try:
                _validate(candidate, keys)
            except Exception as e:
                errors.append(f"{candidate}: {e}")
                continue
            paths[key] = candidate.resolve()
            break
        else:
            problems.append(f"{key} 缺少或无效，查找 " + " 或 ".join(names)
                            + "".join("\n  " + msg for msg in errors))
    if problems:
        raise RuntimeError("请补齐本机 MAGI-2 模型后重试（不会自动下载模型）\n" + "\n".join(problems))
    return paths


@contextmanager
def _create(path):
    """Publish a completed file without ever replacing an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix=".dapao-", dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
    try:
        yield tmp
        if os.name == "nt":
            tmp.rename(path)  # Windows refuses to replace an existing destination.
        else:
            os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _convert(source, dest, keys):
    """Keep source weights intact. Only use the restricted CPU loader."""
    import torch
    from safetensors import safe_open
    from safetensors.torch import save_file

    # mmap also limits loading to PyTorch zip archives.
    state = torch.load(source, map_location="cpu", weights_only=True, mmap=True)
    if not isinstance(state, dict) or not all(
        isinstance(k, str) and torch.is_tensor(t) and t.device.type == "cpu" for k, t in state.items()
    ):
        raise ValueError("需要纯权重字典")
    _required(state, keys)
    values, seen = {}, set()
    for k, tensor in state.items():
        # EAR shares storage between some activations. Retain both names.
        pointer = tensor.untyped_storage().data_ptr()
        values[k] = tensor.contiguous().clone() if pointer in seen else tensor.contiguous()
        seen.add(pointer)
    with _create(dest) as temp:
        save_file(values, str(temp), metadata={"format": "pt"})
        with safe_open(str(temp), framework="pt", device="cpu") as f:
            if set(f.keys()) != set(state):
                raise ValueError("转换后键名不一致")
            for k, old in values.items():
                new = f.get_tensor(k)
                if (old.dtype != new.dtype or old.shape != new.shape or not torch.equal(
                        old.reshape(-1).view(torch.uint8), new.reshape(-1).view(torch.uint8))):
                    raise ValueError(f"转换后张量不一致 {k}")
                del new


def prepare_models(home: Path, roots: list[Path], cuda_bin: str, comfy_port: int) -> Path:
    """Called under the service lock, before reading the launcher configuration."""
    home = Path(home).resolve()
    cfg = home / "dapao-tela.json"
    if os.path.lexists(cfg):
        if not cfg.is_file():
            raise RuntimeError(f"配置路径不可用，已保留原路径 {cfg}")
        return cfg
    bases = dict.fromkeys([home / "models", home / "aux", *(Path(r) for r in roots)])
    paths = _find(dict.fromkeys(root / sub for root in bases
                                for sub in ("", "magi2", "MAGI-2-ComfyUI")))
    failures = []
    for key, name in (("video-vae", _WAN), ("audio-vae", _EAR)):
        source = paths[key]
        if source.suffix != ".safetensors":
            dest = home / "aux" / name
            try:
                _convert(source, dest, _FILES[key][2])
                paths[key] = dest
            except Exception as e:
                failures.append(f"{source} 转换失败，原文件已保留。可提供 {dest}。原因 {e}")
    if failures:
        raise RuntimeError("\n".join(failures))
    data = {
        "schema": 1, **{key: path.as_posix() for key, path in paths.items()},
        "lora_strength": 1, "vram_budget": "2gb", "ram_budget": "38gb",
        "cuda_bin": str(cuda_bin), "comfy_port": int(comfy_port),
    }
    with _create(cfg) as temp:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cfg
