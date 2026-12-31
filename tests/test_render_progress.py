import importlib.util
import io
import os
from unittest.mock import patch
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location("timing",Path(__file__).resolve().parents[1]/"render_progress.py")
timing=importlib.util.module_from_spec(spec)
spec.loader.exec_module(timing)
job=dict(width=480,height=848,source_fps=25,steps=2,seed=42)
header="[MAGI2-LAB] 480x848 fps=25.00 duration=15.000 steps=2 seed=42 refs=0x0\n"
forward="[MAGI2-LAB] forward spark=1\n"
lines=header+forward+"[MAGI2-LAB] step 1/2 127.676 s\n"+forward+"[MAGI2-LAB] step 2/2 130.243 s\n"


class TimingTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        (self.home/"logs").mkdir()
        self.log=self.home/"logs"/"tela_8912_test.log"
        self.log.write_text(lines, "utf8")
        self.p=timing.Sampling(job)
        self.p.stream=None
        self.events=[]
        self.p.send=self.events.append

    def test_owned_log_only(self):
        state={"pid":297,"log":str(self.log)}
        (self.home/"service.json").write_text(json.dumps(state),"utf8")
        self.assertEqual(timing.managed_log(self.home,state),self.log.resolve())
        self.assertIsNone(timing.managed_log(self.home,{"pid":2}))
        state["log"]=str(self.home/"service.json")
        (self.home/"service.json").write_text(json.dumps(state),"utf8")
        self.assertIsNone(timing.managed_log(self.home,state))

    def test_live_r2_tail_skips_old_runs_and_flushes_last_line(self):
        with patch.object(timing.shutil, "get_terminal_size", return_value=os.terminal_size((120, 25))), self.assertLogs("dapao-TELA",level="INFO") as log:
            with self.p.watch(self.log):
                with self.log.open("a",encoding="utf8") as fh:
                    fh.write(lines+"[MAGI2-LAB] audio-decode")
        self.assertEqual(self.p.seconds,[127.676,130.243])
        self.assertEqual([e["phase"] for e in self.events],["sample","sample","decode","audio"])
        self.assertEqual(self.events[-1]["elapsed"],257.919)
        self.assertTrue(any("127.68 秒" in x for x in log.output))
        self.assertTrue(any("2/2 步" in x for x in log.output))

    def test_rejects_other_requests(self):
        for line in (lines.replace("seed=42","seed=43")+lines).splitlines():
            self.p.line(line)
        self.assertEqual(self.events,[])

    def test_no_data_no_fabricated_time(self):
        with self.p.watch(None):
            pass
        self.assertEqual(self.events,[])
        with self.p.watch(self.home/"missing.log",new_file=True):
            pass
        self.assertEqual(self.events,[])

    def test_first_pass_cli(self):
        p=timing.Sampling(dict(job,source_fps=12.5))
        p.send=self.events.append
        with p.watch(self.home/"sampler.log",new_file=True):
            (self.home/"sampler.log").write_text(lines.replace("25.00","12.50"),"utf8")
        self.assertEqual(p.seconds,[127.676,130.243])

    def test_duplicate_and_out_of_order_events(self):
        for line in (header+forward+"[MAGI2-LAB] step 2/2 12 s\n"+"[MAGI2-LAB] step 1/2 3 s\n"*2).splitlines():
            self.p.line(line)
        self.assertEqual(self.p.seconds,[3])
        self.assertEqual(self.events[-1]["completed"],1)
    def test_manager_stderr_replaces_row_and_closes_once(self):
        stream = io.StringIO()
        stream.sync_write = stream.write
        with patch.object(timing.sys, "stderr", stream):
            p = timing.Sampling(job)
        with p.watch(self.log):
            with self.log.open("a", encoding="utf8") as fh:
                fh.write(lines + "[MAGI2-LAB] video-decode")
        text = stream.getvalue()
        self.assertEqual(text.count("\r"), 3)
        self.assertEqual(text.count("\n"), 1)
        self.assertIn(" 50%|", text)
        self.assertIn("100%|", text)
        self.assertIn("127.68", text)
        self.assertIn("257.92", text)
        self.assertTrue(text.endswith("\n"))

    def test_cancel_does_not_complete_bar(self):
        stream = io.StringIO()
        self.p.stream = stream
        with self.assertRaises(InterruptedError):
            with self.p.watch(self.log):
                with self.log.open("a",encoding="utf8") as fh:
                    fh.write(header + forward + "[MAGI2-LAB] step 1/2 2.5 s\n"*2)
                raise InterruptedError()
        self.assertNotIn("100%", stream.getvalue())
        self.assertTrue(stream.getvalue().endswith("\n"))
        self.assertEqual(self.p.seconds, [2.5])

    def test_closed_stream_keeps_step_events(self):
        self.p.stream = io.StringIO()
        self.p.stream.close()
        for line in lines.splitlines():
            self.p.line(line)
        self.assertEqual(self.p.seconds, [127.676, 130.243])
        self.assertEqual(self.events[-1]["phase"], "decode")
