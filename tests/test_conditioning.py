"""Run with python -B -m unittest -v test_conditioning in this directory.

CPU protocol tests. Stub encoder calls return known, tiny tensors. No server,
model load, media processing, network request, or generated clip is involved.
"""
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

try:
    import torch
except ImportError as exc:
    raise unittest.SkipTest("Install PyTorch to test the conditioning format") from exc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import conditioning as bridge


HERE = Path(__file__).resolve().parent


def _node(kind, method, function, options=None):
    return type(kind, (), {
        "RETURN_TYPES": (kind,), "FUNCTION": method, method: staticmethod(function),
        "INPUT_TYPES": staticmethod(lambda: dict(required=options or {})),
    })


def _raw(x):
    return x.contiguous().view(torch.uint8).numpy().tobytes()


class BridgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.prompt = "  @Image1 测试\n"
        self.text = torch.arange(2 * 5120, dtype=torch.float32).reshape(2, 5120)
        self.refs = {"groups": [], "ref_images": [], "ref_audios": [], "ref_videos": [], "audio_parents": []}
        self.frame = torch.arange(48 * 4 * 5, dtype=torch.float32).reshape(48, 1, 4, 5)
        self.wave = torch.arange(4096, dtype=torch.float32).reshape(2, 2048)
        self.guide = torch.arange(128, dtype=torch.float32).reshape(2, 64)
        self.calls = []

        def ref(**kwargs):
            self.calls.append(("ref", kwargs))
            return (self.refs,)

        def text(**kwargs):
            self.calls.append(("text", kwargs))
            return ({"text": self.text, "prompt": self.prompt.replace("@Image1", "figure_1")},)

        def frame(**kwargs):
            self.calls.append(("frame", kwargs))
            return ({"first_frame": self.frame, "guide_audio": {
                "waveform": self.wave, "latents": self.guide, "sample_rate": 44100}},)

        mapping = {
            "MAGI2W4A8EncodeReferences": _node("MAGI2_REF_LATENTS", "encode", ref,
                                              {"vae": (["wan"],), "audio_decoder": (["ear"],)}),
            "MAGI2W4A8TextEncode": _node("MAGI2_COND", "encode", text),
            "MAGI2EmptyLatent": _node("MAGI2_LATENT", "create", frame),
        }
        p = patch.dict(sys.modules, {"nodes": types.SimpleNamespace(NODE_CLASS_MAPPINGS=mapping)})
        p.start()
        self.addCleanup(p.stop)

    def path(self, name):
        p = self.root / name
        p.touch()
        return str(p)

    def produce(self, **kwargs):
        key = bridge.prepare_condition(self.root, self.prompt, width=80, height=64, **kwargs)
        data = (self.root / "conditions" / f"{key}.bin").read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), key)
        return data

    def test_mixed(self):
        # Two voiced videos, a silent one in the middle, and independent audio.
        v0, v1, v2, a, b, img = map(self.path, ["v0", "v1", "v2", "a", "b", "参考"])
        groups = [{"video_path": v0, "audio_path": v0}, {"audio_path": a}, {"image_path": img},
                  {"video_path": v1}, {"video_path": v2, "audio_path": b}]
        image = torch.arange(48 * 6, dtype=torch.float32).reshape(48, 1, 2, 3)
        videos = [torch.cat((image + i, image + i + 1), dim=1) for i in range(3)]
        audios = [torch.full((i + 2, 64), float(i)) for i in range(3)]
        self.refs.update(groups=groups, ref_images=[image], ref_videos=videos, ref_audios=audios,
                         audio_parents=[0, -1, 2])
        data = self.produce(references={"groups": groups}, first_frame=torch.zeros(1, 68, 80, 4),
                            guide_audio={"waveform": self.wave[None], "sample_rate": 44100})
        self.assertEqual([x[0] for x in self.calls], ["ref", "frame", "text"])
        self.assertEqual(self.calls[0][1]["vae"], "wan")
        self.assertEqual(self.calls[0][1]["audio_decoder"], "ear")
        self.assertEqual(self.calls[1][1]["first_frame"].size(-1), 3)
        self.assertEqual(self.calls[2][1]["references"]["groups"], groups)
        self.assertEqual(self.calls[2][1]["prompt"], self.prompt)
        expected = struct.pack("<12I", 0x52325632, len(self.prompt.encode()), 2, 3, 1, 3, 4, 5, 2, 2048, 0, 0)
        expected += struct.pack("<IiIiIiII", 2, 0, 3, -1, 4, 2, 2, 3) + struct.pack("<3I", 2, 2, 3) * 3
        expected += self.prompt.encode() + _raw(self.text.bfloat16())
        expected += b"".join(_raw(t) for t in audios)
        expected += b"".join(_raw(t.permute(1, 2, 3, 0)) for t in [image, *videos])
        expected += _raw(self.frame) + _raw(self.guide) + _raw(self.wave)
        self.assertEqual(data, expected)

    def test_silent_own_track(self):
        path = self.path("silent")
        self.refs.update(groups=[{"video_path": path}], ref_videos=[self.frame])
        data = self.produce(references={"groups": [{"video_path": path, "audio_path": path}]})
        self.assertEqual(struct.unpack_from("<12I", data)[3:10], (0, 0, 1, 0, 0, 0, 0))
        self.assertEqual(self.calls[-1][1]["references"], {"groups": self.refs["groups"]})

    def test_audio_only_and_repeat(self):
        groups = [{"audio_path": self.path("a")}]
        self.refs.update(groups=groups, ref_audios=[self.guide], audio_parents=[-1])
        data = self.produce(references={"groups": groups})
        self.assertEqual(data, self.produce(references={"groups": groups}))
        self.assertEqual(struct.unpack_from("<Ii", data, 48), (2, -1))
        self.assertEqual(len(list((self.root / "conditions").iterdir())), 1)

    def test_separate_first_and_guide(self):
        d = self.produce(first_frame=torch.zeros(1, 64, 80, 3))
        self.assertIsNone(self.calls[-1][1]["references"])
        self.assertEqual(struct.unpack_from("<12I", d)[3:10], (0, 0, 0, 4, 5, 0, 0))
        d = self.produce(guide_audio={"waveform": self.wave, "sample_rate": 44100})
        self.assertEqual(struct.unpack_from("<12I", d)[3:10], (0, 0, 0, 0, 0, 2, 2048))

    def test_validation_and_no_incomplete_files(self):
        with self.assertRaises(ValueError):
            self.produce()
        with self.assertRaises(ValueError):
            self.produce(first_frame=torch.zeros(2, 80, 64, 3))
        with self.assertRaises(ValueError):
            self.produce(references={"groups": [{"image_path": self.path("img")}] * 51})
        with self.assertRaises(ValueError):
            bridge.prepare_condition(self.root, self.prompt, width=2048, height=2048, seconds=30,
                                     first_frame=torch.zeros(1, 80, 64, 3))
        self.assertEqual(self.calls, [])
        groups = [{"audio_path": self.path("a")}]
        self.refs.update(groups=groups, ref_audios=[self.guide], audio_parents=[0])
        with self.assertRaises(RuntimeError):
            self.produce(references={"groups": groups})
        self.refs["audio_parents"] = [-1]
        self.guide[0, 0] = float("nan")
        with self.assertRaisesRegex(ValueError, "NaN"):
            self.produce(references={"groups": groups})
        self.assertEqual(list((self.root / "conditions").iterdir()), [])
