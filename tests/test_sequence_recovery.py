"""CPU integration harness: replace the GPU renderer/conditioning, keep real FFmpeg and input boundaries."""
import subprocess,unittest,tempfile,shutil,sys,types,importlib,contextlib,json
from pathlib import Path
from unittest.mock import patch
p=types.ModuleType('seq_integration')
p.__path__=[str(Path(__file__).resolve().parents[1])]
sys.modules[p.__name__]=p
a,b,r,cond,mgr,media=[importlib.import_module('seq_integration.'+k)for k in ('segments','seams','refinement','conditioning','runtime_manager','media')]

@unittest.skipUnless(shutil.which('ffmpeg'),'needs FFmpeg')
class ResumeTests(unittest.TestCase):
 def test_failure_resume_repair_does_not_resample(self):
  with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as context:
   path=Path(tmp); home=path/'home';home.mkdir()
   (home/'dapao-tela.json').write_text('{}')
   (home/'conditions').mkdir()
   mgr.write(home/'active_runtime.json',dict(active=dict(name='unittest',reference_format=2,abi=5,sha256=mgr._R2_FILES)))
   context.enter_context(patch.dict(sys.modules,{'comfy':types.ModuleType('comfy'),'comfy.model_management':types.SimpleNamespace(throw_exception_if_processing_interrupted=lambda:None),'folder_paths':types.SimpleNamespace(get_output_directory=lambda:str(path/'out'))}))
   sys.modules['comfy'].model_management=sys.modules['comfy.model_management']
   def wrap(obj,key,value):context.enter_context(patch.object(obj,key,value))
   wrap(mgr,'lock',lambda _:contextlib.nullcontext());wrap(mgr,'fingerprint',lambda _:mgr._R2_FILES)
   wrap(mgr,'bin_dir',lambda *_:home);wrap(mgr,'paths',lambda *x,**kw:(['--vram-budget','2gb','--fps','25','--spark','on','--spark-topk','.25','--steps','6'],{}))
   wrap(r,'_available',lambda _:30000);wrap(r,'_room',lambda *_:None)
   wrap(a,'_rows',lambda *_:2000)
   wrap(a,'_tools',lambda _:'ffmpeg')
   captured=[];attempt=[]
   def encoder(*args,**kwargs):
    f=kwargs.get('first_frame');captured.append(None if f is None else tuple(f.shape))
    return '0'*64
   def render(args,folder,env,log,total):
    if '--offline' in args:
     n=int(args[args.index('--frames')+1]);seed=int(args[args.index('--seed')+1]);attempt.append([seed,n])
     if len(attempt)==2:raise RuntimeError('interruption in part 2')
     args=['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=192x128:rate=25','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t',str(n/25),'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',args[-1]]
    with log.open('wb')as handle:subprocess.run(args,check=True,stdout=handle,stderr=subprocess.STDOUT)
   wrap(r,'command_child',render);wrap(cond,'prepare_condition',encoder)
   plan={'phase':'segments','segment_seconds':5,'seam_frames':4,'seed':42,'steps':6,'use_lora':True,'vram_mode':'自动'}
   def generate():return a.generate(home,plan,"测试镜头",None,None,None,media.TRACKS[0],192,128,15,25,'a','b','c',{})
   with self.assertRaisesRegex(RuntimeError,'part 2'):generate()
   progress=json.loads(next((home/'segment_cache').glob('*/progress.json')).read_bytes())
   self.assertEqual(len(progress['done']),1)
   result=generate()
   self.assertEqual(attempt,[[42,130],[43,138],[43,138],[44,134]])
   self.assertEqual(captured,[None,(1,128,192,3),(1,128,192,3),(1,128,192,3)])
   group=result['subdir'];self.assertIn(group,b.albums())
   folder,record,cfg=b.read_album(group)
   self.assertEqual(record['frames'],375);self.assertEqual(record['resumed'],1)
   self.assertEqual([v['range'] for v in record['cuts']],[[-4,4],[-4,4]])
   orig=r.file_hash(Path(result['result']))
   for amount in [0,2,8]:
    output=b.repair(home,group,amount)
    vid=Path(output['result'][0])
    self.assertNotEqual(vid,Path(result['result']))
    a._probe(vid,192,128,375,25,True)
    self.assertEqual(r.file_hash(Path(result['result'])),orig)
    self.assertEqual(len(attempt),4)
   (folder/'part_01.mp4').write_bytes(b'invalid')
   self.assertRaises(ValueError,b.repair,home,group,4)
