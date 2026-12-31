import sys,types,importlib,unittest,hashlib,json,tempfile
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
p=types.ModuleType("movie_test");p.__path__=[str(root)];sys.modules[p.__name__]=p
mod,seams,ref,media=[importlib.import_module('movie_test.'+x)for x in ('movie','seams','refinement','media')]
class MoviePass(unittest.TestCase):
 def test_offsets(self):
  for sizes in [[125,125,125],[124,127,124],[1,2,60],[52,50,5],[125]*12]:
   rows=mod.chunks([dict(count=n)for n in sizes],sum(sizes))
   indices=[]
   for p in rows:
    self.assertEqual(p['padded']%4,1)
    self.assertEqual(p['first']%2,0)
    self.assertEqual(len(range(p['first'],p['stop'],2)),p['raw'])
    self.assertGreaterEqual((p['padded']-1)*2+1,p['trim']+p['count'])
    indices.extend(range(p['first']+p['trim'],p['first']+p['trim']+p['count']))
   self.assertEqual(list(range(sum(sizes))),indices)
 def test_sources(self):
  with tempfile.TemporaryDirectory() as d,patch.object(seams,'folder',return_value=Path(d)):
   dest=Path(d);key='20261231_101858_37aa7663';a=dest/key;a.mkdir()
   parts=[]
   for i in range(3):
    f=a/f'part_{i+1:02d}.mp4';f.write_bytes(bytes([i]))
    parts.append(dict(file=f.name,start=i*125,count=125,sha256=ref.file_hash(f)))
   main=dest/(key+'_1280x720_3parts_s42.mp4');main.write_bytes(b'original')
   (a/'record.json').write_text(json.dumps(dict(id=key,version=1,complete=True,frames=375,fps=25,filename=main.name,sha256=ref.file_hash(main),done=parts)))
   (a/'plan.json').write_text(json.dumps(dict(parts=parts)))
   (a/'join.log').write_text('')
   row=key+'_1280x720_cut4_aa55aa55';cut=dest/(row+'.mp4');cut.write_bytes(b'repaired')
   (a/(row+'.json')).write_text(json.dumps(dict(filename=cut.name,source=key,sha256=ref.file_hash(cut),clips=parts)))
   self.assertEqual(mod.catalog(),[key,row])
   self.assertEqual(mod.movie_input(row)[1],cut)
   self.assertEqual(mod.movie_input(key)[1],main)
   cut.write_bytes(b'wrong')
   self.assertRaises(ValueError,mod.movie_input,row)
   self.assertRaises(ValueError,mod.movie_input,'../'+key)
 def test_no_sampling(self):
  with patch.dict(sys.modules,{'comfy_execution.graph':types.SimpleNamespace(ExecutionBlocker=lambda x:'stop')}):
   server={'dapao_stage':{'phase':'movie'}}
   node=media.DapaoTelaMagi2Media()
   self.assertEqual([],node.check_lazy_status('智能识别','锁定整轨',server=server,guide_override=None))
   self.assertEqual(node.route('智能识别','锁定整轨','bad data','',0,0,0,25,server=server)[1]['dapao_stage']['phase'],'movie')
   with patch.object(mod,'finish',return_value='only-movie')as job,patch.object(ref,'_home',return_value='home'):
    actual=ref.DapaoTelaMagi2Refiner().process(server,ref.CHOOSE,220,ref.AUTO,'w','l','selected')
    self.assertEqual(actual,'only-movie');job.assert_called_once_with('home','selected',220,'w','l')
 def test_compiles(self):
  p=root/'refine_worker.py';compile(p.read_text('utf8'),str(p),'exec')