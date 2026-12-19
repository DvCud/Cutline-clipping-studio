import app,framing,library,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

class Performance(unittest.TestCase):
    def test_snapshots(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            folder=root/'2026-12-18 test [abcdef]'
            folder.mkdir()
            clip=folder/'20261218-120000-111abc.mp4'
            clip.touch()
            first=library.snapshot(root)
            with patch.object(library,'read_meta',side_effect=AssertionError):
                self.assertEqual(library.snapshot(root,first['revision']),dict(revision=first['revision']))
            library.move_clip(root,clip.name)
            second=library.snapshot(root,first['revision'])
            self.assertIn(clip.name,second['trash'])
            library.move_clip(root,clip.name,True)
            self.assertEqual(library.snapshot(root,second['revision']),first)
            clip.with_suffix('.json').write_text('{"title":"Changed"}')
            with patch.object(library,'_expires',0):
                self.assertEqual(library.snapshot(root,first['revision'])['clips'][clip.name]['title'],'Changed')

    def test_relative_ranking(self):
        def item(t):
            return (5,0,None,t,t+30,[(t+i,t+i+.7,'word') for i in range(30)])
        with patch.object(app.highlights,'content_score',wraps=app.highlights.content_score) as score:
            ranked=app.shortlist([],list(map(item,[900,0,30,60])),3)
            self.assertEqual(score.call_count,4)
            self.assertTrue(all(c.args[0][0][0]==0 for c in score.call_args_list))
            self.assertEqual([r[3] for r in ranked],[900,0,60])

    def test_streaming(self):
        cmd=[app.FF,'-v','error','-f','lavfi','-i','color=black:s=640x360:r=5:d=3','-pix_fmt','rgb24','-f','rawvideo','-']
        with patch.object(framing,'locate',return_value=[]),patch.object(framing,'camera_corner',return_value='tr') as corner:
            samples,key=framing.track_stream(cmd,360,3,True)
            self.assertEqual((len(samples),key),(15,'tr'))
            self.assertEqual(len(corner.call_args.args[0]),5)
