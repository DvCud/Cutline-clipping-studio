import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/".runtime"))
import lipsync


class LipSync(unittest.TestCase):
    words=[(0,.3,'main'),(.4,.7,'hoon'),(1,1.3,'team'),(1.4,1.7,'chat')]
    turns=[(0,1,0),(1,2,1)]

    def test_only_visible_speaker(self):
        self.assertEqual(lipsync.matched(self.words,self.turns,[.15,.5,1.2]),self.words[:2])

    def test_tie_and_missing(self):
        for motion in ([],[.1,.5,1.1,1.5]):
            self.assertEqual(lipsync.matched(self.words,self.turns,motion),[])
        self.assertEqual(lipsync.select(None,None,0,2,self.words,{}),[])

    def test_static_or_jump(self):
        self.assertEqual(lipsync.motion([(0,.4,.5,.3,.06),(.08,.4,.5,.3,.06),
            (.16,.9,.5,.3,.1),(.5,.9,.5,.3,.01)]),[])
        self.assertEqual(len(lipsync.motion([(0,.4,.5,.3,.01),(.08,.4,.5,.3,.08)])),1)

    def test_subtle_lip_contour(self):
        start=(0,.4,.5,.3,.009,.08)
        self.assertEqual(len(lipsync.motion([start,(.08,.4,.5,.3,.017,.087)])),1)
        self.assertEqual(lipsync.motion([start,(.08,.4,.5,.3,.017,.079)]),[])

    def test_competing_voices(self):
        from dialogue import mark_uncertain
        uncertain=[]
        mark_uncertain(([1.5,2.5],[[.49,.47],[.6,.24]]),uncertain)
        self.assertEqual(uncertain,[(1.125,1.875)])
        self.assertEqual(lipsync.matched(self.words,[(0,2,0)],[.1,.5,1.2,1.5],uncertain),self.words[:2])

    def test_overlap_at_edge_of_word(self):
        turns=[(0,2,0),(1.26,2,1)]
        self.assertEqual(lipsync.matched(self.words,turns,[.1,.5,1.2,1.5]),self.words[:2])
