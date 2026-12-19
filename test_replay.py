import app, contextlib, tempfile, unittest, yt_dlp, json
from pathlib import Path
from unittest.mock import patch

class Replay(unittest.TestCase):
    def run_capture(self,limit,live=False):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d), patch.object(app,'OUT',Path(d)):
            data=dict(url='http://localhost/test',duration=10800,live_status='is_live' if live else 'was_live',title='Three hours')
            job=dict(title='test',count=0,limit=limit)
            def analyze(path,job):
                return 360,[(int(path.stem),1,31,[])]
            def render(path,a,b,lines,dest,live=False,job=None):
                self.assertTrue(path.exists())
                dest.touch()
            with patch.object(yt_dlp.YoutubeDL,'extract_info',return_value=data), patch.object(app.subprocess,'Popen') as proc, patch.object(app,'analyze',analyze), patch.object(app,'render',render):
                def launch(cmd,**kw):
                    for i in range(30): Path(cmd[-1]%i).touch()
                    proc.return_value.poll.return_value=0
                    proc.return_value.returncode=0
                    return proc.return_value
                proc.side_effect=launch
                app.capture('test',job)
            starts=sorted(json.loads(p.read_text())['start'] for p in Path(d).rglob('*.json'))
            self.assertEqual(len(starts),job['count'])
            self.assertFalse(list(Path('work').rglob('*.mkv')))
            return job,starts

    def test_replay(self):
        j,s=self.run_capture(2)
        self.assertEqual(s,[10081,10441])
        self.assertEqual(j['kind'],'Replay')
        self.assertIn('eta',j)
    def test_unlimited(self):
        self.assertEqual(len(self.run_capture(None)[1]),30)
        self.assertGreater(len(app.moments(app.np.ones(16000*180,dtype='float32'),[])),2)
    def test_live_speech(self):
        audio=app.np.ones(42*16000,dtype='float32')
        self.assertFalse(app.moments(audio,[],require_speech=True))
        self.assertFalse(app.moments(audio,[(1,2,'Hey')],require_speech=True))
        self.assertTrue(app.moments(audio,[(i,i+.4,'Speech') for i in range(30)],require_speech=True))

    @patch.object(app,'warm_live',lambda job: None)
    def test_live(self):
        self.assertEqual(self.run_capture(2,True)[1],[1,361])

if __name__=='__main__': unittest.main()
