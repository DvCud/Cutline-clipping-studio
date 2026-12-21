import tempfile
import unittest
import threading
from datetime import datetime
from pathlib import Path
from unittest.mock import patch, Mock

import app
import durable, library, personalization as prefs, studio


class Memory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=app.ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = durable.Queue(self.root/'prefs.sqlite3')
        mock = patch.object(durable,'db',self.db)
        mock.start()
        self.addCleanup(mock.stop)
        folder = library.folder_for(self.root,'abcdef','Example',datetime.now())
        self.path = folder/'20261219-123456-abc123.mp4'
        self.path.touch()
        self.file = dict(file=self.path.name)
        self.identity = prefs.scope('https://kick.com/example','123')
        studio.write(self.path,dict(source='abcdef',profileKey=self.identity,duration=30))
        self.path.with_suffix('.srt').write_text('1\n00:00:01,000 --> 00:00:03,000\nWow clutch!\n','utf8')

    def read(self):
        return prefs.update(self.root,self.file,False)

    def vote(self,v):
        prefs.update(self.root,dict(**self.file,vote=v),True)

    def test_skip_reason(self):
        def skip(reason):
            prefs.update(self.root,dict(**self.file,vote='skip',reason=reason),True)
            return self.read()
        self.assertFalse(skip('speaker')['weights'])
        with self.assertRaises(ValueError):skip('nonsense')
        learned=skip('long')
        words=[(0,1,'Hello')]
        self.assertGreater(prefs.bonus(learned,words,20),prefs.bonus(learned,words,40))
        self.vote('keep')
        self.assertNotIn('skipReason',library.read_meta(self.path))

    def test_reversible_vote(self):
        self.vote('favorite')
        before = self.read()
        self.assertEqual(before['votes'],dict(favorite=1))
        reaction = [(0,1,'Wow!')]
        question = [(0,1,'Why?')]
        self.assertGreater(prefs.bonus(before,reaction,30),prefs.bonus(before,question,30))
        self.vote('skip')
        after = self.read()
        self.assertEqual(after['votes'],dict(skip=1))
        self.assertLess(prefs.bonus(after,reaction,30),prefs.bonus(after,question,30))
        self.vote('')
        self.assertEqual(self.read()['votes'],{})
        self.assertTrue(self.path.exists())

    def test_validation_and_pause(self):
        self.vote('keep')
        for bad in [dict(seconds=True),dict(seconds=90),dict(layout='foo'),dict(learn=1)]:
            with self.assertRaises(ValueError):
                prefs.update(self.root,dict(**self.file,settings=prefs.DEFAULT|bad),False)
        with self.assertRaises(ValueError):
            self.vote('remove')
        options = dict(prefs.DEFAULT,seconds=24,learn=False,language='hi',layout='bl')
        prefs.update(self.root,dict(**self.file,settings=options),False)
        data = prefs.profile(durable.Queue(self.db.path),library.snapshot(self.root)['clips'],self.identity)
        self.assertFalse(data['weights'])
        self.assertEqual(data['votes'],dict(keep=1))
        self.assertEqual(data['seconds'],24)

    def test_isolation(self):
        self.vote('keep')
        clips = library.snapshot(self.root)['clips']
        self.assertEqual(prefs.for_job(self.db,clips,self.identity,'aaaaaa')['votes'],dict(keep=1))
        for other in ['kick.com/321',prefs.scope('https://twitch.tv/demo','123')]:
            self.assertFalse(prefs.for_job(self.db,clips,other,'abcdef')['votes'])
        studio.write(self.path,dict(source='abcdef',duration=30))
        self.vote('skip')
        clips = library.snapshot(self.root)['clips']
        self.assertTrue(prefs.for_job(self.db,clips,self.identity,'abcdef')['votes'])
        self.assertFalse(prefs.for_job(self.db,clips,self.identity,'aaaaaa')['votes'])

    def test_language_and_length(self):
        engine = Mock()
        engine.transcribe.return_value = ([],None)
        app.speech_engine.decode(engine,app.np.zeros(8000),hint='en')
        self.assertEqual(engine.transcribe.call_args.kwargs['language'],'en')
        engine.detect_language.assert_not_called()
        audio = app.np.ones(100*16000,dtype='float32')
        for length in (24,36,42):
            ranked = app.moments(audio,[],prefs=dict(prefs.DEFAULT,seconds=length))
            self.assertAlmostEqual(max(b-a for _,a,b,_ in ranked),length,delta=.3)
            with patch.object(app.highlights,'regions',return_value=[(0,100)]):
                ranked = app.highlights.candidates(audio,seconds=length)
                self.assertAlmostEqual(max(b-a for _,a,b in ranked),length,delta=.3)

    def test_job_defaults_and_override(self):
        prefs.update(self.root,dict(**self.file,settings=dict(prefs.DEFAULT,layout='bl')),False)
        self.vote('favorite')
        with patch.object(app,'OUT',self.root), patch.object(app.workflow,'event'):
            for mode,expected in [('auto','bl'),('full','full')]:
                job = dict(source='123456',layout=mode)
                app.apply_preferences('https://kick.com/demo',dict(channel_id=123),job)
                self.assertEqual(job['effectiveLayout'],expected)
                self.assertEqual(job['prefs']['votes'],dict(favorite=1))
                self.assertEqual(job['layout'],mode)

    def test_http(self):
        with app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as server:
            host = '127.0.0.1:'+str(server.server_port)
            url = 'http://'+host
            with patch.multiple(app,OUT=self.root,HOST=host):
                threading.Thread(target=server.serve_forever,daemon=True).start()
                try:
                    def post(route,**data):
                        return app.requests.post(url+route,json=self.file|data,headers={'Origin':url},timeout=4)
                    self.assertEqual(post('/feedback',vote='favorite').status_code,200)
                    self.assertEqual(post('/profile').json()['votes'],dict(favorite=1))
                    self.assertEqual(post('/feedback',vote='delete').status_code,400)
                    self.assertEqual(post('/profile',settings=dict(prefs.DEFAULT,focus='story')).json()['focus'],'story')
                finally:
                    server.shutdown()
