import unittest
from types import SimpleNamespace as NS
import app, speech_review as review, voice_profile as vp
import numpy as np


class Review(unittest.TestCase):
    def test_noise(self):
        noise=np.random.default_rng(4).normal(0,.02,16000).astype('float32')
        fixed=review.suppress(noise,[(.5,.8)])
        self.assertEqual(len(noise),len(fixed))
        self.assertLess(np.std(fixed),np.std(noise))
        self.assertIs(review.suppress(noise,[(0,1)]),noise)

    def test_roman_and_context(self):
        w=[(0,.2,'ek'),(.2,.5,'bar'),(2,3,'klach')]
        self.assertEqual(review.polish(w,'gaming')[-1][2],'clutch')
        self.assertEqual(review.polish(w,'podcast')[1:],
                         [(.2,.5,'baar.'),(2,3,'klach')])

    def test_retry(self):
        extractor=NS(n_samples=480000)
        def run(audio,**opts):
            extractor.n_samples=1
            word=NS(start=.4,end=.9,word='haan',probability=.93)
            return [NS(words=[word],avg_logprob=-.2,no_speech_prob=.05)],None
        e=NS(transcribe=run,feature_extractor=extractor)
        words=review.rescue(e,np.zeros(32000,dtype='float32'),[],[(0,1)],[])
        self.assertEqual(words[0][2],'haan')
        self.assertEqual(extractor.n_samples,480000)

    def test_overlap(self):
        scores=[(.7,.7),(3,.8),(4,.8),(5,.8)]
        w=[(.1,.35,'hello')]
        self.assertEqual(vp.filter_words(w,scores,[],[],[]),w)
        self.assertFalse(vp.filter_words(w,scores,[],[(0,.4)],[]))
        self.assertFalse(vp.filter_words(w,scores,[(0,.5,1)],[],[]))

    def test_transition_needs_lips(self):
        scores=[(.3,.18),(1.05,.7),(1.8,.8)]
        w=[(.85,1.1,'hello')]
        self.assertFalse(vp.filter_words(w,scores,[],[],[]))
        self.assertEqual(vp.filter_words(w,scores,[],[],[.94]),w)
