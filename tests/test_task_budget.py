"""Task sizing, fallback and node-to-launcher wiring, offline."""
import copy
from contextlib import ExitStack
import importlib
import json
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import runtime_manager as mgr


def graph():
    return {
        "server": {"class_type": "DapaoTelaMagi2AutoStart", "inputs": {}},
        "media": {"class_type": "DapaoTelaMagi2Media", "inputs": {
            "mode": "智能识别", "track": "生成声音", "width": 480, "height": 720,
            "fps": 25, "seconds": 15, "assets": "{}", "prompt": "Color blocks",
            "server": ["server", 0]}},
        "output": {"class_type": "TelaVideoRender", "inputs": {
            "server": ["server", 0], "size": ["media", 3], "frames": ["media", 4],
            "prompt": ["media", 2], "advanced": ["media", 1], "seconds": 0}},
    }


class Sizing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pkg = ModuleType("task_test_pack")
        pkg.__path__ = [str(ROOT)]
        cls.ctx = patch.dict(sys.modules, {pkg.__name__: pkg})
        cls.ctx.start()
        cls.addClassCleanup(cls.ctx.stop)
        cls.media = importlib.import_module("task_test_pack.media")
        cls.node = importlib.import_module("task_test_pack.magi2")

    def setUp(self):
        self.g = graph()
        self.m = self.g["media"]["inputs"]

    def rows(self, **values):
        self.m.update(values)
        return self.media.estimate_task_rows(self.g, "server")

    def test_costs_are_conditional(self):
        base = self.rows()
        self.assertLess(self.rows(fps=12.5), base)
        self.assertLess(self.rows(fps=25, seconds=4), base)
        self.assertGreater(self.rows(seconds=15, height=848), base)
        self.assertGreater(self.rows(height=720, assets='{"first":"a.png"}'), base)
        self.assertEqual(self.rows(assets='{"other":{"items":[{"kind":"video"}]}}'), base)
        self.assertEqual(self.rows(assets='{"items":[{"enabled":false,"kind":"video"}]}'), base)
        image = self.rows(assets='{"items":[{"kind":"image"}]}')
        self.assertGreater(image, base)
        self.assertEqual(self.rows(mode="文生视频"), base)

    def test_video_without_length_gets_full_reserve(self):
        uncut = self.rows(assets='{"items":[{"kind":"video"}]}')
        clipped = self.rows(assets='{"items":[{"kind":"video","clip":[3,5]}]}')
        self.assertGreater(uncut, clipped)
        self.assertEqual(mgr.task_budget(28118, uncut), "1gb")

    def test_ambiguous_or_dynamic_graph_falls_back(self):
        self.assertIsNone(self.rows(width=["other", 0]))
        self.assertIsNone(self.rows(width=480, extra_refs=["x", 0]))
        self.assertIsNone(self.rows(extra_refs=None, assets="not json"))
        self.assertIsNone(self.rows(assets="{}", prompt=["x", 0]))
        self.g["copy"] = copy.deepcopy(self.g["output"])
        self.assertIsNone(self.rows(prompt="x"))
        del self.g["copy"]
        self.g["output"]["inputs"]["seconds"] = 30
        self.assertIsNone(self.rows())

    def test_external_overrides_or_unknown_consumer_fall_back(self):
        self.g["opts"] = {"class_type": "TelaAdvancedOptions", "inputs": {"spark": ["23", 0]}}
        self.assertIsNotNone(self.rows(advanced=["opts", 0]))
        self.g["opts"]["inputs"]["extra_options"] = "custom=1"
        self.assertIsNone(self.rows())
        self.assertIsNone(self.rows(advanced=["third_party", 0]))
        self.g["output"]["inputs"]["ref_image"] = ["unrelated", 0]
        self.assertIsNone(self.rows(advanced=None))
        self.g["output"]["inputs"]["ref_image"] = ["media", 0]
        self.assertIsNotNone(self.rows())
        self.g["custom"] = {"inputs": {"server": ["server", 0]}}
        self.assertIsNone(self.rows())
        self.g["custom"] = None
        self.assertIsNone(self.rows())

    def test_node_wiring_and_output_receipt(self):
        status = dict(url="http://127.0.0.1:8912", pid=7, action="reused", version="fixture",
                      abi=5, task_plan=True, vram_budget="5gb")
        with patch.object(self.node, "_check_upstream"), patch.object(self.node, "_ensure", return_value=status) as fn:
            result = self.node.DapaoTelaMagi2AutoStart().start(graph_prompt=self.g, node_id="server")
            fn.assert_called_once_with("自动", True, task_rows=self.rows())
            self.assertEqual(result[0], result[1])
            args = dict(self.m, server=result[0])
            outputs = self.media.DapaoTelaMagi2Media().route(**args)
            self.assertIn("5gb", outputs[-1])
            self.assertEqual(outputs[2:5], ("Color blocks", "480x720", 375))
            for mode in ("低显存", "高显存"):
                self.node.DapaoTelaMagi2AutoStart().start(mode, graph_prompt=self.g, node_id="server")
                fn.assert_called_with(mode, True)

    def test_bounds_and_stress(self):
        self.assertIsNone(mgr.task_budget(None, 130000))
        self.assertIsNone(mgr.task_budget(28118, None))
        self.assertIsNone(mgr.task_budget(28118, 300000))
        self.assertEqual(mgr.task_budget(25600, 20000), "1gb")
        self.assertEqual(mgr.task_budget(28118, 137423), "5gb")
        self.assertEqual(mgr.task_budget(28118, 184317), "1gb")
        for free in range(16000, 54000, 509):
            budgets = [int(mgr.task_budget(free, x)[0]) for x in range(10000, 262143, 643)]
            self.assertEqual(budgets, sorted(budgets, reverse=True))
            self.assertTrue(1 <= min(budgets) <= max(budgets) <= 6)

    def test_cli_budget_changes_only_for_known_engine_and_default_auto(self):
        for known, base, mode, retain, goal in (
            (True,"2gb","auto",False,"5gb"), (False,"2gb","auto",False,"2gb"),
            (True,"1gb","auto",False,"1gb"), (True,"2gb","low",False,"1gb"),
            (True,"2gb","high",False,"3gb"), (True,"2gb","auto",True,"2gb")):
            files = dict(mgr._R2_FILES)
            if not known:
                files["tela.exe"] = "modified"
            record = {"name": "fixture", "reference_format": 2, "abi": 5, "sha256": files}
            with self.subTest(known=known,base=base,mode=mode,retain=retain), ExitStack() as s:
                def stub(name, result):
                    return s.enter_context(patch.object(mgr,name,return_value=result))
                stub("paths", (["--vram-budget",base], {}))
                stub("bin_dir", ROOT)
                stub("fingerprint", record["sha256"])
                stub("listening", False)
                stub("free_vram_mib", 28118)
                stub("write",None)
                idle = dict(jobs_queued=0, jobs_in_progress=0, version="test", abi_version=5)
                start = stub("start", (type("Proc", (), {"pid": 1})(), idle, {}))
                out = mgr.ensure(ROOT,record,mode,retain,task_rows=137423)
                cmd = start.call_args.args[1]
                self.assertEqual(out["vram_budget"],goal)
                self.assertEqual(cmd[cmd.index("--vram-budget")+1],goal)
                self.assertEqual(out["task_plan"],goal=="5gb")
