import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import performance as perf


class PerformanceTests(unittest.TestCase):
    def test_modes(self):
        with patch.object(perf,'cores',12),patch.object(perf,'mode','auto'):
            self.assertTrue(perf.parallel())
            self.assertEqual(perf.preview(),1280)
            perf.mode='eco'
            self.assertFalse(perf.parallel())
            self.assertEqual(perf.threads(),2)
            self.assertEqual(perf.preview(),720)

    def test_gpu_budget(self):
        with patch.object(perf,'retry_at',0),patch.object(perf,'free_vram',side_effect=[None,200,1800]):
            self.assertFalse(perf.nvenc(False))
            self.assertFalse(perf.nvenc(True))
            self.assertTrue(perf.nvenc(False))

    def test_disk_reserve(self):
        job={}
        with patch.object(perf.shutil,'disk_usage') as disk:
            disk.return_value.free=perf.durable.reserve+1000
            with self.assertRaises(perf.LowSpace):
                perf.check_space('.',job,perf.track_size({'tbr':8},2))
        self.assertEqual(job['forecastBytes'],perf.durable.reserve+2000)

    def test_scratch_ownership(self):
        with tempfile.TemporaryDirectory() as root:
            paths=[Path(root)/('cutline-scratch-'+n) for n in ('old','other','new')]
            for p in paths:
                p.mkdir()
                if p!=paths[1]:(p/'.cutline-temp').touch()
                if p!=paths[2]:os.utime(p,(1,1))
            perf.cleanup(Path(root))
            self.assertEqual([p.exists() for p in paths],[False,True,True])

    def test_active_job_protects_models(self):
        with patch.object(app,'jobs',{'a':{'done':False}}),patch.object(app,'model',object()):
            self.assertFalse(app.release_models())
            self.assertIsNotNone(app.model)

    def test_idle_release(self):
        import queue
        with patch.object(app,'jobs',{}),patch.object(app,'pending',queue.Queue()),patch.object(app,'model',object()):
            self.assertTrue(app.release_models())
            self.assertIsNone(app.model)

    def test_mode_endpoint(self):
        import io
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as folder, patch.object(perf,'mode','auto'), patch.object(
                app.durable,'db',app.durable.Queue(Path(folder)/'test.sqlite')):
            for body in (b'background',b'eco',b'invalid'):
                handler=Mock(path='/performance',rfile=io.BytesIO(body),
                    headers={'Host':app.HOST,'Origin':'http://'+app.HOST,'Content-Length':str(len(body))})
                app.Handler.do_POST(handler)
                if body==b'invalid':
                    handler.send_error.assert_called_once_with(400)
                else:
                    self.assertEqual(perf.mode,body.decode())
                self.assertEqual(app.durable.db.get('performance',None),perf.mode)
