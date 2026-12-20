import app, threading, http.server, tempfile, os
from unittest.mock import patch
from pathlib import Path
import av, yt_dlp, contextlib
with tempfile.TemporaryDirectory(dir=app.ROOT) as d, contextlib.chdir(d):
    os.chdir(d)
    app.OUT=Path(d)
    app.ff('-f','lavfi','-i','testsrc2=size=640x360:rate=24','-f','lavfi','-i','sine=frequency=440','-t','9','-c:v','libx264','-c:a','aac','-movflags','+faststart','sample.mp4')
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    info={'is_live':True,'url':f'http://127.0.0.1:{server.server_port}/sample.mp4'}
    info.update(id='test-broadcast',title='Test')
    watches=app.monitor.Watchlist(Path('watchlist.json'),app.jobs,app.launch_live)
    watches.edit(dict(action='add',url='kick.com/test',limit=1))
    key=next(iter(watches.rows))
    # The synthetic sine wave has no words. Supply timed speech for the live gate.
    words=[(i,i+.6,t) for i,t in enumerate('Testing automatic live stream caption rendering today'.split())]
    with patch.object(app.highlights,'regions',return_value=[(0,6.6)]),patch.object(app,'model',object()),patch.object(app,'speech',return_value=words),patch.object(app,'watches',watches),patch.object(yt_dlp.YoutubeDL,'extract_info',return_value=info) as probe:
        watches.check(key,watches.rows[key])
        job=next(iter(app.jobs.values()))
        for _ in range(600):
            if job.get('done'): break
            app.time.sleep(.2)
        assert job.get('done') and watches.rows[key]['count']==1
        probe.assert_called_once()
    print(job)
    assert job['count']==1 and not job.get('note')
    app.render('sample.mp4',0,6,[(0,5,'Testing captions')],Path('check.mp4'))
    with av.open('check.mp4') as video:
        assert video.streams.audio and video.streams.video[0].height==1280
    server.shutdown()
    server.server_close()
    os.chdir(app.ROOT)
with tempfile.TemporaryDirectory() as d, contextlib.chdir(d), patch.object(app.requests,'post') as post:
    app.config.write_text('{"key":"test","channel":"test","settings":{"__type":"threads"}}')
    post.return_value.json.return_value=dict(id='media',path='example')
    p=Path('demo.mp4')
    p.write_bytes(b'test')
    app.draft(p,'Title')
    assert post.call_count==2 and post.call_args.kwargs['json']['type']=='draft'
    assert post.call_args.kwargs['json']['posts'][0]['value'][0]['image'][0]['id']=='media'
print('Smoke tests passed')
