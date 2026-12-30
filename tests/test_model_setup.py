"""Small local model fixtures only; no downloading, GPU work, or real checkpoints."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_setup as setup


class ModelSetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "runtime"
        self.models = self.root / "models"
        self.extra = self.root / "额外模型"

    def prepare(self):
        return setup.prepare_models(self.home, [self.models, self.extra], "cuda/bin", 8188)

    def sample(self, key, path):
        import numpy as np
        from safetensors.numpy import save_file
        path.parent.mkdir(parents=True, exist_ok=True)
        values = {name: np.arange(4, dtype=np.float32) for name in setup._FILES[key][2]}
        save_file(values, path)
        return path

    def layout(self, flat=False, raw=False):
        def directory(category):
            return self.models / ("magi2" if flat else category)

        main = directory("diffusion_models")
        text = directory("text_encoders")
        vae = directory("vae")
        shard = self.sample("checkpoint", main / "w4a8_sharded/weights.safetensors")
        self.index = shard.parent / setup._INDEX
        self.index.write_text(json.dumps({
            "weight_map": dict.fromkeys(setup._DIT, shard.name),
            "metadata": {"weight_format": "W4A8 int"}
        }), encoding="utf8")
        self.sample("text-encoder", text / "qwen3.5_27b_w4a8_int.safetensors")
        tok = text / ("text_encoder" if flat else "Qwen3.5-27B") / "tokenizer.json"
        tok.parent.mkdir(parents=True, exist_ok=True)
        tok.write_text(json.dumps({"model": {"type": "BPE", "merges": ["a b"]},
                                   "added_tokens": [{"content": "<|im_start|>", "id": 248045},
                                                    {"content": "<|im_end|>", "id": 248046}]}))
        self.sample("turbo-vae", vae / "turbo_vae/model.safetensors")
        self.sample("audio-latent-stats", main / "audio_latent_stats.safetensors")
        self.sample("lora", self.extra / "loras" / setup._LORA)
        if not raw:
            self.sample("video-vae", vae / setup._WAN)
            self.sample("audio-vae", vae / setup._EAR)
        return vae

    def test_manual_config_untouched(self):
        self.home.mkdir()
        cfg = self.home / "dapao-tela.json"
        cfg.write_bytes(b'{"custom": 1}\r\n')
        self.assertEqual(self.prepare(), cfg)
        self.assertEqual(cfg.read_bytes(), b'{"custom": 1}\r\n')

    def test_never_replace_racing_writer(self):
        dest = self.root / "another.json"
        with self.assertRaises(FileExistsError):
            with setup._create(dest) as tmp:
                tmp.write_bytes(b"generated")
                dest.write_bytes(b"user")
        self.assertEqual(dest.read_bytes(), b"user")
        self.assertFalse(tmp.exists())

    def test_missing_models_reported_together(self):
        with self.assertRaises(RuntimeError) as error:
            self.prepare()
        for key in setup._FILES:
            self.assertIn(key, str(error.exception))
        self.assertFalse(self.home.exists())

    def test_standard_layout_and_extra_root(self):
        self.layout()
        data = json.loads(self.prepare().read_text("utf8"))
        self.assertEqual(Path(data["checkpoint"]), self.index)
        self.assertEqual(Path(data["lora"]).parent, self.extra / "loras")
        self.assertEqual(data["comfy_port"], 8188)
        self.assertEqual(data["cuda_bin"], "cuda/bin")
        self.assertFalse((self.home / "aux").exists())

    def test_incomplete_and_unsafe_index(self):
        self.layout(raw=True)
        data = json.loads(self.index.read_text())
        for bad_name, reason in (("missing.safetensors", "缺少分片"),
                                 ("../outside.safetensors", "无效文件名")):
            data["weight_map"][setup._DIT[0]] = bad_name
            self.index.write_text(json.dumps(data))
            with self.assertRaises(RuntimeError) as error:
                self.prepare()
            message = str(error.exception)
            for key in (reason, "audio-vae", "video-vae"):
                self.assertIn(key, message)
        self.assertFalse((self.home / "dapao-tela.json").exists())

    def test_wrong_quantization_not_accepted(self):
        self.layout()
        data = json.loads(self.index.read_text())
        data["metadata"]["weight_format"] = "QTIP"
        self.index.write_text(json.dumps(data))
        with self.assertRaisesRegex(RuntimeError, "W4A8"):
            self.prepare()

    def test_single_file_and_magi2_layout(self):
        self.layout(flat=True)
        self.index.unlink()
        model = self.sample("checkpoint", self.models / "magi2/magi2_w4a8_int.safetensors")
        data = json.loads(self.prepare().read_text("utf8"))
        self.assertEqual(Path(data["checkpoint"]), model)
        self.assertEqual(Path(data["tokenizer"]).parent.name, "text_encoder")

    def test_raw_cpu_repack_and_shared_storage(self):
        with patch.dict(os.environ, CUDA_VISIBLE_DEVICES="-1", TORCH_DEVICE_BACKEND_AUTOLOAD="0"):
            import torch
            from safetensors.torch import load_file
            vae = self.layout(flat=True, raw=True)
            raw = {}
            for key, name in (("video-vae", "Wan2.2_VAE.pth"), ("audio-vae", "ear_vae.pyt")):
                source = vae / name
                tensor = torch.arange(12, device="cpu", dtype=torch.float32)[::2]
                torch.save(dict.fromkeys(setup._FILES[key][2], tensor), source)
                raw[source] = source.read_bytes()
            with patch.object(torch, "load", wraps=torch.load) as loader:
                cfg = json.loads(self.prepare().read_text("utf8"))
            self.assertEqual(loader.call_count, 2)
            for call in loader.call_args_list:
                self.assertTrue(call.kwargs["weights_only"])
                self.assertEqual(call.kwargs["map_location"], "cpu")
            for key in ("video-vae", "audio-vae"):
                repacked = load_file(cfg[key], device="cpu")
                self.assertEqual(set(repacked), set(setup._FILES[key][2]))
                self.assertTrue(all(torch.equal(tensor, v) for v in repacked.values()))
            self.assertTrue(all(src.read_bytes() == value for src, value in raw.items()))
            self.assertFalse(torch.cuda.is_initialized())


if __name__ == "__main__":
    unittest.main()
