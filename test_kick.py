import unittest
from unittest.mock import patch
import app, kick_replay

class KickReplay(unittest.TestCase):
    def test_selection(self):
        for limit,expected in [(2,[300,600]),(None,[0,300,600])]:
            job=dict(limit=limit,count=0,live=False)
            groups=[([],[(score,start,start+36)]) for score,start in [(1,0),(3,300),(2,600)]]
            def fetch(full,a,b,path,job,ff):
                path.touch()
                return path,a-4
            def save(batch,j):
                j['count']+=1
            with patch.object(kick_replay,'scan',return_value=groups),patch.object(kick_replay,'window',side_effect=fetch) as window,patch.object(app,'ff',return_value=bytes(36*64000)),patch.object(app,'speech',return_value=[(1,2,'hello')]) as speech,patch.object(app,'publish',side_effect=save) as publish:
                app.fast_replay({},job)
                self.assertEqual([c.args[1] for c in window.call_args_list],expected)
                self.assertEqual(speech.call_count,len(expected))
                self.assertEqual(publish.call_args.args[0][0][5],[(5,6,'hello')])
    def test_playlist(self):
        with patch.object(kick_replay.requests,'get') as get:
            get.return_value.url='https://example.com/v/list.m3u8'
            get.return_value.text='#EXTM3U\n#EXTINF:10.5,\na.ts\n#EXTINF:3,\nb.ts\n#EXT-X-ENDLIST'
            parts=kick_replay.playlist('test')
            self.assertEqual(parts[-1],(10.5,13.5,'https://example.com/v/b.ts'))
            get.return_value.text='#EXTM3U\n#EXTINF:10,\na.ts'
            with self.assertRaises(kick_replay.Unavailable): kick_replay.playlist('test')
