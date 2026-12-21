import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent/'.runtime'))
import numpy as np
import dialogue,lipsync,voice_profile as vp


class Profiles(unittest.TestCase):
    word=[(.8,1.1,'hello')]

    def test_fusion(self):
        def run(scores,active=(),turns=(),uncertain=()):
            return vp.filter_words(self.word,scores,turns,uncertain,active)
        strong=[(.7,.65),(1.45,.56)]
        self.assertEqual(run(strong),self.word)
        self.assertEqual(run([(.7,.45)]),[])
        self.assertEqual(run([(.7,.45)],[.9]),self.word)
        self.assertEqual(run([(.7,.11)],[.9]),[])
        self.assertEqual(run(strong,[.9],[(0,1,0),(1,2,1)]),[])
        self.assertEqual(run(strong,[.9],uncertain=[(.9,1.1)]),[])
        self.assertEqual(lipsync.select(None,None,0,2,self.word,dict(voiceMatches=strong)),self.word)

    def test_profile_lifecycle(self):
        v=np.eye(1,256)[0]
        with tempfile.TemporaryDirectory() as tmp,patch.object(vp,'ROOT',Path(tmp)),patch.object(dialogue,'load'),patch.object(dialogue,'_embed',True),patch.object(dialogue,'windows',return_value=[(i,v) for i in range(10)]):
            def manage(action):
                return vp.manage(None,'kick.com/one',dict(action=action),lambda *a:bytes(16000*4*10),lambda a:[])
            self.assertTrue(manage('save')['saved'])
            np.testing.assert_allclose(vp.read('kick.com/one'),v)
            self.assertTrue(manage('improve')['saved'])
            with patch.object(dialogue,'windows',return_value=[(i,np.eye(256)[1]) for i in range(10)]):
                with self.assertRaises(ValueError):manage('improve')
            np.testing.assert_allclose(vp.read('kick.com/one'),v)
            self.assertIsNone(vp.read('twitch.tv/one'))
            self.assertFalse(manage('remove')['saved'])
            self.assertIsNone(vp.read('kick.com/one'))

    def test_reject_inconsistent(self):
        with self.assertRaises(ValueError):vp.centroid(np.eye(256)[:12])

    def test_single_voice_reuses_windows(self):
        v=np.eye(1,256)[0]
        matches=[]
        with patch.object(dialogue,'_embed',True),patch.object(dialogue,'windows',return_value=[(.7,v)]):
            self.assertEqual(dialogue.voices(None,[],v,matches),([],None))
        self.assertEqual(matches,[(.7,1.)])

    def test_balanced_recordings(self):
        a,b=np.eye(256)[:2]
        c=.8*a+.6*b
        np.testing.assert_allclose(vp.combine([[a]*20,[c]*8]),dialogue.unit(a+c),atol=1e-6)
        with self.assertRaises(ValueError):vp.combine([[a]*10,[b]*10])
        with self.assertRaises(ValueError):vp.combine([[a]*10])

    def test_bad_replacement_preserves_profile(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(vp,'ROOT',Path(tmp)):
            v=np.eye(1,256)[0]
            vp.save('sample',v)
            with self.assertRaises(ValueError):vp.save('sample',np.zeros(256))
            np.testing.assert_array_equal(vp.read('sample'),v)
