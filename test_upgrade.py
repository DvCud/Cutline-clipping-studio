import unittest,tempfile,json,contextlib,os,time
from pathlib import Path
from unittest.mock import patch
import app,durable,library,studio,coverage_check
class Upgrade(unittest.TestCase):
 def setUp(self):
  d=tempfile.TemporaryDirectory(dir=app.ROOT)
  self.addCleanup(d.cleanup)
  self.home=Path(d.name)
  self.out=self.home/'Clips'
  self.out.mkdir()
  for target,key,val in [(app,'OUT',self.out),(app,'config',self.home/'none'),(durable,'db',durable.Queue(self.home/'queue.sqlite'))]:
   patcher=patch.object(target,key,val)
   patcher.start()
   self.addCleanup(patcher.stop)
 def test_media(self):
  with contextlib.chdir(self.home):
   p=self.home/'test.mp4'
   app.ff('-f','lavfi','-i','testsrc2=size=320x180:rate=12','-f','lavfi','-i','sine=frequency=550','-t','4','-c:v','libx264','-c:a','aac',p)
   j=dict(url='https://kick.com/test',source='abcdef',title='Demo',layout='full',run_id='abcdef20',live=True,count=0,renderSeconds=10,creator='tester')
   words=[(0,.6,'Hello'),(1,2,'world.')]
   job=[(1,0,p,0,3,words)]
   durable.save(j)
   app.publish(job,j)
   j=durable.db.recover()[0]
   app.publish(job,j)
   self.assertEqual(j['count'],1)
   clip=next(library.files(self.out))
   info=studio.caption_data(self.out,dict(file=clip.name),app.ff)
   self.assertTrue(info['editable'])
   studio.caption_data(self.out,dict(file=clip.name,words=info['words'],terms={'Hello':'Hey'},days=3),app.ff)
   self.assertIn('Hey',clip.with_suffix('.srt').read_text())
   self.assertEqual(durable.prefs('tester'),{'Hello':'Hey'})
   self.assertEqual(library.batch(self.out,[clip.name],False,set())['moved'],[clip.name])
   self.assertFalse(clip.with_suffix('.master.mp4').exists())
   library.move_clip(self.out,clip.name,True)
   self.assertTrue(clip.with_suffix('.master.mp4').exists())
   library.move_clip(self.out,clip.name)
   library.purge_clip(self.out,clip.name)
   self.assertFalse(list(self.out.rglob('*.master.mp4')))
 def test_subtitles_off(self):
  with contextlib.chdir(self.home),patch.object(app,'english_track') as translate:
   p=self.home/'test.mp4'
   app.ff('-f','lavfi','-i','testsrc2=size=320x180:rate=12','-f','lavfi','-i','sine=frequency=550','-t','3','-c:v','libx264','-c:a','aac',p)
   j=dict(url='https://kick.com/test',source='abcdef',title='Demo',layout='full',run_id='abcdef20',live=True,count=0,renderSeconds=10,creator='tester',subtitles=False,hindiSpans=[(0,3)])
   durable.save(j)
   self.assertFalse(durable.db.recover()[0]['subtitles'])
   self.assertNotEqual(durable.key(j),durable.key(dict(j,subtitles=True)))
   app.publish([(1,0,p,0,2,[(0,.6,'hello'),(.7,1,'world')])],j)
   translate.assert_not_called()
   clip=next(self.out.rglob('*.mp4'))
   self.assertEqual(library.read_meta(clip)['subtitleMode'],'off')
   for suffix in ('.srt','.words.json','.en.vtt','.master.mp4'):
    self.assertFalse(clip.with_suffix(suffix).exists())

 def test_durable(self):
  j=dict(run_id='a123',url='https://youtu.be/AbC',count=0,limit=2)
  durable.save(j)
  durable.db.section(j,0,[360,[]])
  q=durable.Queue(durable.db.path)
  self.assertEqual(q.section(j,0),[360,[]])
  self.assertEqual(durable.key(q.recover()[0]),durable.key(dict(j,url='https://www.youtube.com/watch?v=AbC')))
  q.finish(j)
  self.assertFalse(q.recover())
 def test_pauses(self):
  self.assertEqual(coverage_check.gaps([(0,1,'hi'),(5,6,'there')],[(0,1),(5,6)]),[])
  self.assertEqual(coverage_check.gaps([(0,1,'hi'),(5,6,'there')],[(0,6)]),[(1,5)])
 def test_short_end(self):
  words=[(i,i+.7,'done.' if i==19 else 'talk') for i in range(42)]
  item=app.moments(app.np.ones(42*16000),words,True)[0]
  self.assertEqual(item[-1][-1][2],'done.')

 def test_recover_stages(self):
  # Simulate power loss at a sealed capture, during analysis, or between
  # the final index write and the queue checkpoint. Use real MKV segments.
  with contextlib.chdir(self.home):
   for stage in ('capture','analysis','encoding','indexed'):
    with self.subTest(stage=stage):
     j=dict(run_id=stage,url='https://kick.com/example',title='Example',source='fedcba',live=True,kind='Live',layout='full',limit=1,count=0,renderSeconds=10)
     d=Path('work')/stage
     d.mkdir(parents=True)
     piece=d/'000000.mkv'
     app.ff('-f','lavfi','-i','testsrc2=size=320x180:rate=12','-f','lavfi','-i','sine=frequency=550','-t','4','-c:v','libx264','-c:a','aac',piece)
     durable.save(j)
     words=[(0,.6,'Hello'),(1,2,'world.')]
     def analyze(*args):return 4,[(1,0,3,words)]
     if stage=='analysis':
      with patch.object(app,'analyze',side_effect=InterruptedError),self.assertRaises(InterruptedError):app.live_piece(d,piece,j)
     elif stage=='encoding':
      with patch.object(app,'analyze',analyze),patch.object(app,'render',side_effect=InterruptedError),self.assertRaises(InterruptedError):app.live_piece(d,piece,j)
     elif stage=='indexed':
      with patch.object(durable,'save',side_effect=InterruptedError),self.assertRaises(InterruptedError):
       app.publish([(1,0,piece,0,3,words)],j)
     durable.db=durable.Queue(durable.db.path)
     restored=durable.db.recover()[0]
     with patch.object(app,'analyze',analyze):app.resume_capture(restored)
     self.assertEqual(restored['count'],1)
     self.assertEqual(sum(library.read_meta(p).get('run')==stage for p in library.files(self.out)),1)
     durable.db.finish(restored)

 def test_partial_word_and_duplicate(self):
  words=[(0,.5,'Ready'),(19,20,'finished.'),(21,22,'called'),(22,23,'Ax.')]
  end,group=coverage_check.finish(words,0,23)
  self.assertLess(end,21)
  self.assertEqual(group[-1][-1],'finished.')
  utterance=[(i,i+.5,t) for i,t in enumerate('creative community talking about gaming together today'.split())]
  self.assertTrue(durable.duplicate(utterance,[durable.signature(utterance)]))
  self.assertFalse(durable.duplicate(words,[durable.signature(utterance)]))

 def test_carry(self):
  with contextlib.chdir(self.home):
   for i in range(2):
    app.ff('-f','lavfi','-i','testsrc2=size=180x120:rate=10','-f','lavfi','-i','sine=frequency=550','-t','15','-c:v','libx264','-g','10','-c:a','aac',f'{i}.mkv')
   merged,lead=durable.join_tail(self.home,Path('0.mkv'),Path('1.mkv'),10,app.ff)
   self.assertTrue(9<=lead<=12)
   audio=app.ff('-i',merged,'-ac','1','-ar','16000','-f','f32le','-')
   self.assertAlmostEqual(len(audio)/64000,lead+15,delta=.4)

 def test_creator_glossary(self):
  words=[(0,.25,'Mouse'),(.25,.5,'pad!'),(.5,1,'play')]
  self.assertEqual(durable.replace(words,{'mouse pad':'Mousepad','Play':'go'}),[(0,.5,'Mousepad!'),(.5,1,'go')])
 def test_fifty_boundaries(self):
  for i in range(50):
   t=13+i%23
   words=[(s,s+.7,'complete.' if s==t else 'spoken') for s in range(42)]
   winners=app.moments(app.np.ones(42*16000,dtype='float32'),words,True)
   self.assertEqual(winners[0][-1][-1][-1],'complete.')
 def test_retention(self):
  folder=self.out/'2026-12-19 test [abcdef]'
  folder.mkdir()
  p=folder/'20261219-000000-abcdef.mp4'
  p.touch()
  clean=p.with_suffix('.master.mp4')
  clean.touch()
  durable.cleanup(self.out)
  self.assertTrue(clean.exists())
  durable.db.set('days',0)
  durable.cleanup(self.out)
  self.assertFalse(clean.exists())
  self.assertTrue(p.exists())
