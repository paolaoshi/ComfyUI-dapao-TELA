"""CPU checks for the mode selector. No web or video session."""
from pathlib import Path
import json
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import media as m


class SelectionTests(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.root = Path(base.name).resolve()
        stub = types.SimpleNamespace(get_input_directory=lambda:str(self.root))
        mock = patch.dict(sys.modules, {"folder_paths":stub})
        mock.start()
        self.addCleanup(mock.stop)
        for item in ("f.png","v.mp4","a.wav"):
            (self.root/item).touch()

    def choose(self, groups, first=False):
        return m._selected(m.MODES[3 if first else 2],m.TRACKS[0],
                           json.dumps(dict(first="f.png", items=groups)),False,False,None)[2]

    def test_disabled_ignored(self):
        result=m._selected(m.MODES[0],m.TRACKS[0],"not JSON",False,False,None)
        self.assertEqual(result, (None,None,[]))
        self.assertEqual(len(self.choose([dict(kind="audio",file="a.wav"),
                    dict(kind="image",file="missing.png",enabled=False)])),1)

    def test_limit(self):
        for kind,name,limit in (("image","f.png",50),("video","v.mp4",10),("audio","a.wav",10)):
            items=[dict(kind=kind,file=name)]*limit
            self.assertEqual(len(self.choose(items,True)),limit)
            with self.assertRaises(ValueError):
                self.choose(items+items[:1])

    def test_group_order_and_pairing(self):
        items = [dict(kind="audio",file="a.wav"),dict(kind="video",file="v.mp4",sound="original"),
                 dict(kind="video",file="v.mp4",sound="mute"),
                 dict(kind="video",file="v.mp4",sound="replace",dub="a.wav")]
        groups=self.choose(items)
        self.assertEqual([str(x[2].name) if x[2] else None for x in groups],[None,"v.mp4",None,"a.wav"])
        with patch.object(m,"_probe",return_value=(3,True,2)):
            s,_=m._references(groups)
            self.assertEqual([list(z) for z in s["groups"]],[["audio_path"],["video_path","audio_path"],
                    ["video_path"],["video_path","audio_path"]])

    def test_duration_boundaries(self):
        v=dict(kind="video",file="v.mp4")
        a=dict(kind="audio",file="a.wav")
        with patch.object(m,"_probe",return_value=(30,True,2)):
            m._references(self.choose([v,v,a,a]))
            for items in ([v,v,v],[a,a,a]):
                with self.assertRaises(ValueError):
                    m._references(self.choose(items))
        for duration in (1.96,30.04):
            with patch.object(m,"_probe",return_value=(duration,True,0)):
                spec,receipt=m._references(self.choose([dict(v,sound="original")]))
                self.assertNotIn("audio_path", spec["groups"][0])
                self.assertIn("静音",receipt[0])
        for duration in (1.8,30.5):
            with patch.object(m,"_probe",return_value=(duration,True,2)):
                with self.assertRaises(ValueError):
                    m._references(self.choose([v]))

    def test_missing_or_unsafe(self):
        for path in ("../f.png","https://server/f.png","missing.png"):
            with self.assertRaises(ValueError):
                self.choose([dict(kind="image",file=path)])
        with self.assertRaises(ValueError):
            self.choose([])

    def test_lazy_inputs(self):
        n=m.DapaoTelaMagi2Media()
        optional=dict(extra_refs=None,guide_override=None,first_override=None)
        self.assertEqual(n.check_lazy_status(m.MODES[0],m.TRACKS[0],**optional),[])
        self.assertEqual(set(n.check_lazy_status(m.MODES[3],m.TRACKS[1],**optional)),set(optional))
