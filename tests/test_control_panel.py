"""Control names, per-machine LoRA reporting and isolation of old phase-specific options."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import importlib
import types

module = types.ModuleType("control_panel_test")
module.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules[module.__name__] = module
engine = importlib.import_module(module.__name__ + ".magi2")
refiner = importlib.import_module(module.__name__ + ".refinement")


class PanelTests(unittest.TestCase):
    def test_configured_model_does_not_expose_local_path(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine, "_service_dir", return_value=Path(tmp)):
            file = Path(tmp) / "magi2_dmd2_v3_4-6step_WIP_g0042.safetensors"
            cfg = Path(tmp) / "dapao-tela.json"
            self.assertIn("未读取", engine._acceleration_tip())
            cfg.write_text('{"schema":1}', "utf8")
            self.assertIn("尚未配置", engine._acceleration_tip())
            cfg.write_text(json.dumps(dict(lora=str(file), lora_strength=0.65)), "utf8")
            self.assertIn("未找到", engine._acceleration_tip())
            file.touch()
            options = engine.DapaoTelaMagi2AutoStart.INPUT_TYPES()["optional"]
            tip = options["use_lora"][1]["tooltip"]
            self.assertEqual(options["use_lora"][1]["display_name"], "加速 LoRA")
            self.assertIn(file.name, tip)
            self.assertIn("0.65", tip)
            self.assertIn("建议 6 步", tip)
            self.assertIn("4 步易重影", tip)
            v4 = Path(tmp) / "magi2_dmd2_v4_4-6step_WIP_g0120.safetensors"
            v4.touch()
            cfg.write_text(json.dumps(dict(lora=str(v4))), "utf8")
            self.assertIn("V4 为实验版", engine._acceleration_tip())
            self.assertNotIn(tmp, tip)
            cfg.write_text(json.dumps(dict(lora="custom.safetensors")), "utf8")
            (Path(tmp)/"custom.safetensors").touch()
            self.assertNotIn("建议 6 步", engine._acceleration_tip())

    def test_direct_ignores_legacy_segment_values(self):
        state = dict(action="mock",pid=123,url="local",abi=1,version="test")
        with patch.object(engine,"_check_upstream"), patch.object(engine,"_ensure",return_value=state), patch.object(refiner,"make_stage") as stage:
            server,control = engine.DapaoTelaMagi2AutoStart().start(
                phase=refiner.DIRECT, segment_seconds=4, seam_frames=12, prefer_shots=True)
            stage.assert_not_called()
            self.assertNotIn("dapao_stage",server)
            self.assertEqual(control,server)

    def test_only_used_options_enter_stage(self):
        blocked = SimpleNamespace(ExecutionBlocker=lambda _:None)
        with patch.dict(sys.modules,{"comfy_execution.graph":blocked}), patch.object(engine,"_ensure") as loaded:
            for phase, expected in (("base",{}), ("finish",{}), ("movie",{}), ("rejoin",{"seam_frames":7}),
                                    ("segments",{"seam_frames":7,"segment_seconds":4,"prefer_shots":True})):
                with self.subTest(phase=phase), patch.object(refiner,"make_stage",return_value={"phase":phase}):
                    server,_=engine.DapaoTelaMagi2AutoStart().start(phase=refiner.DRAFT,segment_seconds=4,seam_frames=7)
                    self.assertEqual(server["dapao_stage"],dict(phase=phase,**expected))
            loaded.assert_not_called()
