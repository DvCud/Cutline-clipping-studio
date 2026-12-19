import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import workflow,app

class History(unittest.TestCase):
    def test_record(self):
        with tempfile.TemporaryDirectory() as d, patch.object(workflow,'ROOT',Path(d)):
            job=dict(run_id='abc123',count=0,url='secret-url',stage='Finished')
            workflow.event('validated_and_queued',job=job)
            with workflow.run(job):
                app.shortlist([],[],1)
                with self.assertRaises(ValueError),workflow.step('fetch','external'):
                    raise ValueError('secret-text')
                with workflow.step('transcribe','model'): pass
            workflow.event('outside')
            text=next(Path(d).glob('*.jsonl')).read_text()
            self.assertNotIn('secret',text)
            rows=[json.loads(line) for line in text.splitlines()]
            self.assertEqual(rows[-1]['step'],'ended')
            self.assertEqual({r['kind'] for r in rows},{'fixed','external','model'})
            self.assertEqual([r['error'] for r in rows if 'error' in r],['ValueError'])
            self.assertTrue(all(r['run']=='abc123' for r in rows))
    def test_unwritable_log(self):
        job=dict(run_id='abc',count=0)
        with patch.object(workflow,'ROOT',Path(__file__)):
            with workflow.run(job): self.assertEqual(app.shortlist([],[],1),[])
        self.assertIn('log_warning',job)
