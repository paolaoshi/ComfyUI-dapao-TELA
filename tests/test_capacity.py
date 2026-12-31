import importlib,unittest,sys,types,shutil,tempfile,subprocess,hashlib
from pathlib import Path
p=types.ModuleType("cap_test");p.__path__=[str(Path(__file__).resolve().parents[1])];sys.modules[p.__name__]=p
a=importlib.import_module("cap_test.capacity")
m=importlib.import_module("cap_test.media")
class ReferenceBudget(unittest.TestCase):
 def test_estimate_limit(self):
  total=a._target_rows(848,480,15,25)
  self.assertEqual(total,151702)
  self.assertGreater(a._target_rows(1280,720,15,25),262143)
  for secs in ([],[30,30]):
   self.assertEqual(a.budget(total,"test",4,secs,[(1792,17)],'auto')['cap'],1792)
   self.assertLess(a.budget(total,"test",4,secs,[(1792,64)],'auto')['cap'],1792)
   self.assertEqual(a.budget(total,"",4,secs,[(1792,64)],'keep')['cap'],1792)
   self.assertLess(a.budget(total,"",50,secs,[],'auto')['remaining'],0)
  with self.assertRaises(ValueError):a.budget(total,'',1,[],[],'invalid')
 def test_grid(self):
  for w,h in [(1280,720),(720,1280),(768,768),(1920,1080),(900,600)]:
   for grid in (256,448,896,1623):
    x,y=a.bounds(w,h,grid)
    self.assertLessEqual(x*y,grid*256);self.assertEqual(x%16+y%16,0)
    self.assertAlmostEqual(x/y,w/h,delta=.05*w/h)
 @unittest.skipUnless(shutil.which('ffmpeg'),'requires ffmpeg')
 def test_temporary_and_ordered(self):
  with tempfile.TemporaryDirectory() as tmp:
   d=Path(tmp);f=d/'test.mp4';out=d/'clips';out.mkdir()
   subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=25','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','2','-c:v','libx264','-preset','ultrafast','-c:a','aac',str(f)],check=True)
   before=hashlib.sha256(f.read_bytes()).hexdigest()
   spec,_=m._references([('video',f,f)])
   for mode in ("keep","auto","quarter"):
    proc,label=a.preprocess(spec,out,d,"镜头",848,480,15,25,None,mode)
    self.assertEqual(spec['groups'][0]['video_path'],str(f))
    item=proc['groups'][0];self.assertEqual(item['audio_path'],str(f))
    if mode=='quarter':
     file=Path(item['video_path']);self.assertNotEqual(f,file)
     w,h=a.dimensions(file);self.assertLessEqual(w*h,448*256)
     self.assertLess(abs(m._probe(file)[0]-2),.1)
    else:self.assertEqual(item['video_path'],str(f))
   self.assertEqual(before,hashlib.sha256(f.read_bytes()).hexdigest())
