import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import app, captions, speech_engine

class TestSpeech(unittest.TestCase):
    def test_dialogue_is_english_only(self):
        regions=[(i,i+.6) for i in range(6)]
        self.assertTrue(speech_engine.fragmented_dialogue('en',regions,160000))
        self.assertFalse(speech_engine.fragmented_dialogue('hi',regions,160000))
        self.assertFalse(speech_engine.fragmented_dialogue('en',regions[:2],160000))

    def test_complete_dialogue_no_retry(self):
        engine=Mock(cutline_full=True)
        engine.detect_language.return_value=('en',.96,[])
        words=[SimpleNamespace(start=i,end=i+.6,word=f'word{i}') for i in range(9)]
        engine.transcribe.return_value=([SimpleNamespace(words=words)],None)
        with patch.object(app.highlights,'regions',return_value=[(i,i+.6) for i in range(9)]):
            output=speech_engine.decode(engine,app.np.zeros(160000),title='NIGERIA')
        self.assertEqual(len(output),9)
        engine.transcribe.assert_called_once()
        self.assertIn('Pidgin',engine.transcribe.call_args.kwargs['initial_prompt'])

    def test_repair_keeps_context(self):
        left=[(0,.4,'Hi'),(.5,.9,'there')]
        right=[(6,6.4,'Good'),(6.5,7,'bye')]
        primary=left+[(1,5,'What')]+right
        backup=left+[(2,2.4,'How'),(2.5,3,'about'),(3,4,'you?')]+right
        self.assertEqual(captions.repair_timing(primary,backup,[(0,7)],0),backup)
        self.assertIs(captions.repair_timing(primary,backup[:-2],[(0,7)],0),primary)
        self.assertIs(captions.repair_timing(primary,backup,[(10,17)],0),primary)

    def test_conversation_retry(self):
        engine=Mock(cutline_full=True)
        engine.detect_language.return_value=('en',.91,[])
        def answer(n):
            return ([SimpleNamespace(words=[SimpleNamespace(start=i,end=i+.5,word=f'word{i}') for i in range(n)])],None)
        engine.transcribe.side_effect=[answer(2),answer(9)]
        with patch.object(app.highlights,'regions',return_value=[(i,i+.5) for i in range(9)]):
            words=speech_engine.decode(engine,app.np.zeros(10*16000))
        self.assertEqual(len(words),9)
        self.assertFalse(engine.transcribe.call_args.kwargs['vad_filter'])

    def test_reject_unsupported_text(self):
        self.assertFalse(captions.safe_retry([],[(i,i+.4,str(i)) for i in range(10)],[(0,1)],0))
        self.assertFalse(captions.safe_retry([],[(0,1,"Hey, what's up? Yeah, I'm here.")],[(0,1)],0))

    def test_name_context(self):
        words=[(0,1,'Neon?')]
        self.assertEqual(captions.channel_spelling(words,'Lights'),words)
        self.assertEqual(captions.channel_spelling(words,'N3ON live')[0][2],'N3ON?')

    def test_loop(self):
        self.assertEqual([w[2] for w in captions.clean([(0,1,'va'*29)]+[(i,i+1,'again') for i in range(6)])],['again','again'])
    def test_pause(self):
        groups=list(captions.groups([(0,.4,'Good'),(.4,.9,'morning!'),(1,1.4,'Today'),(3,4,'hello')],0,4))
        self.assertEqual([len(g) for g in groups],[2,1,1])
    def test_language(self):
        engine=Mock(cutline_turbo=True)
        detector=Mock()
        detector.detect_language.return_value=('ur',.9,[])
        engine.transcribe.return_value=([],None)
        speech_engine.decode(engine,app.np.zeros(32000),detector)
        self.assertEqual(engine.transcribe.call_args.kwargs['language'],'hi')
        self.assertEqual(engine.transcribe.call_count,1)
    def test_english(self):
        engine=Mock(cutline_turbo=True)
        engine.detect_language.return_value=('en',.9,[])
        engine.transcribe.return_value=([SimpleNamespace(words=[SimpleNamespace(start=0,end=1,word='Hello!')])],None)
        self.assertEqual(speech_engine.decode(engine,app.np.zeros(32000)),[(0,1,'Hello!')])
        self.assertEqual(engine.transcribe.call_args.kwargs['language'],'en')
