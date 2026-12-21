import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
import app,bilingual as b,speech_review as review
import numpy as np


class Bilingual(unittest.TestCase):
    def test_sentence_context(self):
        w=[(0,.2,'mai'),(.2,.4,'game'),(.4,.7,'me'),(.7,1,'hoon')]
        self.assertEqual([s for _,_,s in review.sentences(w)],['Main','game','mein','hoon.'])
        w=[(0,.3,'kaun'),(.4,.6,'aa'),(.6,.8,'raha'),(.8,1,'he')]
        self.assertEqual(review.sentences(w)[-1][2],'hai?')

    def test_separation_safety(self):
        signal=np.random.default_rng(4).normal(0,.05,32000).astype('float32')
        self.assertIs(b.isolate(signal,None,[(.5,1.35)]),signal)
        with patch.object(b,'SEP',Mock()),patch.object(b,'split',return_value=[signal,-signal]),patch.object(b.dialogue,'windows',return_value=[(.5,np.array([.6]))]):
            np.testing.assert_array_equal(b.isolate(signal,np.ones(1),[(.5,1.35)]),signal)
        def embedding(track,spans):
            return [(.5,np.array([.9 if track is not signal else .1]))]
        with patch.object(b,'SEP',Mock()),patch.object(b,'split',return_value=[signal,-signal]),patch.object(b.dialogue,'windows',side_effect=embedding):
            clean=b.isolate(signal,np.ones(1),[(.5,1.35)])
            np.testing.assert_array_equal(clean[:8000],signal[:8000])
            np.testing.assert_allclose(clean[8500:15000],-signal[8500:15000],atol=.0001)

    def test_optional_model(self):
        w=NS(word=' hello',start=0,end=.5,probability=.9)
        seg=NS(no_speech_prob=.1,avg_logprob=-.3,words=[w])
        m=Mock()
        m.transcribe.return_value=([seg],None)
        conf,langs=[],[]
        self.assertEqual(b.decode(m,np.zeros(16000),conf,langs),[(0,.5,'hello')])
        self.assertEqual(langs,['hi'])
        self.assertEqual(conf,[(0,.9)])

    def test_skip_duplicate_retry(self):
        attempts=[]
        m=Mock()
        m.transcribe.return_value=([],None)
        review.rescue(m,np.zeros(32000,dtype='float32'),[],[(.1,1.8)],[],attempts)
        self.assertEqual(attempts,[(.1,1.8)])

    def test_prime_fallback_cached(self):
        fallback=NS()
        with patch.object(app,'model',None),patch.object(b,'available',return_value=True),patch.object(app.speech_engine,'load_model',return_value=fallback) as loader:
            app.prepare_models(True)
            app.prepare_models(True)
            loader.assert_called_once_with(hinglish=True)
            self.assertIs(app.model,fallback)

    def test_default_does_not_load_prime(self):
        self.assertIn('prime',app.personalization.OPTIONS['language'])
        self.assertEqual(app.personalization.DEFAULT['language'],'auto')
        with patch.object(app,'model',None),patch.object(b,'available',return_value=True),patch.object(app.speech_engine,'load_model',return_value=NS()) as loader:
            app.prepare_models()
            loader.assert_called_once_with()
