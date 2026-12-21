import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import app
import coverage_check
import live_review as review
import performance
import numpy as np


class LiveReviewTests(unittest.TestCase):
    def test_lead_in_and_setup(self):
        exchange=[(15,21),(22,28)]
        self.assertEqual(review.conversation([(1,2)]+exchange,30),exchange)
        setup=[(1,6)]+exchange
        self.assertEqual(review.conversation(setup,30),setup)

    def test_ambiguous_speaker(self):
        turns=[(0,3,0),(3,6,1),(6,9,0),(9,12,1)]
        audio=np.full(12*16000,.1,dtype='float32')
        self.assertIsNone(review.foreground(audio,turns))
        audio[3*16000:6*16000]*=.2
        audio[9*16000:]*=.2
        self.assertEqual(review.foreground(audio,turns),0)
        self.assertIsNone(review.foreground(audio,turns[:2]))

    def test_cross_talk(self):
        words=[(.5,.7,'yes'),(.9,1.1,'mixed'),(1.3,1.5,'other'),(2.2,2.5,'maybe')]
        self.assertEqual(review.select(words,[(0,1,0),(1,2,1),(2,3,0)],0,[(2.3,2.4)]),words[:1])

    def test_hallucination_and_clock(self):
        def word(a,text):
            return NS(word=text,start=a,end=a+.2,probability=.8)
        def segment(words):
            return NS(words=words,no_speech_prob=.1,avg_logprob=-.1)
        engine=NS(transcribe=lambda *a,**k:([segment([word(.4,'hello'),word(3,'noise')]),
                                             segment([word(.4,'fake')]*8)],None))
        confidence=[]
        result=review.decode(engine,np.zeros(6*16000,dtype='float32'),[(1,2),(5,6)],confidence)
        self.assertEqual([w[2] for w in result],['hello'])
        self.assertAlmostEqual(result[0][0],1.2)
        self.assertEqual(len(confidence),1)

    def test_hindi_script_is_not_an_english_consonant_run(self):
        terms=['\u092e\u0948\u0902','\u0906\u091c','\u0938\u0947','\u092f\u0939','\u0915\u0930','\u0930\u0939\u093e','\u0939\u0942\u0901']
        words=[NS(word=w,start=.2+i*.3,end=.4+i*.3,probability=.75) for i,w in enumerate(terms)]
        segment=NS(words=words,no_speech_prob=.02,avg_logprob=-.3)
        engine=NS(transcribe=lambda *a,**k:([segment],None))
        result=review.decode(engine,np.zeros(4*16000,dtype='float32'),[(0,3)],[])
        self.assertGreaterEqual(len(result),6)

    def test_no_mid_word_cut(self):
        self.assertFalse(coverage_check.quiet_cuts([(1,3,'trailing')],[(0,2),(6,10)],0,10))

    def test_memory_budget(self):
        with patch.object(performance,'parallel',return_value=True),patch.object(performance,'free_vram',side_effect=[300,900,None]):
            self.assertFalse(performance.allow_lookahead())
            self.assertTrue(performance.allow_lookahead())
            self.assertTrue(performance.allow_lookahead())
