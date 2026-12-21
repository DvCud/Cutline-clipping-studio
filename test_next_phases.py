import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import bilingual
import install_runtime as installer
import moment_quality
import speech_engine
import voice_profile


class NextPhases(unittest.TestCase):
    def test_language_boundaries(self):
        samples=range(40*16000)
        with patch.object(app.highlights,'regions',return_value=[(0,19),(21,39)]):
            parts=list(speech_engine.language_windows(samples,'auto'))
            self.assertEqual([a for a,_ in parts],[0,20*16000])
            self.assertEqual(sum(len(p) for _,p in parts),len(samples))
            self.assertEqual(len(list(speech_engine.language_windows(samples,'hi'))),1)

    def test_separation_budget_and_lips(self):
        self.assertEqual(bilingual.overlap_regions([(0,.75),(.7,1.4),(3,4),(5,5.3)]),[(0,1.4),(3,4)])
        words=[(.5,.7,'yes')]
        args=(words,[(.5,.7),(.9,.7)],[(0,1,0)],[(0,1)])
        self.assertFalse(voice_profile.filter_words(*args,[],[(0,1)]))
        self.assertFalse(voice_profile.filter_words(*args,[.6],[]))
        self.assertEqual(voice_profile.filter_words(*args,[.6],[(0,1)]),words)

    def test_refill(self):
        words=[(i,i+.5,str(i)) for i in range(20)]
        rows=[(score,offset,None,0,20,group) for score,offset,group in
              [(10,0,words),(9,500,words),(1,800,words[::-1])]]
        self.assertEqual(app.shortlist([],rows,2),[rows[0],rows[2]])

    def test_potential(self):
        words=[(i,i+.8,w) for i,w in enumerate('How did we win? We finally won the clutch!'.split())]
        strong=moment_quality.assess(words,10,.8,.9)
        self.assertEqual(strong['sharePotential']['level'],'High')
        self.assertEqual(moment_quality.assess(words+[(10,11,'but')],11)['sharePotential']['bonus'],0)

    def test_install_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            live=root/'.runtime'
            live.mkdir()
            (live/'old').touch()
            with self.assertRaises(OSError):installer.activate(root,root/'missing')
            self.assertTrue((live/'old').exists())
            stage=root/'stage'
            stage.mkdir()
            installer.activate(root,stage)
            self.assertTrue((root/'.runtime-previous/old').exists())
            live.rename(stage)
            installer.recover(root)
            self.assertTrue((live/'old').exists())
