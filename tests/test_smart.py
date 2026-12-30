"""Mode selection and clip contracts. No GPU or downloads."""
from pathlib import Path
import sys,json,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import media as m

class TestSmartInputs(unittest.TestCase):
    def resolve(self,**data):
        return m._resolve_mode(m.AUTO,m.TRACKS[0],json.dumps(data))

    def test_routes(self):
        self.assertEqual(self.resolve(),m.MODES[0])
        self.assertEqual(self.resolve(first="x.png"),m.MODES[1])
        for kind in ["video","audio","image"]:
            items=[dict(kind=kind)]
            self.assertEqual(self.resolve(items=items),m.MODES[2])
            self.assertEqual(self.resolve(first="x",items=items),m.MODES[3])

    def test_inactive_page_and_disabled_ignored(self):
        self.assertEqual(self.resolve(items=[dict(file='bad',enabled=False)],
                         other=dict(first='x',items=[dict(kind='audio')])),m.MODES[0])
        self.assertEqual(m._resolve_mode(m.MODES[0],m.TRACKS[0],"bad"),m.MODES[0])

    def test_external_links(self):
        self.assertEqual(m._resolve_mode(m.AUTO,m.TRACKS[0],"{}",first_override=True,
                         extra_refs={"groups":[{}]}),m.MODES[3])
        self.assertEqual(set(m.DapaoTelaMagi2Media().check_lazy_status(m.AUTO,m.TRACKS[0],
                         first_override=None,extra_refs=None,guide_override=None)),{"first_override","extra_refs"})

    def test_invalid_times(self):
        with patch.object(m,'_probe',return_value=(32,True,2)):
            for span in ([0,1.9],[1,32],[-1,4],[2,1],[5,float('nan')],[31,36],[0],None):
                if span is None:
                    self.assertEqual(m._cut(Path('a.mp4'),None,'video',None,'test'),(Path('a.mp4'),''))
                else:
                    with self.assertRaises(ValueError):
                        m._cut(Path('a.mp4'),span,'video',None,'test',reference=True)

    def test_paired_clip_stays_paired(self):
        def cut(path,span,kind,folder,name,**opt):
            return (Path(name+'.mp4'),str(span)) if span else (path,'')
        with patch.object(m,'_cut',side_effect=cut):
            source=Path("movie.mp4")
            assets=json.dumps(dict(items=[dict(enabled=False,clip=[1,2]),dict(clip=[3,6])]))
            groups,_,report=m._segments(m.MODES[2],m.TRACKS[0],assets,[("video",source,source)],None,None)
            self.assertEqual(groups[0][1],groups[0][2])
            self.assertEqual(report,{'source_1.mp4':'[3, 6]'})