import unittest
from unittest.mock import patch
import app,framing
from pathlib import Path
import tempfile

class LayoutTests(unittest.TestCase):
    def test_offset_camera(self):
        frames=app.np.zeros((9,200,360,3),dtype='uint8')
        for i,f in enumerate(frames): f[48:98,-88:]=120+i*2
        with patch.object(framing,'faces',return_value=[(.55,.4,.19,.03)]):
            self.assertEqual(framing.side_panel(frames),('right',88/360,.25,.24))
            self.assertEqual(framing.side_panel(frames[:,:,::-1]),('left',88/360,.25,.24))
            self.assertIsNone(framing.side_panel(frames+frames[:,:,::-1]))
        with patch.object(framing,'faces',return_value=[]):
            self.assertIsNone(framing.side_panel(frames))

    def test_small_insets(self):
        np=app.np
        frames=np.zeros((9,200,360,3),dtype='uint8')
        for n,frame in enumerate(frames):
            frame[:48,:70]=125+3*n
        with patch.object(framing,'faces',return_value=[(.49,.4,.16,.05)]):
            for name,v in [('tl',frames),('br',frames[:,::-1,::-1]),
                           ('tr',frames[:,:,::-1]),('bl',frames[:,::-1])]:
                key,w,h=framing.inset(v)
                self.assertEqual(key,name)
                self.assertAlmostEqual(w,70/360)
                self.assertAlmostEqual(h,48/200)
            self.assertIsNone(framing.inset(frames+frames[:,::-1,::-1]))
            self.assertIsNone(framing.inset(np.repeat(frames[:1],9,axis=0)))
        with patch.object(framing,'faces',return_value=[]):
            self.assertIsNone(framing.inset(frames))
    def test_speaker_and_uncertainty(self):
        samples=[[(.22,.4,.16,m),(.77,.4,.16,.02)] for m in (0,.1,.02,.11,0)]
        self.assertEqual(framing.focus(samples,True,.316,'auto'),.22)
        self.assertIsNone(framing.focus(samples,False,.316,'auto'))
        tied=[[(.22,.4,.16,m),(.77,.4,.16,m)] for m in (0,.1,.02,.11,0)]
        self.assertIsNone(framing.focus(tied,True,.316,'auto'))
        self.assertFalse(framing.shots([[]]*15,[],3,16/9,'auto'))

    def test_camera_persistence(self):
        frames=app.np.zeros((20,100,200,3),dtype='uint8')
        frames[:,65:,130:]=255
        with patch.object(framing,'faces',side_effect=lambda f:[(.5,.5,.3,0)] if f.mean()>150 else []):
            self.assertEqual(framing.camera_corner(frames),'br')
            self.assertIsNone(framing.camera_corner(255-frames))

    def test_render_switch_and_wide(self):
        graph=framing.speaker_graph('[0:v]scale=720:1280',[[0,1,.25],[1,2,.75]])
        raw=app.ff('-f','lavfi','-i','color=red:s=640x360:r=2:d=3,drawbox=x=320:y=0:w=320:h=360:color=blue:t=fill',
                   '-filter_complex',graph+',scale=32:32','-pix_fmt','rgb24','-f','rawvideo','-')
        frames=app.np.frombuffer(raw,'uint8').reshape(-1,32,32,3)
        self.assertGreater(frames[0,16,28,0],180)
        self.assertGreater(frames[2,16,4,2],180)
        self.assertGreater(frames[4,16,4,0],150)
        self.assertGreater(frames[4,16,28,2],150)

    def test_layout_preference(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'channels.json'
            w=app.monitor.Watchlist(path,{},lambda j,info:None)
            w.edit(dict(action='add',url='kick.com/test',layout='bl'))
            key=next(iter(w.rows))
            w.dispatch(key,w.rows[key],dict(live_status='is_live',id='1'))
            self.assertEqual(w.active[key]['layout'],'bl')
            w.edit(dict(action='layout',id=key,layout='full'))
            self.assertFalse(w.active[key].get('stop'))
            self.assertEqual(app.monitor.Watchlist(path,{},None).rows[key]['layout'],'full')
            with self.assertRaises(ValueError):w.edit(dict(action='layout',id=key,layout='bad'))
