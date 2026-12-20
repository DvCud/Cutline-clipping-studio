import unittest
from unittest.mock import patch
import app, coverage_check, framing, gaming_speech, captions

class PhaseNine(unittest.TestCase):
    def test_aside(self):
        words='Look how they won the match. Hey chat stop spamming now'.split()
        lines=[(i,i+.7,w) for i,w in enumerate(words)]
        _,end,kept,issues=coverage_check.refine(lines,0,12,[])
        self.assertEqual(len(kept),6)
        self.assertLess(end,6.1)
        self.assertFalse(issues)

    def test_cliffhanger(self):
        lines=[(i,i+.5,w) for i,w in enumerate('We made it to the finals but'.split())]
        self.assertIn('Incomplete thought',coverage_check.refine(lines,0,8,[])[3])

    def test_pause(self):
        lines=[(1,2,'Hi'),(10,11,'Bye')]
        regions=[(0,2),(10,12)]
        cuts=coverage_check.quiet_cuts(lines,regions,0,12)
        self.assertEqual(len(cuts),1)
        self.assertAlmostEqual(coverage_check.retime(lines,cuts)[1][0],2.56)
        self.assertFalse(coverage_check.quiet_cuts(lines+[(4,5,'Quiet')],regions,0,12))
        self.assertFalse(coverage_check.quiet_cuts(lines,[(0,2),(4,12)],0,12))

    def test_facecam_memory_requires_evidence(self):
        frames=app.np.random.default_rng(7).integers(0,255,(9,100,150,3),dtype='uint8')
        seen=[[(.5,.5,.4,.1)]]*3+[[]]*17
        with patch.object(framing,'faces',side_effect=seen):
            self.assertEqual(framing.small_camera(frames,'bl')[0],'bl')
        with patch.object(framing,'faces',return_value=[]):
            self.assertIsNone(framing.small_camera(frames,'bl'))
        with patch.object(framing,'faces',return_value=[(.5,.5,.4,.1)]):
            self.assertIsNone(framing.small_camera(frames,'bl'))

    def test_hindi_first(self):
        from types import SimpleNamespace as Item
        seen=[]
        class Engine:
            def transcribe(self,audio,**kwargs):
                seen.append(kwargs['language'])
                return [Item(words=[Item(start=i,end=i+.4,word=w) for i,w in enumerate('bhai ye kya hai'.split())])],None
        self.assertTrue(gaming_speech.decode(Engine(),app.np.zeros(5*16000)))
        self.assertEqual(seen,['hi'])
        self.assertEqual(captions.channel_spelling([(0,1,'Neo')],'Movie')[0][2],'Neo')
    def test_complete_hindi_without_punctuation(self):
        words=[(0,1,'Why?'),(13,14,'Please.'),(16,17,'hum'),(17,18,'saath'),(18,19,'hain')]
        self.assertEqual(coverage_check.finish(words,0,20),(20,words))
        self.assertEqual(coverage_check.report(words,0,20,[]),[])

    def test_cut_timeline(self):
        m=dict(start=12,removedPauses=[[3,6],[10,14]])
        self.assertEqual(app.studio.source_span(m,4,9),19)
        self.assertEqual(m['sourceEnd'],28)
        self.assertEqual(m['removedPauses'],[[3,7]])

    def test_incomplete_translation(self):
        self.assertTrue(captions.open_translation([(0,.4,"We"),(.5,1,"are")]))
        self.assertFalse(captions.open_translation([(0,.4,"We"),(.5,1,"are"),(1,2,"ready.")]))
    def test_translation_at_video_end(self):
        from types import SimpleNamespace
        segment=SimpleNamespace(start=18,end=20,text="We are yours")
        lines=captions.spread([segment],19.2)
        self.assertEqual(lines[-1][2],"yours")
        self.assertAlmostEqual(lines[-1][1],19.2)
    def test_preserve_action(self):
        audio=app.np.ones(8*16000)
        regions=[(0,1),(6,8)]
        self.assertEqual(coverage_check.pause_regions(audio,regions),[(0,8)])
        audio[16000:6*16000]=0
        self.assertEqual(coverage_check.pause_regions(audio,regions),regions)
        self.assertEqual(coverage_check.pause_regions(audio,regions,[0,0,.8,0,0,0]),[(0,8)])

    def test_sustained_pause(self):
        words=[(i,i+.6,t) for i,t in enumerate('We all won the match'.split())]
        self.assertTrue(coverage_check.settled(words,6,[(0,4.6)]))
        self.assertFalse(coverage_check.settled(words,6,[(0,5.9)]))
        self.assertFalse(coverage_check.settled(words+[(5,5.2,'but')],7,[]))
