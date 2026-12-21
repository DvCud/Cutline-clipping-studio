import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import monitor

LIVE=dict(id='101',live_status='is_live',url='temporary-media')


class WatchTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'watch.json'
        self.launch=Mock()
        self.w=monitor.Watchlist(self.path,{},self.launch)
        self.w.edit(dict(action='add',url='kick.com/Test?x=y',limit=1))
        self.key=next(iter(self.w.rows))

    def check(self,info=LIVE):
        with patch('monitor.probe',return_value=info):
            self.w.check(self.key,self.w.rows[self.key])

    def test_subtitle_choice(self):
        with self.assertRaises(ValueError):
            self.w.edit(dict(action='subtitles',id=self.key,subtitles='false'))
        self.w.edit(dict(action='subtitles',id=self.key,subtitles=False))
        self.w=monitor.Watchlist(self.path,{},self.launch)
        self.check()
        self.assertFalse(self.w.active[self.key]['subtitles'])
        self.w.edit(dict(action='subtitles',id=self.key,subtitles=True))
        self.assertTrue(self.w.active[self.key]['subtitles'])
        self.assertFalse(self.w.active[self.key].get('stop'))

    def test_channels(self):
        self.assertEqual(monitor.channel('youtube.com/@Test/live')[1],'https://www.youtube.com/@test/live')
        self.assertEqual(monitor.channel('www.twitch.tv/Test/')[1],'https://www.twitch.tv/test')
        with self.assertRaises(FileExistsError):
            self.w.edit(dict(action='add',url='https://kick.com/test'))
        for url in ['kick.com/test/videos/id','youtube.com/watch?v=test','kick.com@other.com/test','twitch.tv/videos/123']:
            with self.assertRaises(ValueError): monitor.channel(url)

    def test_live_once_and_cap(self):
        for info in (None,dict(id='2',live_status='is_upcoming'),dict(id='3',live_status='was_live')):
            self.check(info)
        self.launch.assert_not_called()
        self.check()
        self.check()
        self.launch.assert_called_once()
        j=self.w.active[self.key]
        j.update(count=1,done=True)
        self.w.progress(j)
        self.w.finish(j)
        self.assertNotIn('temporary-media',self.path.read_text())
        self.w=monitor.Watchlist(self.path,{},self.launch)
        self.check()
        self.launch.assert_called_once()
        self.check(dict(LIVE,id='102'))
        self.assertEqual(self.w.active[self.key]['count'],0)

    def test_pause_remove(self):
        self.check()
        j=self.w.active[self.key]
        self.w.edit(dict(action='pause',id=self.key))
        self.assertTrue(j['stop'])
        j['done']=True
        self.w.finish(j)
        self.check()
        self.launch.assert_called_once()
        self.w.edit(dict(action='resume',id=self.key))
        self.check()
        self.assertEqual(self.launch.call_count,2)
        self.w.edit(dict(action='remove',id=self.key))
        self.assertFalse(self.w.snapshot())

    def test_stop(self):
        self.check()
        j=self.w.active[self.key]
        self.w.progress(j,stop=True)
        j['done']=True
        self.w.finish(j)
        self.check()
        self.launch.assert_called_once()

    def test_parallel(self):
        self.check()
        self.w.edit(dict(action='add',url='twitch.tv/second'))
        self.key=list(self.w.rows)[1]
        self.check()
        self.assertEqual(len(self.w.active),2)
