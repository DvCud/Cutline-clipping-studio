import json,tempfile,unittest,time
from pathlib import Path
from datetime import datetime
from unittest.mock import Mock,patch
import app,signals,studio,library
import av

class Studio(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.config=self.root/'test.json'
        self.p=library.folder_for(self.root,'abcdef','Test',datetime.now())/'20261218-101010-123456.mp4'
        self.p.touch()
        self.meta=dict(title='Valorant | Watch Party',start=32,excerpt='What just happened?')
        studio.write(self.p,self.meta)
        self.data=dict(studio.suggest(self.meta),file=self.p.name,due=1)

    def test_schedule(self):
        send=Mock()
        self.assertIn('#Valorant',self.data['tags'])
        studio.save(self.root,self.data,self.config)
        studio.tick(self.root,self.config,send)
        send.assert_not_called()
        self.assertEqual(library.read_meta(self.p)['social']['status'],'Ready')
        self.data.update(target='postiz')
        self.config.write_text('{"channel":"test"}')
        with self.assertRaises(ValueError): studio.save(self.root,self.data,self.config)
        self.data.update(confirmed=True)
        studio.save(self.root,self.data,self.config)
        for _ in range(2): studio.tick(self.root,self.config,send)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs['expected'],'test')

    def test_failure_no_retry(self):
        self.config.write_text('{"channel":"test"}')
        self.data.update(target='postiz',confirmed=True)
        studio.save(self.root,self.data,self.config)
        send=Mock(side_effect=TimeoutError)
        for _ in range(2): studio.tick(self.root,self.config,send)
        send.assert_called_once()
        self.assertIn('retrying',library.read_meta(self.p)['social']['status'])

    def test_cut(self):
        app.ff('-f','lavfi','-i','testsrc2=size=180x320:rate=10','-f','lavfi','-i','sine=frequency=660',
               '-t','5','-c:v','libx264','-c:a','aac',self.p)
        s='00:00:02,000 --> 00:00:03,000\nHello\n\n'
        self.p.with_suffix('.srt').write_text('1\n'+s)
        self.p.with_suffix('.en.vtt').write_text('WEBVTT\n\n'+s.replace(',','.'))
        data=dict(file=self.p.name,start=.5,end=4.5,split=2.5,zoom=1.2,x=.4,y=.6)
        names=studio.edit(self.root,data,app.ff)
        self.assertEqual(len(names),2)
        for i,name in enumerate(names):
            p=self.p.parent/name
            with av.open(str(p)) as stream:
                self.assertAlmostEqual(stream.duration/1e6,2,delta=.15)
                self.assertTrue(stream.streams.audio)
            self.assertEqual(library.read_meta(p)['start'],32.5+i*2)
        self.assertIn('00:00:00.000 --> 00:00:00.500',(self.p.parent/names[1]).with_suffix('.en.vtt').read_text())
        self.assertEqual(library.read_meta(self.p),self.meta)
        with self.assertRaises(RuntimeError): studio.edit(self.root,data,Mock(side_effect=RuntimeError))
        self.assertEqual(len(library.snapshot(self.root)['clips']),3)

    def test_scene_and_heat(self):
        app.ff('-f','lavfi','-i','color=black:s=160x90:d=4:r=4','-vf',"negate=enable='gte(t,2)'",'-g','4',self.p)
        w=signals.scan(app.FF,self.p,0,4)
        self.assertGreater(max(w),.2)
        w=signals.scan(app.FF,self.root/'missing',100,30,[dict(start_time=109,end_time=114,value=1)])
        self.assertGreater(signals.bonus(w,5,15),signals.bonus(w,15,29))

    def test_chat(self):
        counts=signals.active.counts=signals.Counter({0:2,1:1})
        self.addCleanup(signals.end_chat)
        line=b'{"replayChatItemAction":{"actions":[{"addChatItemAction":{}}],"videoOffsetTimeMsec":"12000"}}\n'
        signals.count_chat(line*14,counts)
        self.assertGreater(signals.engagement(app.np.zeros(20),0)[10],.2)

    def test_diversity(self):
        def item(score,offset,text): return (score,offset,None,0,30,[(0,1,text)])
        a=item(5,0,'valorant clutch round winning')
        b=item(4.9,500,'valorant clutch round winning')
        c=item(4.8,1000,'entirely different subject matter')
        with patch.object(app.highlights,'content_score',return_value=0):
            self.assertEqual(app.shortlist([], [a,b,c],2),[a,c])
