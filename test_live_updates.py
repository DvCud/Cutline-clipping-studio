import json,threading,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
import app,postiz_link,studio,library

class Live(unittest.TestCase):
    def test_next_word(self):
        words=[(i,i+.5,'hello') for i in range(35)]+[(35,36,'done.'),(36.1,36.6,'trying')]
        best=app.moments(app.np.ones(42*16000),words,True)[0]
        self.assertEqual(best[-1][-1][-1],'done.')
        self.assertLessEqual(best[2],36.1)

    def test_fractional_tail(self):
        words=[(i,i+.5,'hello') for i in range(35)]+[(39.24,39.94,'insane.')]
        best=app.moments(app.np.ones(39950*16),words,True)[0]
        self.assertAlmostEqual(best[2],39.95)
        words[23]=(23,23.85,'done.')
        words[-1]=(36.2,36.25,'trying')
        best=app.moments(app.np.ones(36250*16),words,True)[0]
        self.assertEqual(best[-1][-1][-1],'done.')

    def test_postiz_local_http(self):
        calls=[]
        class Local(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self):
                body=self.rfile.read(int(self.headers.get('Content-Length',0)))
                calls.append((self.path,body))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps([dict(id='one',name='Example',identifier='youtube')] if self.path=='/integrations' else dict(id='demo',path='clip.mp4')).encode())
            do_POST=do_GET
        with ThreadingHTTPServer(('127.0.0.1',0),Local) as server,tempfile.TemporaryDirectory() as tmp:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                root=Path(tmp).resolve()
                config=root/'test.json'
                with patch.object(postiz_link,'CLOUD','http://127.0.0.1:'+str(server.server_port)),patch.object(app,'config',config):
                    self.assertEqual(postiz_link.setup(config,dict(key='dummy'))['channels'][0]['id'],'one')
                    self.assertFalse(config.exists())
                    postiz_link.setup(config,dict(key='dummy',channel='one'))
                    self.assertFalse(postiz_link.setup(config,{})['automatic'])
                    folder=root/'2026-12-19 12-00-00 - Test [abcdef]'
                    folder.mkdir()
                    p=folder/'20261219-120000-abcdef.mp4'
                    app.ff('-f','lavfi','-i','color=black:s=90x160:d=1',p)
                    studio.write(p,dict(title='Test'))
                    studio.save(root,dict(file=p.name,title='Test',caption='Sample',tags='#Test',target='postiz',due=1,confirmed=True),config)
                    for _ in range(2):studio.tick(root,config,app.draft)
                    self.assertEqual([c[0] for c in calls],['/integrations']*3+['/upload','/posts'])
                    self.assertIn(b'ftyp',calls[-2][1])
                    result=json.loads(calls[-1][1])
                    self.assertEqual(result['type'],'draft')
                    self.assertEqual(result['posts'][0]['settings']['type'],'private')
                    self.assertEqual(library.read_meta(p)['social']['status'],'Sent to Postiz')
            finally: server.shutdown()
