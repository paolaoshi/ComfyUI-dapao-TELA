import sys,types,importlib,unittest,tempfile,subprocess,shutil,json,os,hashlib
from unittest.mock import patch
from pathlib import Path
import numpy as np
p=types.ModuleType("seam_test");p.__path__=[str(Path(__file__).resolve().parents[1])];sys.modules[p.__name__]=p
a,b,r,m=[importlib.import_module("seam_test."+x) for x in ['segments','seams','refinement','media']]

def run(args,folder,env,logfile,total):
 with logfile.open('wb')as log:
  resp=subprocess.run(args,cwd=folder,env=env,stdout=log,stderr=subprocess.STDOUT)
 if resp.returncode:raise RuntimeError(logfile.read_text('utf8','replace'))
def gen(file,n,rate):
 subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',f'testsrc2=size=192x112:rate={rate}',
     '-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t',str(n/rate),'-c:v','libx264','-pix_fmt','yuv420p',
     '-c:a','aac',str(file)],check=True)
class SeamTests(unittest.TestCase):
 def test_coverage(self):
  for rate in [12.5,25]:
   for span in [2,5,9]:
    for duration in [1,2,2.5,5,8,15,15.5,28.5,30,59.5,60]:
     for radius in [0,1,4,8,12]:
      ps=a.frame_plan(duration,rate,span,radius)
      self.assertLessEqual(abs(sum(p['count'] for p in ps)/rate-duration),.0401)
      for j,record in enumerate(ps):
       self.assertGreaterEqual(record['native']-int(rate==25),record['skip']+record['count']+record.get('post',0))
       if j:
        self.assertEqual(record.get('pre',0),ps[j-1].get('post',0))
        self.assertEqual(record['skip'],record.get('pre',0)+1)
  self.assertEqual([p['native'] for p in a.frame_plan(15,25,5,4)],[130,138,134])
 def test_window(self):
  ps=a.frame_plan(15,25,5,4)
  first,mid,last=a.scripts('15秒，测试。\n01｜0.00–5.00秒\n动作一\n02｜5–10秒\n动作二\n03｜10–15秒\n动作三',ps,25)
  self.assertIn('动作二',first)
  self.assertTrue(all(x in mid for x in ('动作一','动作二','动作三')))
  self.assertNotIn('动作一',last)
 def test_no_jump(self):
  p={'skip':0,'count':5};q={'skip':2}
  left={i:np.full((80,144,3),10*i,dtype=float) for i in range(8)}
  right={i:np.full((80,144,3),30+10*i,dtype=float) for i in range(6)}
  winner,origin,options=b.candidates(p,q,-2,2,left,right)
  self.assertEqual(winner['offset'],0)
  right[2][:]=255
  winner,origin,options=b.candidates(p,q,-2,2,left,right)
  self.assertGreater(origin['cost'],winner['cost'])
  self.assertNotEqual(winner['offset'],0)
 def test_invalid(self):
  for value in [-1,13,True,2.5]:self.assertRaises(ValueError,b.radius,value)
  for name in ('../x','C:/','bad',None):self.assertRaises(ValueError,b.read_album,name)
 def test_rejoin_ignores_unused_inputs(self):
  with patch.dict(sys.modules,{'comfy_execution.graph':types.SimpleNamespace(ExecutionBlocker=lambda x:'stop')}):
   server={'dapao_stage':{'phase':'rejoin','seam_frames':2}}
   node=m.DapaoTelaMagi2Media()
   self.assertEqual([],node.check_lazy_status('智能识别','锁定整轨',server=server,guide_override=None))
   data=node.route('智能识别','锁定整轨','broken','',128,128,0,25,server=server)
   self.assertEqual(data[1]['dapao_stage']['phase'],'rejoin')
 @unittest.skipUnless(shutil.which('ffmpeg'),'requires ffmpeg')
 def test_all_cuts_exact_video_and_audio(self):
  import av
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)
   for fps in [25,12.5]:
    for margin in [0,4,12]:
     parts=a.frame_plan(15,fps,5,margin)
     for i,spec in enumerate(parts):
      spec.update(file=f'clip{fps}_{margin}_{i}.mp4',raw_frames=spec['native'])
      gen(path/spec['file'],spec['native'],fps)
     first=a._frame('ffmpeg',path/parts[0]['file'],2,192,112)
     self.assertEqual(tuple(first.shape),(1,112,192,3))
     for n in [0,4,12]:
      clips,notes=b.select(path,parts,fps,n)
      self.assertEqual(len(notes),2)
      self.assertEqual(sum(c['count']for c in clips),round(15*fps+.001))
      if n==0:self.assertTrue(all(x['offset']==0 for x in notes))
      if n==4 and margin==4:self.assertEqual([x['range'] for x in notes],[[-4,4],[-4,4]])
      out=path/f'mix{fps}_{margin}_{n}.mp4'
      with patch.object(r,'command_child',side_effect=run):a._join('ffmpeg',path,clips,192,112,fps,out,n)
      with av.open(str(out)) as v:
       self.assertEqual(len(v.streams.audio),1)
       self.assertAlmostEqual(float(v.streams.audio[0].duration*v.streams.audio[0].time_base),sum(c['count'] for c in clips)/fps,delta=.03)
       self.assertEqual(sum(1 for _ in v.decode(video=0)),sum(c['count']for c in clips))
