import unittest
import app
import dialogue as d
import quality_gate as q
import numpy as np


class DialogueTests(unittest.TestCase):
    def test_clusters_need_support(self):
        x=np.eye(3)[[0,0,0,1,1,1,2]]
        self.assertEqual(sorted(map(sorted,d.clusters(x))),[[0,1,2],[3,4,5]])

    def test_soft_masks(self):
        clock=np.arange(4*16000)/16000
        tone1=np.sin(2*np.pi*250*clock)
        tone2=np.sin(2*np.pi*1200*clock)
        x=(tone1*(clock<2.5)+tone2*(clock>1.5)).astype('float32')
        profile=(np.array([.5,1.,3.,3.5]),np.array([[1,.05],[1,.05],[.05,1],[.05,1]]))
        (_,left),(_,right)=d.separate(x,profile)
        np.testing.assert_allclose(x,left+right,atol=1e-5)
        self.assertGreater(np.std(left[:16000]),5*np.std(right[:16000]))
        self.assertGreater(np.std(right[-16000:]),5*np.std(left[-16000:]))
        self.assertFalse(d.separate(x,(np.array([1]),np.array([[1.,0.]]))))

    def test_context(self):
        base=[(0,.3,'Go'),(.4,.9,'RedTeam'),(1,1.2,'you'),(1.3,1.5,'won')]
        alt=base[:1]+[(.4,.6,'Red'),(.6,.9,'Team')]+base[2:]
        self.assertEqual(d.consensus(base,alt,[])[0],alt)
        self.assertEqual(d.consensus(base,[(1,1.1,'wrong')],[])[0],base)
        self.assertEqual(d.consensus(base,[],[])[0],base)

    def test_confidence(self):
        turns=[(i,i+1,i%2) for i in range(7)]
        result=d.confidence(dict(score=90,reasons=[],reject=False),.66,turns,0,7)
        self.assertLess(result['score'],75)
        self.assertEqual(result['agreement'],66)
        self.assertIn('Rapid speaker changes',result['reasons'])
        self.assertEqual(d.clipped_turns(turns,1,4,[(2,3)]),[[0,1,1],[1,2,1]])

    def test_trim(self):
        lines=[(0,1,'Before'),(15,16,'this.'),(16.3,16.8,'Wow!'),(18,20,'Done.')]
        self.assertEqual(d.reaction_start(lines,0,24,[(18,.8)])[1],lines[2:])
        for events in ([],[(18,.25)],[(2,.85),(18,.97)]):
            self.assertEqual(d.reaction_start(lines,0,24,events),(0,lines))

    def test_expression(self):
        static=[(i,.5,.5,.25,.04,.12,.35) for i in range(5)]
        self.assertEqual(q.reaction_scores(static),[])
        self.assertTrue(q.reaction_scores(static+[(5,.5,.5,.25,.04,.2,.5)]))
