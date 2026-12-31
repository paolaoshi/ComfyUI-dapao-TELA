from pathlib import Path
import sys,types,unittest,importlib,tempfile,copy,json
from unittest.mock import patch
R=Path(__file__).resolve().parents[1]
p=types.ModuleType("test_stages");p.__path__=[str(R)]
sys.modules[p.__name__]=p
ref=importlib.import_module("test_stages.refinement")
media=importlib.import_module("test_stages.media")
nodes=importlib.import_module("test_stages.magi2")


class StageTests(unittest.TestCase):
    def setUp(self):
        self.g={"18":{"class_type":"DapaoTelaMagi2AutoStart","inputs":{}},
                "21":{"class_type":"DapaoTelaMagi2Media","inputs":{"server":["18",0]}},
                "24":{"class_type":"DapaoTelaMagi2Refiner","inputs":{"options":["21",1]}},
                "15":{"class_type":"TelaVideoRender","inputs":{"server":["18",0],"size":["21",3],"advanced":["21",1],
                                                               "prompt":["21",2],"frames":["21",4],"audio":"generate","seed":13,"steps":6}}}
    def test_resolution_and_fps(self):
        for p,base,native,visible in [(ref.PORTRAIT,(512,896),(1088,1920),(1080,1920)),
                                      (ref.LAND,(896,512),(1920,1088),(1920,1080)),
                                      (ref.FOLLOW,(480,720),(1024,1536),(1024,1536))]:
            self.assertEqual(ref.draft_spec(p,480,720,15),(*base,189))
            self.assertEqual(ref.dimensions(*base,ref.AUTO),(native,visible))
            self.assertEqual(ref.dimensions(*base,ref.TRAINED),(native,native))
            self.assertEqual(ref.dimensions(*base,ref.DOUBLE),((base[0]*2,base[1]*2),)*2)
        self.assertEqual(ref.draft_spec(ref.LAND,480,720,4)[2],49)
        self.assertRaises(ValueError,ref.draft_spec,ref.FOLLOW,2048,2048,30)
    def test_hd_presets_use_matched_ratio(self):
        for preset,source,visible in [(ref.LAND720,(592,336),(1280,720)),(ref.PORTRAIT720,(336,592),(720,1280))]:
            self.assertEqual(ref.draft_spec(preset,896,512,15),(*source,189))
            self.assertEqual(ref.dimensions(*source,ref.AUTO),(visible,visible))
            self.assertEqual(ref.dimensions(*source,ref.HD),(visible,visible))
            self.assertNotEqual(ref.dimensions(*source,ref.TRAINED),(visible,visible))
            self.assertEqual(ref.dimensions(*source,ref.DOUBLE)[0],tuple(2*i for i in source))
    def test_hd_direct_landscape_and_portrait(self):
        self.assertEqual(ref.SIZES[:3],[ref.AUTO,ref.TRAINED,ref.DOUBLE])
        for shape in [(896,512),(848,480),(640,352),(608,336)]:
            self.assertEqual(ref.dimensions(*shape,ref.HD),((1280,720),)*2)
            self.assertEqual(ref.dimensions(*shape[::-1],ref.HD),((720,1280),)*2)
    def test_hd_prevents_stretch_or_downscaling(self):
        for shape in [(480,720),(512,512),(0,320),(1280,720),(720,1280),(1920,1088)]:
            self.assertRaises(ValueError,ref.dimensions,*shape,ref.HD)
    def test_max_and_min_duration(self):
        for seconds in [1+i*.5 for i in range(59)]:
            f=ref.draft_spec(ref.PORTRAIT,0,0,seconds)[2]
            self.assertEqual(f%4,1)
            self.assertLessEqual(abs(f/12.5-seconds),.161)
            self.assertTrue(1<=f/12.5<=30)
        self.assertEqual(ref.dimensions(320,512,ref.AUTO)[0],(672,1088))
    def test_skip_original_renderer(self):
        blocked=type("Blocked",(),{"__init__":lambda self,x:None})
        with patch.dict(sys.modules,{'comfy_execution.graph':types.SimpleNamespace(ExecutionBlocker=blocked)}),patch.object(nodes,'_ensure') as start:
            server,release=nodes.DapaoTelaMagi2AutoStart().start(graph_prompt=self.g,node_id='18',phase=ref.REFINE)
            self.assertIsInstance(release,blocked)
            a=media.DapaoTelaMagi2Media()
            self.assertEqual([],a.check_lazy_status("智能识别","锁定整轨",first_override=None,server=server))
            outputs=a.route('智能识别','锁定整轨','NOT JSON','',16,16,0,25,server=server)
            self.assertIsInstance(outputs[3],blocked)
            self.assertEqual(outputs[1]["dapao_stage"]["phase"],"finish")
            start.assert_not_called()
    def test_unsafe_graph(self):
        def plan():return ref.make_stage(self.g,"18",ref.DRAFT,ref.PORTRAIT,"自动",True)
        self.assertEqual(plan()["seed"],13)
        self.g['15']['inputs']['frames']=50
        self.assertRaises(ValueError,plan)
        self.g['15']['inputs']['frames']=['21',4]
        del self.g['24']
        self.assertRaises(ValueError,plan)
    def test_cache_is_explicit_and_verified(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);name="20261231_095501_512x896_s42_bbcceeff"
            folder=home/"refiner_cache"/name;folder.mkdir(parents=True)
            for n in ("source.safetensors","condition.bin","base.mp4"):(folder/n).write_bytes(b'test')
            m=dict(id=name,fps=12.5,version=1,preview=name+"_base.mp4",files={f.name:ref.file_hash(f) for f in folder.iterdir()})
            (folder/"take.json").write_text(json.dumps(m))
            self.assertEqual([name],ref.available(home))
            self.assertEqual(m,ref.take_record(home,name)[1])
            (folder/"take.json").write_text(json.dumps(dict(m,preview="../bad.mp4")))
            self.assertRaises(ValueError,ref.take_record,home,name)
            (folder/"take.json").write_text(json.dumps(m))
            for n in (ref.CHOOSE,'../'+name,'','test.mp4'):
                self.assertRaises(ValueError,ref.take_record,home,n)
            (folder/'source.safetensors').write_bytes(b'bad')
            self.assertRaises(ValueError,ref.take_record,home,name)
    def test_limits(self):
        for key in ['--prompt=abc','input=a','--lora=x','--output=text']:
            self.assertRaises(ValueError,ref.base_options,{'extra_options':[key]})
        self.assertEqual(ref.base_options({'spark':'off'})['spark'],'off')
        self.assertRaises(ValueError,ref.base_options,{'shift':'bad'})
    def test_direct_path_does_not_touch_weights(self):
        with patch.object(ref,'_models',side_effect=AssertionError('loaded')):
            self.assertEqual(ref.DapaoTelaMagi2Refiner().process({},'',220,ref.AUTO,'','')['ui']['stage'],['direct'])
