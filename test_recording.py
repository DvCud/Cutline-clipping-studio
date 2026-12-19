import app, yt_dlp, unittest, tempfile, json
from pathlib import Path
from unittest.mock import patch

class Podcast(unittest.TestCase):
    def test_hour(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(yt_dlp.YoutubeDL,'extract_info',return_value=dict(extractor='youtube',duration=4080)), patch.object(app.recording,'download') as download, patch.object(app,'ff') as ff, patch.object(app,'speech',return_value=[]), patch.object(app,'moments') as moments, patch.object(app,'publish') as publish:
            download.return_value=dict(paths=['video','audio'],duration=4080)
            ff.side_effect=[bytes(360*64000)]*11+[bytes(120*64000)]
            moments.side_effect=[[(i,3,35,[])] for i in range(12)]
            job=dict(count=0,title='Podcast',limit=2)
            app.capture('test',job)
            self.assertEqual(job['scanned'],4080)
            self.assertEqual([item[3] for item in publish.call_args.args[0]],[3963,3603])
    def test_format_fallback(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(yt_dlp.YoutubeDL,'extract_info') as extract, patch.object(yt_dlp.YoutubeDL,'dl',return_value=(True,True)):
            extract.side_effect=[yt_dlp.utils.DownloadError('403'),dict(requested_formats=[dict(ext='mp4'),dict(ext='m4a')])]
            for i,ext in enumerate(['mp4','m4a']): (Path(temp)/f'input1-{i}.{ext}').touch()
            info=app.recording.download('test',{},Path(temp))
            self.assertEqual(len(info['paths']),2)
