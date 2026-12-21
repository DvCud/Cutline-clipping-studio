import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import export_check
import speech_review
import voice_profile


class GuardTests(unittest.TestCase):
    def test_timing_and_punctuation(self):
        words=[(0,.2,'head'),(.25,.5,'shot!')]
        self.assertEqual(speech_review.polish(words,'BGMI'),[(0,.5,'headshot!')])
        self.assertEqual(speech_review.polish(words,'news'),words)
        separated=[(0,.2,'head.'),(.25,.5,'shot!')]
        self.assertEqual(speech_review.polish(separated,'gaming'),separated)

    def test_teammate_and_gap(self):
        words=[(.4,.6,'me'),(1.05,1.1,'reply'),(3.2,3.3,'gap')]
        scores=[(.45,.7),(.96,.6),(1.8,.12),(2.5,.15),(3.2,.7)]
        turns=[(0,1,0),(1,3,1)]
        self.assertEqual(voice_profile.filter_words(words,scores,turns,[],[.5,1.07,3.25]),words[:1])

    def test_invalid_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'master.mp4'
            app.ff('-f','lavfi','-i','color=size=720x1280:rate=10','-t','1','-c:v','libx264',p)
            export_check.verify(p,1,audio=False)
            with self.assertRaises(export_check.InvalidExport):export_check.verify(p,1)
            with self.assertRaises(export_check.InvalidExport):export_check.verify(p,4,audio=False)
            p.write_bytes(p.read_bytes()[:120])
            with self.assertRaises(export_check.InvalidExport):export_check.verify(p,1,audio=False)

    def test_failed_export_preserves_original(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app.performance,'nvenc',return_value=False):
            dest=Path(tmp)/'original.mp4'
            dest.write_bytes(b'original')
            with patch.object(app,'ff',side_effect=lambda *args:args[-1].write_bytes(b'broken')):
                with self.assertRaises(export_check.InvalidExport):
                    app.render('source',0,3,[],dest)
            self.assertEqual(dest.read_bytes(),b'original')
            self.assertEqual(list(Path(tmp).iterdir()),[dest])
