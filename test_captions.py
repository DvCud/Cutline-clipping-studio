import unittest, tempfile
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
import app
from hinglish import romanize

class Captions(unittest.TestCase):
    def test_screenshot(self):
        self.assertEqual(romanize('اگر میں آیا تو 930'),'agar main aaya to 930')
        self.assertEqual(romanize('اگر مَیں آیا تو ۹۳۰؟'),'agar main aaya to 930?')
        self.assertEqual(romanize('भाई game شروع ہے!'),'bhai game shuru hai!')

    def test_retry_and_final_srt(self):
        text='اگر میں آیا تو 930'
        segment=SimpleNamespace(start=0,end=2,text=text,words=[SimpleNamespace(start=0,end=2,word=text)])
        with patch.object(app,'model') as model:
            model.transcribe.side_effect=[([segment],None),([segment],None)]
            lines=app.speech(app.np.zeros(32000),{})
            self.assertEqual(model.transcribe.call_args.kwargs['language'],'hi')
        with tempfile.TemporaryDirectory() as folder, patch.object(app,'ff') as ff, patch.object(app.export_check,'verify'):
            dest=Path(folder)/'screenshot-test.mp4'
            def check(*args):
                srt=Path(dest.stem+'.srt').read_text(encoding='utf8')
                self.assertIn('agar main aaya to 930',srt)
                self.assertTrue(srt.isascii())
                args[-1].touch()
            ff.side_effect=check
            app.render('sample',0,2,lines,dest)

    def test_script(self):
        self.assertEqual(romanize('भाई, आज का match बहुत अच्छा था।'),'bhai, aaj ka match bahut achha tha.')
        self.assertEqual(romanize('English १२३!'),'English 123!')
        self.assertEqual(romanize('क्या आप ready हैं?'),'kya aap ready hain?')

    def test_export(self):
        with tempfile.TemporaryDirectory() as root, patch.object(app,'OUT',Path(root)), patch.object(app,'config',Path(root)/'none'), patch.object(app,'model') as model, patch.object(app,'ff',return_value=bytes(2*16000*4)), patch.object(app,'render') as render:
            model.transcribe.return_value=([SimpleNamespace(start=0,end=2,text='Are you ready?')],None)
            job=dict(source='test',title='test',live=True,count=0,renderSeconds=10)
            app.publish([(1,0,'source',0,5,[(0,1,'आप'),(1,2,'ready?')])],job)
            self.assertEqual(render.call_args.args[3],[(0,1,'aap'),(1,2,'ready?')])
            self.assertIn('00:00:02.000',next(Path(root).rglob('*.vtt')).read_text())
            self.assertTrue(app.json.loads(next(Path(root).rglob('*.json')).read_text())['english'])
if __name__=='__main__': unittest.main()
