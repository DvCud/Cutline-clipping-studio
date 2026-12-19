import unittest, tempfile, json
from pathlib import Path
import library

class Library(unittest.TestCase):
    def test_trash_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            folder=root/'2026-12-18 test [abcdef]'
            folder.mkdir()
            clip=folder/'20261218-120000-abcdef.mp4'
            parts=[clip.with_suffix(ext) for ext in ('.mp4','.srt','.en.vtt','.json')]
            for p in parts: p.write_text('{}')
            with self.assertRaises(ValueError):library.move_clip(root,'../'+clip.name)
            library.move_clip(root,clip.name)
            self.assertFalse(list(library.files(root)))
            self.assertEqual(library.deleted(root),{clip.name:folder.name})
            self.assertIn('Total clips: 0',(folder/'Clip index.txt').read_text('utf-8-sig'))
            clip.touch()
            with self.assertRaises(FileExistsError):library.move_clip(root,clip.name,True)
            clip.unlink()
            library.move_clip(root,clip.name,True)
            self.assertFalse(library.deleted(root))
            self.assertTrue(all(p.read_text()=='{}' for p in parts))
            self.assertIn('Total clips: 1',(folder/'Clip index.txt').read_text('utf-8-sig'))

    def test_migration(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for n,source in enumerate(['abcdef','123456','abcdef']):
                p=root/f'20261215-12000{n}-abcd12.mp4'
                p.touch()
                p.with_suffix('.json').write_text(json.dumps(dict(source=source,title='A/B: stream?',duration=30,start=n*10)))
                p.with_suffix('.en.vtt').touch()
            library.migrate(root)
            library.migrate(root)
            self.assertEqual(len(list(library.files(root))),3)
            self.assertEqual(len(list(root.iterdir())),2)
            dest=library.lookup(root,p.name)
            self.assertTrue(dest.with_suffix('.en.vtt').exists())
            report=(dest.parent/'Clip index.txt').read_text(encoding='utf-8-sig')
            self.assertIn('Total clips: 2',report)
            self.assertIn('00:00:20 - 00:00:50',report)
            self.assertTrue(library.lookup(root,p.with_suffix('.en.vtt').name).exists())

    def test_repeat(self):
        info=dict(id='video1',extractor='youtube')
        self.assertEqual(library.source_id(info,'a'),library.source_id(info,'b'))
        self.assertNotEqual(library.source_id(info,'a'),library.source_id(dict(info,id='video2'),'a'))

class TrashRemoval(unittest.TestCase):
    def test_permanent_delete_http(self):
        import app,threading
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as server:
            root=Path(d)
            folder=root/'2026-12-18 test [abcdef]'
            folder.mkdir()
            name='20261218-120000-abcdef.mp4'
            clip=folder/name
            for ext in ('.mp4','.srt','.en.vtt','.json'): clip.with_suffix(ext).write_text('{}')
            library.move_clip(root,name)
            clip.touch()
            trash=root/'Trash'/folder.name
            other=trash/'20261218-120001-abcdef.mp4'
            other.touch()
            revision=library.snapshot(root)['revision']
            host='127.0.0.1:'+str(server.server_port)
            with patch.object(app,'HOST',host),patch.object(app,'OUT',root):
                threading.Thread(target=server.serve_forever,daemon=True).start()
                try:
                    base='http://'+host
                    headers={'Origin':base}
                    def purge(file):
                        return app.requests.post(base+'/purge',headers=headers,data=file,timeout=3).status_code
                    self.assertEqual(purge(name),400)
                    headers['X-Confirm-Delete']='permanent'
                    self.assertEqual(purge('../'+name),400)
                    self.assertTrue(200<=purge(name)<300)
                    self.assertEqual(purge(name),404)
                    self.assertTrue(clip.exists())
                    self.assertEqual(list(trash.iterdir()),[other])
                    self.assertEqual(list(library.snapshot(root,revision)['trash']),[other.name])
                    library.move_clip(root,other.name,True)
                    self.assertTrue((folder/other.name).exists())
                finally: server.shutdown()

    def test_locked_video_rollback(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            folder=root/'Trash'/'2026-12-18 test [abcdef]'
            folder.mkdir(parents=True)
            clip=folder/'20261218-120000-abcdef.mp4'
            clip.touch()
            sub=clip.with_suffix('.srt')
            sub.write_text('subtitle')
            rename=Path.rename
            def locked(p,dest):
                if p==clip: raise PermissionError
                return rename(p,dest)
            with patch.object(Path,'rename',locked),self.assertRaises(PermissionError):
                library.purge_clip(root,clip.name)
            self.assertEqual(sub.read_text(),'subtitle')
            self.assertTrue(clip.is_file())
