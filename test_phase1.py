import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import app, captions, highlights, speech_engine

class PhaseOne(unittest.TestCase):
    def test_score_coverage(self):
        broken=[(0,13,'hai?')]
        complete=[(i,i+.7,str(i)) for i in range(13)]
        bad,retry=captions.quality(broken,[(0,13)],13)
        good,again=captions.quality(complete,[(0,13)],13)
        self.assertGreater(good,bad)
        self.assertTrue(retry)
        self.assertFalse(again)
        self.assertLess(next(captions.groups(broken,0,13))[0][1],2)

    def test_retry(self):
        engine=Mock(cutline_full=True)
        engine.detect_language.return_value=('hi',.96,[])
        def response(n):
            words=[SimpleNamespace(start=i,end=i+10/n,word=str(i)) for i in range(n)]
            return ([SimpleNamespace(words=words)],None)
        engine.transcribe.side_effect=[response(1),response(10)]
        with patch.object(highlights,'regions',return_value=[(0,10)]):
            self.assertEqual(len(speech_engine.decode(engine,app.np.zeros(160000))),10)

    def test_diversity(self):
        candidates=[(4,10,45),(3.99,65,101),(3.6,1250,1290)]
        self.assertEqual(highlights.diverse(candidates,2,2000),[candidates[0],candidates[2]])
        self.assertEqual(len(highlights.diverse(candidates,4,2000)),3)
    def test_quiet_speech(self):
        audio=app.np.ones(90*16000,dtype='float32')*.25
        audio[45*16000:]=.012
        with patch.object(highlights,'regions',return_value=[(47,85)]):
            self.assertGreater(highlights.candidates(audio)[0][1],35)
    def test_previous_clips(self):
        items=[(5,60,93),(4,160,193),(3,400,433)]
        self.assertEqual(highlights.fresh(items,[(55,85)],2),items[1:])
        self.assertEqual(len(highlights.fresh(items,[(55,85)],3)),3)
    def test_interruption(self):
        fluent=[(i,i+.8,'word') for i in range(32)]
        split=[w for w in fluent if w[0]<8 or w[0]>21]
        self.assertGreater(highlights.content_score(fluent,32)-highlights.content_score(split,32),3)
    def test_window_recovery(self):
        import kick_replay
        full=[(0,60,'url')]
        with patch.object(kick_replay,'window',side_effect=[kick_replay.Unavailable(),('clip',0)]) as fetch, patch.object(kick_replay,'playlist',return_value=full):
            self.assertEqual(kick_replay.selected_window({'url':'url'},full,5,35,'path',{},'ff'),('clip',0))
            self.assertEqual(fetch.call_count,2)
