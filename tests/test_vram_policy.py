"""Offline tests for the MAGI-2 node and its CLI; never start an engine or query a GPU."""
from contextlib import ExitStack, nullcontext, redirect_stdout
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import magi2
import runtime_manager as mgr


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.ctx = ExitStack()
        self.addCleanup(self.ctx.close)
        self.home = ROOT
        self.folder = self.home / "runtime" / "bin"
        self.record = {"name": "runtime", "sha256": {"tela.exe": "fixture"}}
        self.options = ["--vram-budget", "2gb", "--ram-budget", "38gb"]
        self.cmd = mgr.command(self.home, self.folder, mgr.PORT, self.options)
        self.entry = {"pid": 45, "params": self.cmd}
        self.idle = dict(jobs_queued=0, jobs_in_progress=0, version="fixture", abi_version=5,
                         idle_unload_seconds=45, vram_loaded=False)
        self.process = self.ctx.enter_context(patch.object(mgr.psutil, "Process")).return_value
        self.process.cmdline.return_value = self.cmd.copy()
        self.process.is_running.return_value = True
        self.ctx.enter_context(patch.object(Path, "exists", return_value=True))
        self.stub("bin_dir", return_value=self.folder)
        self.stub("paths", return_value=(self.options, {}))
        self.stub("fingerprint", return_value=self.record["sha256"])
        self.stub("read", return_value=self.entry)
        self.stub("write")
        self.stub("request", side_effect=AssertionError("Unexpected HTTP request"))
        self.stub("listening", side_effect=[True, False])
        self.stub("health", return_value=self.idle)
        self.stub("free_vram_mib", return_value=32768)
        self.stub("start", side_effect=self.fake_start)

    def stub(self, name, **kwargs):
        return self.ctx.enter_context(patch.object(mgr, name, **kwargs))

    def fake_start(self, home, cmd, env, port):
        seconds = int(cmd[cmd.index("--idle-unload-seconds") + 1])
        data = dict(self.idle, idle_unload_seconds=seconds)
        return Mock(pid=91), data, dict(pid=91, params=cmd)

    def test_disable_lora_does_not_check_or_replace_the_configured_file(self):
        self.cmd.extend(["--lora", "demo.safetensors:1.0:branch"])
        self.process.cmdline.return_value = self.cmd.copy()
        state = mgr.ensure(self.home, self.record, without_lora=True)
        mgr.paths.assert_called_once_with(self.home, without_lora=True)
        self.assertFalse(state["lora_loaded"])
        self.assertTrue(state["restarted"])
        self.assertNotIn("--lora", mgr.start.call_args.args[1])
        self.assertTrue(mgr.write.call_args.args[1]["without_lora"])

    def test_restore_lora_after_single_run(self):
        self.entry["without_lora"] = True
        self.options.extend(["--lora", "demo.safetensors:1.0:branch"])
        state = mgr.ensure(self.home, self.record)
        self.assertTrue(state["lora_loaded"])
        self.assertTrue(state["restarted"])
        self.assertFalse(mgr.write.call_args.args[1]["without_lora"])

    def test_switch_cannot_replace_model_or_stop_busy_service(self):
        full = self.cmd + ["--lora", "demo:1.0:branch"]
        self.assertFalse(mgr.lora_switch(full, self.cmd[:-1] + ["different"], True, False))
        self.assertFalse(mgr.lora_switch(self.cmd, full, False, False))
        self.assertFalse(mgr.lora_switch(full + ["--lora", "other"], self.cmd, True, False))
        self.cmd[:] = full
        self.process.cmdline.return_value = full
        self.idle["jobs_in_progress"] = 1
        with self.assertRaises(RuntimeError):
            mgr.ensure(self.home, self.record, without_lora=True)
        self.process.terminate.assert_not_called()

    def test_unchanged_default_reuses_without_restart(self):
        state = mgr.ensure(self.home, self.record)
        self.assertEqual((state["action"], state["vram_mode"], state["vram_budget"]),
                         ("reused", "auto", "2gb"))
        self.assertTrue(state["auto_release"])
        self.assertFalse(state["restarted"])
        mgr.start.assert_not_called()
        self.process.terminate.assert_not_called()

    def test_auto_can_reduce_default_without_changing_saved_config(self):
        mgr.free_vram_mib.return_value = 16 * 1024
        result = mgr.ensure(self.home, self.record, vram_mode="auto")
        self.assertEqual(result["vram_budget"], "1gb")
        self.assertEqual(self.options[1], "2gb")

    def test_old_release_link_rejected_only_when_disabling(self):
        graph = {"19": {"class_type": "TelaFreeVRAM", "inputs": {"server": ["18", 0]}}}
        with self.assertRaisesRegex(ValueError, "释放控制"):
            magi2.DapaoTelaMagi2AutoStart().start(auto_release=False,graph_prompt=graph,node_id="18")

    def test_low_vram_and_residency_change_only_two_options(self):
        state = mgr.ensure(self.home, self.record, "low", keep_loaded=True)
        self.assertEqual((state["vram_budget"], state["idle_unload_seconds"]), ("1gb", 0))
        self.assertFalse(state["auto_release"])
        self.assertTrue(state["restarted"])
        self.assertEqual(mgr.health.call_count, 2)
        self.process.terminate.assert_called_once()
        self.process.wait.assert_called_once()
        expected = self.cmd.copy()
        expected[expected.index("--vram-budget") + 1] = "1gb"
        expected[expected.index("--idle-unload-seconds") + 1] = "0"
        self.assertEqual(mgr.start.call_args.args[1], expected)
        self.assertEqual(mgr.write.call_args.args[1]["params"], expected)

    def test_keeping_loaded_is_reversible(self):
        self.cmd[self.cmd.index("--idle-unload-seconds") + 1] = "0"
        self.process.cmdline.return_value = self.cmd.copy()
        mgr.health.return_value = dict(self.idle, idle_unload_seconds=0)
        state = mgr.ensure(self.home, self.record, keep_loaded=False)
        self.assertEqual(state["idle_unload_seconds"], 45)
        self.assertTrue(state["auto_release"])
        self.assertTrue(state["restarted"])

    def test_cold_high_vram_budget_uses_available_memory(self):
        for mib, expected in [(None, "2gb"), (18000, "1gb"), (27648, "3gb"), (49152, "6gb")]:
            with self.subTest(free_mib=mib):
                mgr.listening.side_effect = [False]
                mgr.free_vram_mib.return_value = mib
                result = mgr.ensure(self.home, self.record, "high")
                self.assertEqual(result["vram_budget"], expected)
                cmd = mgr.start.call_args.args[1]
                self.assertEqual(cmd[cmd.index("--vram-budget") + 1], expected)
                self.assertEqual(result["free_vram_mib"], mib)
                self.assertFalse(result["restarted"])
        self.process.terminate.assert_not_called()

    def test_busy_or_newly_queued_job_prevents_restart(self):
        for key in ("jobs_queued", "jobs_in_progress"):
            for check in (0, 1):
                with self.subTest(key=key, check=check):
                    mgr.listening.side_effect = [True, False]
                    mgr.health.side_effect = [self.idle] * check + [dict(self.idle, **{key: 1})]
                    with self.assertRaisesRegex(RuntimeError, "任务"):
                        mgr.ensure(self.home, self.record, "low")
        self.process.terminate.assert_not_called()
        mgr.start.assert_not_called()

    def test_unrelated_setting_change_is_not_an_automatic_restart(self):
        self.options[-1] = "26gb"
        with self.assertRaisesRegex(RuntimeError, "配置"):
            mgr.ensure(self.home, self.record, "low")
        self.process.terminate.assert_not_called()
        mgr.start.assert_not_called()

    def test_process_changed_before_second_check(self):
        self.process.cmdline.side_effect = [self.cmd.copy(), ["unrelated"]]
        with self.assertRaisesRegex(RuntimeError, "变化"):
            mgr.ensure(self.home, self.record, "high")
        self.process.terminate.assert_not_called()
        mgr.start.assert_not_called()

    def test_modified_engine_does_not_stop_known_process(self):
        mgr.fingerprint.return_value = {"tela.exe": "changed"}
        with self.assertRaisesRegex(RuntimeError, "运行库"):
            mgr.ensure(self.home, self.record, "low")
        self.process.terminate.assert_not_called()
        mgr.start.assert_not_called()


class NodeAndCliTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(protocol=1, ready=True, url=mgr.url(mgr.PORT), action="reused",
                          pid=45, version="fixture", abi=5)

    def test_no_lora_switch_and_receipt(self):
        node = magi2.DapaoTelaMagi2AutoStart()
        self.assertIs(node.INPUT_TYPES()["optional"]["use_lora"][1]["default"], True)
        with patch.object(magi2, "_check_upstream"), patch.object(
                magi2, "_ensure", return_value=dict(self.state, lora_loaded=False)) as ensure:
            render, release = node.start(use_lora=False)
            ensure.assert_called_once_with("自动", True, use_lora=False)
            self.assertIn("LoRA 已停用", render["dapao_vram"])
            self.assertEqual(render, release)

    def test_defaults_pass_the_server_to_both_outputs(self):
        node = magi2.DapaoTelaMagi2AutoStart()
        fields = node.INPUT_TYPES()["optional"]
        self.assertEqual(fields["vram_mode"][1]["default"], "自动")
        self.assertIs(fields["auto_release"][1]["default"], True)
        with patch.object(magi2, "_check_upstream"), patch.object(magi2, "_ensure", return_value=self.state) as ensure:
            render, release = node.start()
            ensure.assert_called_once_with("自动", True)
        self.assertEqual(render["server_url"], self.state["url"])
        self.assertEqual(render, release)

    def test_execution_blocker_only_skips_release(self):
        class ExecutionBlocker:
            def __init__(self, message):
                self.message = message

        graph = SimpleNamespace(ExecutionBlocker=ExecutionBlocker)
        with patch.dict(sys.modules, {"comfy_execution.graph": graph}), \
                patch.object(magi2, "_check_upstream"), \
                patch.object(magi2, "_ensure", return_value=self.state) as ensure:
            render, release = magi2.DapaoTelaMagi2AutoStart().start("高显存", False)
            ensure.assert_called_once_with("高显存", False)
        self.assertEqual(render["server_url"], self.state["url"])
        self.assertIsInstance(release, ExecutionBlocker)
        self.assertIsNone(release.message)

    def test_node_command_round_trip_through_cli(self):
        installed = SimpleNamespace(bootstrap=Mock())
        fake_args = SimpleNamespace(args=SimpleNamespace(port=8188))
        for label, expected, release in (("自动", "auto", True), ("低显存", "low", True), ("高显存", "high", False)):
            with self.subTest(mode=label), ExitStack() as ctx:
                ctx.enter_context(patch.dict(sys.modules, {"comfy.cli_args": fake_args, "install": installed}))
                ctx.enter_context(patch.object(magi2, "_service_dir", return_value=ROOT))
                ctx.enter_context(patch.object(Path, "exists", return_value=True))
                ctx.enter_context(patch.object(Path, "mkdir"))
                ctx.enter_context(patch.object(mgr, "lock", return_value=nullcontext()))
                ctx.enter_context(patch.object(mgr, "read", return_value={"active": {"name": "runtime"}}))
                ensure = ctx.enter_context(patch.object(mgr, "ensure", return_value=self.state))
                result = SimpleNamespace(returncode=0, stdout=json.dumps(self.state))
                run = ctx.enter_context(patch.object(magi2.subprocess, "run", return_value=result))
                magi2._ensure(label, release)
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[cmd.index("--comfy-port") + 1], "8188")
                self.assertEqual("--keep-loaded" in cmd, not release)
                ctx.enter_context(patch.object(sys, "argv", cmd[cmd.index("--home") - 1:]))
                with redirect_stdout(io.StringIO()):
                    mgr.main()
                ensure.assert_called_once_with(ROOT, {"name": "runtime"}, vram_mode=expected,
                                               keep_loaded=not release)

    def test_invalid_mode_or_switch_makes_no_subprocess(self):
        with patch.object(magi2.subprocess, "run") as run:
            for args in (("unknown", True), ("自动", "false")):
                with self.assertRaises(ValueError):
                    magi2._ensure(*args)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
