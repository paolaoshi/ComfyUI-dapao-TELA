from pathlib import Path
from unittest.mock import patch
import importlib,json,sys,tempfile,types,unittest

p=types.ModuleType("quick_test")
p.__path__=[str(Path(__file__).resolve().parents[1])]
sys.modules[p.__name__]=p
q=importlib.import_module("quick_test.quick")
media=importlib.import_module("quick_test.media")
cond=importlib.import_module("quick_test.conditioning")


class Quick(unittest.TestCase):
    def setUp(self):
        api=types.SimpleNamespace(InputImpl=types.SimpleNamespace(VideoFromFile=lambda name:name))
        stub=patch.dict(sys.modules,{"comfy_api.latest":api})
        stub.start();self.addCleanup(stub.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        (self.home/'dapao-tela.json').write_text('{"checkpoint":"m"}')
        self.s=q.DapaoTelaMagi2Generate().settings(42,6,True,"自动",True)[0]
        self.plan=self.s["dapao_stage"]
        self.v=q.DapaoTelaMagi2Video()
        self.args=[220,q.ref.AUTO,"ref.safetensors","adapter.safetensors"]

    def ident(self,file=None,**changes):
        return q.generation_id(self.home,dict(self.plan,**changes),dict(prompt="hello"),file,None,[])

    def test_identity(self):
        k=self.ident()
        self.assertEqual(k,self.ident(vram_mode='高显存',auto_release=False))
        for change in (dict(seed=74),dict(steps=7),dict(use_lora=False)):
            self.assertNotEqual(k,self.ident(**change))
        file=self.home/"first.png"
        file.write_bytes(b'first')
        k2=self.ident(file)
        self.assertNotEqual(k,k2)
        file.write_bytes(b'changed')
        self.assertNotEqual(k2,self.ident(file))

    def test_cold_then_refine(self):
        ident='20261231_103000_896x512_s42_76d5f048'
        base=self.home/(ident+"_base.mp4")
        meta=dict(id=ident,kind="latent",width=896,height=512,seed=42,fps=12.5)
        j=dict(self.plan,key='b'*64,signature=self.ident(),source_fps=12.5)
        with patch.object(q.magi2,'_service_dir',return_value=self.home),patch.object(q,"generate",return_value=(base,meta)) as gen,patch.object(q,"refine",return_value=(self.home/"result.mp4",dict(width=1920,height=1080))) as finish:
            self.assertEqual(self.v.produce({"dapao_stage":j},*self.args)["ui"]["stage"],["base"])
            finish.assert_not_called()
            self.args[0]=120
            self.assertEqual(self.v.produce({"dapao_stage":j},*self.args)["ui"]["stage"],["refine"])
            self.assertEqual(finish.call_args.args[3],120)
            finish.side_effect=RuntimeError("saved")
            with self.assertRaisesRegex(RuntimeError,"saved"):
                self.v.produce({"dapao_stage":j},*self.args)
            gen.assert_called_once()
            q.index_path(self.home,j["signature"]).write_text("{}")
            with self.assertRaises(ValueError):self.v.produce({"dapao_stage":j},*self.args)
            gen.assert_called_once()

    def test_no_service_or_encoding_on_cache_hit(self):
        with patch.dict(sys.modules,{'comfy_execution.graph':types.SimpleNamespace(ExecutionBlocker=lambda _:None)}),patch.object(q.magi2,'_service_dir',return_value=self.home),patch.object(q,"lookup",return_value=dict(id="already")),patch.object(cond,'prepare_condition') as enc,patch.object(q.magi2,'_ensure') as start:
            for fps in (12.5,25):
                out=media.DapaoTelaMagi2Media().route("智能识别","生成声音","{}","test",896,512,10,fps,server=self.s)
                self.assertTrue(out[1]["dapao_stage"]["reuse"])
            start.assert_not_called()
            enc.assert_not_called()

    def test_shape(self):
        self.assertEqual(q.output_shape(896,512,12.5,q.ref.AUTO)[2],(1920,1080))
        self.assertEqual(q.output_shape(1280,720,25,q.ref.AUTO)[2],(1920,1080))
        self.assertEqual(q.output_shape(448,256,25,q.ref.AUTO)[2],(960,544))
        self.assertEqual(q.output_shape(768,432,25,q.ref.DOUBLE)[2],(1536,864))
        with self.assertRaises(ValueError):q.output_shape(592,336,25,q.ref.AUTO)

    def test_explicit_output_sizes(self):
        for w,h,expected in [(480,848,(1080,1920)),(848,480,(1920,1080)),(512,896,(1080,1920)),
                             (480,480,(1080,1080)),(640,480,(1440,1080)),(480,640,(1080,1440))]:
            for fps in (12.5,25):
                base,internal,visible=q.output_shape(w,h,fps,q.ref.FHD)
                self.assertEqual(visible,expected)
                self.assertTrue(all(d%16==0 for d in internal))
                self.assertTrue(all(2.08 <= n/b <= 2.17 for n,b in zip(internal,base)))
                if w==480 and h in (848,640):
                    self.assertEqual(base[0],512)
                if w==480 and h==848:
                    self.assertEqual((base,internal),((512,896),(1088,1920)))
                if w==848 and h==480:
                    self.assertEqual((base,internal),((896,512),(1920,1088)))
        self.assertEqual(q.output_shape(480,848,25,q.ref.TRAINED)[2],(1024,1808))
        self.assertEqual(q.output_shape(480,848,25,q.ref.DOUBLE)[2],(960,1696))
        self.assertEqual(q.output_shape(720,1280,25,q.ref.FHD)[0],(512,896))
        self.assertEqual(q.OUTPUT_METHODS["自动"],q.ref.AUTO)
        self.assertEqual(q.OUTPUT_METHODS["保留画面边缘"],q.ref.TRAINED)
        self.assertIsNot(q.DapaoTelaMagi2Refine.VALIDATE_INPUTS("w","l","bad"),True)

    def test_studio_inputs_no_external_slots(self):
        fake=importlib.import_module("quick_test.vendor.tela_nodes").TelaAdvancedOptions
        choices=importlib.import_module("quick_test.choices")
        with patch.object(q.DapaoTelaMagi2Studio,"_options",return_value=fake),patch.object(choices,"menus",return_value={}):
            spec=q.DapaoTelaMagi2Studio.INPUT_TYPES()
        self.assertEqual(spec["required"]["width"][1]["default"],848)
        self.assertEqual(spec["required"]["height"][1]["default"],480)
        self.assertEqual(spec["required"]["fps"][1]["default"],25)
        self.assertFalse({"server","advanced","first_override","guide_override","extra_refs","phase"} &
                         (set(spec["required"])|set(spec["optional"])))

    def test_enabled_refines_fresh_and_cached_original(self):
        choices=importlib.import_module("quick_test.choices")
        fake=importlib.import_module("quick_test.vendor.tela_nodes").TelaAdvancedOptions
        ident='20261231_103000_896x512_s42_76d5f048'
        base=self.home/(ident+'_base.mp4')
        base.write_bytes(b'test')
        record=dict(id=ident,kind="latent",width=896,height=512,seed=42,fps=12.5)
        params=dict(mode='智能识别',track='生成声音',assets='{}',prompt='hello',width=896,height=512,seconds=1.0,fps=12.5,
                    seed=42,steps=6,use_lora=True,vram_mode="自动",auto_release=True,spark_enabled=True,spark_topk=.25,
                    lora_strength=1.,**choices.DEFAULTS)
        studio=q.DapaoTelaMagi2Studio()
        refiner=q.DapaoTelaMagi2Refine()
        def media_out(*args,**kwargs):
            return (None,{"dapao_stage":dict(self.plan,key="c"*64,signature=self.ident())},None,None,None,"ok")
        with patch.object(q.magi2,"_prepare_studio") as prepare, patch.object(q.magi2,"_service_dir",return_value=self.home),patch.object(q.ref,"output_dir",return_value=self.home), \
             patch.object(choices,"resolve",return_value={}),patch.object(studio,"_options",return_value=fake), \
             patch.object(media.DapaoTelaMagi2Media,"route",side_effect=media_out), \
             patch.object(q,"generate",return_value=(base,record))as gen, \
             patch.object(q,"refine",return_value=(self.home/"refined.mp4",dict(width=1920,height=1080)))as refine:
            first=studio.prepare(**params)["result"]
            prepare.assert_called_once_with(self.home)
            self.assertFalse(first[1]["reused"])
            # The native bypass omits the refinement node. An enabled node always runs.
            self.assertEqual(refiner.run(*first,220,q.ref.FHD,"ref","lora")["ui"]["stage"],["refine"])
            refine.assert_called_once()
            second=studio.prepare(**params)["result"]
            self.assertTrue(second[1]["reused"])
            self.assertEqual(refiner.run(*second,120,q.ref.FHD,"ref","lora")["ui"]["stage"],["refine"])
            self.assertEqual(refine.call_count,2)
            self.assertEqual([call.args[3] for call in refine.call_args_list],[220,120])
            gen.assert_called_once()

    def test_per_run_switch_cannot_replace_executable_or_unrelated_parameters(self):
        cmd=["tela.exe","--checkpoint","A","--vram-budget","2gb","--lora","v3:1:branch","--port","8912"]
        changed=list(cmd)
        changed[6]="v4:0.8:branch"
        self.assertTrue(q.mgr.model_switch(cmd,changed))
        for index in (0,1,3,7,8):
            args=list(changed)
            args[index]="not-a-model"
            self.assertFalse(q.mgr.model_switch(cmd,args))
