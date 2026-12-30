"""Run with python -m unittest discover -s tests, no network or GPU required."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import runtime_manager as mgr
import magi2


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name).resolve()
        self.bin = self.home / "runtime/bin"
        self.bin.mkdir(parents=True)
        (self.bin / "tela.exe").write_bytes(b"fixture")
        self.cur = {"name": "runtime"}

    def test_recheck_on_every_execution(self):
        import math
        self.assertTrue(math.isnan(magi2.DapaoTelaMagi2AutoStart.IS_CHANGED()))

    def test_port_collision_cannot_launch(self):
        with patch.object(mgr, "paths", return_value=([], {})), patch.object(mgr, "listening", return_value=True), patch.object(mgr, "start") as start:
            with self.assertRaisesRegex(RuntimeError, "8912"):
                mgr.ensure(self.home, self.cur)
            start.assert_not_called()

    def test_version_name_confined(self):
        for name in ("..", "/temp", r"..\outside", "C:outside", "release/../a"):
            with self.assertRaises(RuntimeError):
                mgr.bin_dir(self.home, name)

    def test_hash_mismatch_blocks_execution(self):
        with patch.object(mgr, "paths", return_value=([], {})), patch.object(mgr, "listening", return_value=False), patch.object(mgr, "start") as start:
            with self.assertRaisesRegex(RuntimeError, "运行库"):
                mgr.ensure(self.home, dict(name="runtime", sha256={}))
            start.assert_not_called()

    def test_rollback_checks_before_running(self):
        state = dict(active={"name":"v2"}, previous=dict(name="runtime", sha256={}))
        mgr.write(self.home/"active_runtime.json", state)
        with patch.object(mgr, "probe") as probe, patch.object(mgr, "listening", return_value=False), patch.object(sys, "argv", ["manager","--home",str(self.home),"rollback"]):
            with self.assertRaisesRegex(RuntimeError, "回退"):
                mgr.main()
            probe.assert_not_called()
        self.assertEqual(mgr.read(self.home/"active_runtime.json"),state)

    def test_failed_validation_keeps_old_selection(self):
        state = {"active":self.cur}
        mgr.write(self.home/"active_runtime.json", state)
        with patch.object(mgr, "probe", side_effect=RuntimeError("unsupported")), patch.object(mgr, "listening", return_value=False), patch.object(sys, "argv", ["manager","--home",str(self.home),"activate","v2"]):
            with self.assertRaisesRegex(RuntimeError, "unsupported"):
                mgr.main()
        self.assertEqual(mgr.read(self.home/"active_runtime.json"),state)

    def test_original_node_contract(self):
        with patch.dict(sys.modules, {"nodes":MagicMock(NODE_CLASS_MAPPINGS={})}):
            with self.assertRaisesRegex(RuntimeError, "TelaVideoRender"):
                magi2._check_upstream()

    def test_reuse(self):
        cmd=mgr.command(self.home, self.bin, mgr.PORT, [])
        mgr.write(self.home/"service.json", dict(pid=42,params=cmd))
        state=dict(jobs_queued=0,jobs_in_progress=0,version="test",abi_version=5)
        with patch.object(mgr, "paths", return_value=([],{})), patch.object(mgr,"listening",return_value=True), patch.object(mgr,"start") as start, patch.object(mgr,"health",return_value=state), patch.object(mgr.psutil,"Process") as process:
            process.return_value.cmdline.return_value=cmd
            self.assertEqual(mgr.ensure(self.home,self.cur)["action"],"reused")
            start.assert_not_called()
            state["jobs_in_progress"]=1
            with self.assertRaisesRegex(RuntimeError,"任务"):
                mgr.ensure(self.home,self.cur)


if __name__=="__main__":
    unittest.main()
