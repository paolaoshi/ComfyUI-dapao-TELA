"""Original QTIP and TELA must coexist. No CUDA, weights, TELA or network needed."""
from pathlib import Path
from unittest.mock import patch
import importlib
import json
import sys
import tempfile
import types
import unittest

pkg = types.ModuleType("original_test")
pkg.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules[pkg.__name__] = pkg
original = importlib.import_module("original_test.original")


class OriginalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ["a.png", "b.png", "audio.wav", "video.mp4"]:
            (self.root / name).touch()
        mock = patch.dict(sys.modules, {"folder_paths": types.SimpleNamespace(
            get_input_directory=lambda: str(self.root))})
        mock.start()
        self.addCleanup(mock.stop)

    def test_multi_does_not_assign_a_first_frame(self):
        items = [{"kind": "image", "file": name} for name in ("a.png", "b.png")]
        def pick(first, arr):
            return original._sources("智能识别", "生成声音", json.dumps(dict(page="refs", first=first, items=arr)))
        mode, first, _, ordered = pick("", items)
        self.assertEqual((mode, first), ("多模态参考", None))
        self.assertEqual([p.name for _, p, _ in ordered], ["a.png", "b.png"])
        mode, first, _, ordered = pick("a.png", items[1:])
        self.assertEqual((mode, first.name, ordered[0][1].name), ("首帧＋多模态", "a.png", "b.png"))
        self.assertEqual(pick("", [])[0], "文生视频")
        self.assertEqual(pick("a.png", [])[0], "首帧图生")
        with self.assertRaises(ValueError):
            original._sources("智能识别", "生成声音", '{"page":"shots"}')

    def test_asset_replacement_invalidates_cache(self):
        args = ("智能识别", "生成声音", '{"first":"a.png"}')
        fingerprint = original.DapaoMagi2OriginalStudio.IS_CHANGED
        before = fingerprint(*args)
        self.assertEqual(before, fingerprint(*args))
        (self.root / 'a.png').write_bytes(b"updated")
        self.assertNotEqual(before, fingerprint(*args))

    def test_no_artist_install_is_harmless_at_discovery(self):
        with patch.object(original, "_node", return_value=None):
            inputs = original.DapaoMagi2OriginalStudio.INPUT_TYPES()["required"]
            self.assertEqual(inputs["fps"][1]["default"], 12.5)
            self.assertNotIn("server", inputs)
            self.assertNotIn("shots", inputs)
            self.assertEqual(inputs["checkpoint"][0], [original.MISSING])
            self.assertTrue(original.DapaoMagi2OriginalStudio.VALIDATE_INPUTS(False, original.NO_LORA, 512, 896))
            self.assertEqual(original.DapaoMagi2OriginalRefine.INPUT_TYPES()["required"]["adapter"][0],
                             [original.MISSING])

    def test_sample_without_lora_or_spark_then_refine_same_sample(self):
        options = dict(mode="智能识别", track="生成声音", assets="{}", prompt="test", width=896, height=512,
                       seconds=3., fps=12.5, seed=17, steps=6, use_lora=False, vram_mode="Manual",
                       spark_enabled=False, spark_topk=.25, checkpoint="qtip_2bit_sharded", text_encoder="q",
                       vae="wan", audio_decoder="ear", turbo_vae="turbo", lora=original.NO_LORA, lora_strength=1.,
                       vram_cache_gb=8, sampler_name="euler", scheduler="magi2_shifted")
        calls = []
        sample = {"fps": 12.5}
        def replay(name, **options):
            calls.append((name, options))
            if name == original.SAMPLE:
                return sample, "ok"
            if name == original.DECODE:
                base = options["samples"] is sample
                return None, ("base audio" if base else "changed audio"), (12.5 if base else 25.)
            return ({},)
        with patch.object(original, "_call", side_effect=replay), \
                patch.object(original, "_make_video", side_effect=lambda *args: args):
            raw, data = original.DapaoMagi2OriginalStudio().generate(**options)["result"]
            hd = original.DapaoMagi2OriginalRefine().refine(raw, data, 220, original.KEEP, "model",
                                                          "adapter", "复用原片编码")
            self.assertEqual(hd["result"][0], (None, "base audio", 25.))
            self.assertEqual([name for name, _ in calls], [original.LOAD, original.LATENT, original.TEXT,
                original.SAMPLE, original.DECODE, original.REFINE, original.DECODE])
            params = dict(calls)
            self.assertEqual(params[original.LOAD]["vram_cache_gb"], 8)
            self.assertEqual(params[original.SAMPLE]["attention_backend"], "Default")
            self.assertIs(params[original.REFINE]["samples"], sample)
            self.assertEqual(params[original.REFINE]["seed"], 17)
            sample["fps"] = 25.
            with self.assertRaisesRegex(ValueError, "12.5"):
                original.DapaoMagi2OriginalRefine().refine(raw, data, 220, original.KEEP, "m", "a", "")


if __name__ == "__main__":
    unittest.main()
