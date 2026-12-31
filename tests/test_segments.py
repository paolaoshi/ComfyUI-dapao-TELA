import unittest,importlib,sys,types
from pathlib import Path
p=types.ModuleType("seq_test");p.__path__=[str(Path(__file__).resolve().parents[1])];sys.modules[p.__name__]=p
seq=importlib.import_module('seq_test.segments')
ref=importlib.import_module('seq_test.refinement')

class Sequence(unittest.TestCase):
 def test_exact(self):
  a=seq.frame_plan(15,25,5)
  self.assertEqual([(t['start'],t['skip'],t['count'],t['native'])for t in a],[(0,0,125,126),(125,1,125,130),(250,1,125,130)])
 def test_odd(self):
  for rate in (12.5,25):
   for t in (1,4.5,6.5,11,15,24,59.5,60):
    for size in [2,3,5,10]:
     parts=seq.frame_plan(t,rate,size)
     self.assertAlmostEqual(sum(x['count']for x in parts)/rate,t,delta=.041)
     self.assertTrue(all(x['count']+x['skip']<=x['native']-int(rate==25) for x in parts))
 def test_prompts(self):
  plan=seq.frame_plan(10,25,5)
  self.assertEqual(seq.scripts('A',plan,25),['A','A'])
  self.assertEqual(seq.scripts('C\n【第1段】\nA\n【第2段】\nB',plan,25),['C\n\nA','C\n\nB'])
  self.assertRaises(ValueError,seq.scripts,'【第1段】\nA',plan,25)
  a,b=seq.scripts("全局\n01｜0.00–4.00秒\n开头\n02｜4.00–6.00秒\n连招\n03｜6.00–10.00秒\n结尾\n【声音】\n无音乐",plan,25)
  self.assertNotIn('结尾',a);self.assertIn('开头',a)
  self.assertIn('4.00–5.00秒',a);self.assertIn('0.00–1.00秒',b)
  self.assertIn('无音乐',a);self.assertIn('无音乐',b)
  self.assertNotIn('开头',b)
 def test_protocol(self):
  self.assertEqual(seq.MODE,ref.STAGES[3])
  self.assertRaises(ValueError,seq.frame_plan,61,25,5)


class ShotPlanning(unittest.TestCase):
 def setUp(self):
  self.p="【动作】\n01｜0.00–4.25秒\n前景\n02｜4.25–5.20秒\n第一特写\n03｜5.20–9.65秒\n连招\n04｜9.65–11.55秒\n双人特写\n05｜11.55–15秒\n结尾"
 def plan(self,p,refs=True,enable=True):
  return seq.shot_plan(p,15,25,5,4,enable,refs)
 def test_no_split_faces(self):
  ps=self.plan(self.p)
  self.assertEqual([p['start']for p in ps],[0,130,241])
  self.assertEqual([p['count']for p in ps],[130,111,134])
  self.assertEqual([p['skip']for p in ps],[0,0,0])
  self.assertEqual([p['shot_cut']for p in ps],[False,True,True])
  a,b,c=seq.scripts(self.p,ps,25)
  self.assertIn("第一特写",a);self.assertNotIn("第一特写",b)
  self.assertNotIn("双人特写",b);self.assertIn("双人特写",c);self.assertNotIn("连招",c)
  self.assertNotIn("延续首帧",c);self.assertNotIn("承接首帧",c)
  movie=importlib.import_module('seq_test.movie')
  self.assertEqual([(q['first'],q['stop'])for q in movie.chunks(ps,375)],[(0,130),(130,241),(241,375)])
 def test_legacy_and_unambiguous_shot_labels(self):
  old=seq.frame_plan(15,25,5,4)
  for p in ["一镜到底\n"+self.p,"英文 single take\n"+self.p,self.p.replace("5.20–9.65","5.9–9.65"),"0–4.8秒\n起身\n4.8–15秒\n行走","文生","【第1段】\n转身\n"+self.p]:
   self.assertEqual(self.plan(p),old,p)
  self.assertEqual(self.plan(self.p,False),old)
  self.assertEqual(self.plan(self.p,True,False),old)
 def test_mixed(self):
  ps=self.plan("01｜0–5.1秒\n起身\n02｜5.1–15秒\n行走")
  self.assertEqual([(p['pre'],p['post'],p['skip'])for p in ps],[(0,0,0),(0,4,0),(4,0,5)])
  self.assertTrue(all(p['native']>=p['count']+p['skip']+p['post'] for p in ps))
 def test_fps(self):
  for rate in (12.5,25):
   for size in range(2,11):
    ps=seq.shot_plan(self.p,15,rate,size,4,True,True)
    self.assertEqual(sum(p['count']for p in ps),int(15*rate+.5))
    self.assertTrue(all(0<p['count']<=10*rate for p in ps))
    self.assertTrue(all(0<=p['skip'] and p['native']>=p['count']+p['skip']+p.get('post',0) for p in ps))
