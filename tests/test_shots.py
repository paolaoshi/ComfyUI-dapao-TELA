"""Offline timing, first-frame routing, caching and independent Refiner dispatch."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

pkg=types.ModuleType("shot_test")
pkg.__path__=[str(Path(__file__).resolve().parents[1])]
sys.modules[pkg.__name__]=pkg
shots=importlib.import_module("shot_test.shots")
q=importlib.import_module("shot_test.quick")
media=importlib.import_module("shot_test.media")
choices=importlib.import_module("shot_test.choices")
first=dict(file="one.png",prompt="低头看书")
second=dict(file="two.png",prompt="抬眼微笑",at=9.67)


class ShotTests(unittest.TestCase):
    def test_cut_hits_nearest_frame_and_prompts_do_not_leak(self):
        rows=shots.schedule([first,second],15,25,"两位都在排练室")
        self.assertEqual([(p["start"],p["count"]) for p in rows],[(0,242),(242,133)])
        self.assertEqual(rows[1]["prompt"],"两位都在排练室\n\n抬眼微笑")
        self.assertNotIn("微笑",rows[0]["prompt"])

    def test_auto_cuts_between_pins(self):
        rows=shots.schedule([first,first,dict(second,at=4),first],7,25,"")
        self.assertEqual([r["count"] for r in rows],[50,50,38,37])
        self.assertEqual(sum(r["count"] for r in rows),175)

    def test_12fps_padding_cannot_make_shots_short(self):
        rows=shots.schedule([first,second],15,12.5,"scene")
        self.assertEqual(sum(p["count"] for p in rows),188)
        for p in rows:
            n=round(p["duration"]*12.5)
            self.assertGreaterEqual(n,p["count"])
            self.assertEqual((n-1)%4,0)

    def test_invalid_inputs_stop_before_render(self):
        for rows in ([],[first],[first,dict(second,at=.03)],[first,dict(second,at=4),dict(first,at=3)],
                     [first,dict(second,at=15)],[first,dict(second,at=float("nan"))],
                     [first,dict(second,prompt="ref_2")],[first,dict(second,prompt="")]):
            with self.assertRaises(ValueError):
                shots.schedule(rows,15,25,"",1)

    def test_shared_reference_and_per_shot_cache(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            (home/'dapao-tela.json').write_text('{}')
            data=dict(version=1,page='shots',shots=[dict(first),dict(second)],items=[
                dict(file="views.png",kind="image",enabled=True)])
            stub=types.SimpleNamespace(InputImpl=types.SimpleNamespace(VideoFromFile=lambda x:x))
            m=types.SimpleNamespace(throw_exception_if_processing_interrupted=lambda:None)
            studio=q.DapaoTelaMagi2Studio()
            refine=q.DapaoTelaMagi2Refine()
            fake=importlib.import_module('shot_test.vendor.tela_nodes').TelaAdvancedOptions
            seen=[]; generated=[]; merged=[]; refined=[]
            def route(mode,track,assets,prompt,width,height,seconds,fps,**kw):
                a=json.loads(assets)
                self.assertEqual(media._resolve_mode(mode,track,assets),'首帧＋多模态')
                self.assertEqual([v['file'] for v in a['items']],['views.png'])
                self.assertNotIn('shots',a)
                seen.append((a['first'],prompt))
                job=dict(signature=q._hash([a,prompt,seconds]),key='c'*64,first=a['first'])
                return None,{'dapao_stage':job},None,None,None,'ok'
            def generate(home,job,node_id):
                generated.append(job['first'])
                ident='20261231_103000_480x848_s42_'+str(len(generated)).zfill(8)
                path=home/(ident+'_base.mp4')
                path.write_bytes(b'shot')
                return path,dict(id=ident,width=480,height=848,fps=25,kind='video',seed=42,frames=250)
            def merge(home,sources,w,h,rate,name,fade):
                merged.append([(s['count'],s['skip']) for s in sources])
                file=home/name;file.write_bytes(b'movie')
                return file
            def finish(home,record,*args):
                self.assertEqual(record['kind'],'video')
                refined.append(record['id'])
                return home/'finished.mp4',dict(width=1080,height=1920,frames=250)
            def run():
                return studio.prepare(mode="智能识别",track="生成声音",assets=json.dumps(data),prompt="ref_1 只借造型",
                    width=480,height=848,seconds=15,fps=25,seed=42,steps=6,use_lora=True,vram_mode="自动",
                    auto_release=True,spark_enabled=True,spark_topk=.25,lora_strength=1.,**choices.DEFAULTS)["result"]
            with patch.dict(sys.modules,{"comfy_api.latest":stub,"comfy.model_management":m}),\
                 patch.object(q.magi2,"_prepare_studio"), patch.object(q.magi2,"_service_dir",return_value=home),patch.object(q.ref,"output_dir",return_value=home),\
                 patch.object(choices,"resolve",return_value={}),patch.object(studio,"_options",return_value=fake),\
                 patch.object(media,"_local_file",side_effect=lambda name,*args:home/name),patch.object(media,"_check_image"),\
                 patch.object(media.DapaoTelaMagi2Media,"route",side_effect=route),patch.object(q,"generate",side_effect=generate),\
                 patch.object(shots,"_merge",side_effect=merge),patch.object(q,"refine",side_effect=finish):
                a=run()
                self.assertEqual(generated,['one.png','two.png'])
                self.assertEqual(merged,[[(242,0),(133,0)]])
                self.assertFalse(a[1]["reused"])
                b=run()
                self.assertTrue(b[1]["reused"])
                self.assertEqual(len(merged),1)
                self.assertEqual(refine.run(*b,220,q.ref.FHD,'ref','lora')['ui']['stage'],['refine'])
                self.assertEqual(len(set(refined)),2)
                self.assertEqual(merged[0],merged[1])
                data['shots'][1]['prompt']='微微偏头'
                c=run()
                self.assertFalse(c[1]['reused'])
                self.assertEqual(generated,['one.png','two.png','two.png'])
                self.assertNotIn('低头',seen[-1][1])
