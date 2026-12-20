import unittest
from threading import Event
from unittest.mock import patch
from pathlib import Path
import app, captions, quality_gate as q
import numpy as np


class QualityTests(unittest.TestCase):
    def test_non_speech(self):
        sample=np.arange(16000*12)/16000
        music=np.sin(2*np.pi*85*sample)*.25
        noise=np.random.default_rng(317).normal(0,.1,len(sample))
        for x,expected in ((music,'music'),(noise,'noise')):
            spans=q.classify(x,[])
            self.assertTrue(all(k==expected for a,b,k in spans))
            self.assertEqual(q.windows(12,[],spans),[])
            self.assertEqual(q.classify(x,[(0,12)]),[])

    def test_isolate(self):
        spans=[(i,i+2,'music') for i in range(0,12,2)]
        self.assertEqual(q.windows(20,[(14,20)],spans),[(13.62,20)])
        self.assertTrue(q.assess([(4,5,'noise')],0,20,[(14,20)],spans)['reject'])

    def test_repeated_letters(self):
        tokens='ABT BPR DTT ABT CFT DTX GGT AXT'.split()
        lines=[(i*.3,i*.3+.2,w) for i,w in enumerate(tokens)]
        self.assertTrue(q.assess(lines,0,3,[(0,3)],[])['reject'])
        self.assertEqual(q.clean(lines,[]),[])
        self.assertFalse(q.suspicious('a good shot from the left and another'.split()))

    def test_weak_confidence(self):
        lines=[(i,i+.8,w) for i,w in enumerate('one two three four five six'.split())]
        self.assertTrue(q.assess(lines,0,6,[(0,6)],[],[(i,.13) for i in range(6)])['reject'])
        self.assertFalse(q.assess(lines,0,6,[(0,6)],[],[(i,.95) for i in range(6)])['reject'])

    def test_reaction(self):
        still=[(i,.5,.5,.3,.01) for i in range(5)]
        self.assertFalse(q.reaction_scores(still))
        events=q.reaction_scores(still+[(5,.5,.5,.3,.17)])
        self.assertGreater(q.reaction_bonus(events,3,7),q.reaction_bonus(events,0,4))

    def test_context(self):
        words=[(i,i+.5,w) for i,w in enumerate('kya hai vet kar'.split())]
        self.assertEqual(captions.contextual(words,'watch party')[2][2],'wait')
        self.assertEqual(captions.contextual(words,'animal hospital')[2][2],'vet')

    def test_parallelism(self):
        started,rendered=Event(),Event()
        def prepare():
            started.set()
            self.assertTrue(rendered.wait(3))
            return 1
        def publish():
            self.assertTrue(started.wait(3))
            rendered.set()
        self.assertEqual(app.overlap_export(publish,prepare,lambda:True),1)
        self.assertIsNone(app.overlap_export(lambda:None,self.fail,lambda:False))

    def test_reject_before_encoder(self):
        job=dict(live=True,title='Example',source='aabbcc',count=0,captionRatings={'0':{'reject':True}})
        with patch.object(app,'render') as render,patch.object(app.library,'folder_for',return_value=Path('.')):
            app.publish([(0,0,None,0,6,[])],job)
            render.assert_not_called()

    def test_live_lookahead_once(self):
        import tempfile
        import threading
        with tempfile.TemporaryDirectory(dir=app.ROOT) as d:
            folder=Path(d)
            first,second,third=[folder/f'{i:06}.mkv' for i in range(3)]
            for p in (first,second,third):p.touch()
            started=threading.Event()
            calls=[]
            def analyze(path,j):
                calls.append(path.name)
                if path==second:started.set()
                j['captionRatings']={'0':dict(score=len(calls)*10)}
                return 7,[(1,0,7,[(0,1,'word')])]
            def publish(batch,j):
                if not j['count']:self.assertTrue(started.wait(3))
                j['count']+=1
                j['lastCut']=j['scanned']
            job=dict(live=True,count=0,limit=2)
            ahead={}
            with patch.object(app,'analyze',analyze),patch.object(app,'publish',publish),patch.object(app.durable,'duplicate',return_value=False):
                app.live_piece(folder,first,job,ahead)
                self.assertEqual(job['captionRatings']['0']['score'],10)
                app.live_piece(folder,second,job,ahead)
            self.assertEqual(calls,[first.name,second.name])
            self.assertEqual(job['count'],2)
            self.assertEqual(job['captionRatings']['0']['score'],20)
            self.assertFalse(ahead)
