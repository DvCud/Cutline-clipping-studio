"""Fast two-pass processing for finished Kick MPEG-TS playlists."""
import performance
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from urllib.parse import urljoin, urlsplit
import subprocess
import threading
import time
import requests
import numpy as np
import highlights

class Unavailable(Exception):
    pass

def playlist(url):
    response=requests.get(url,timeout=15)
    response.raise_for_status()
    body=response.text
    if '#EXT-X-ENDLIST' not in body or any(tag in body for tag in
            ('#EXT-X-KEY:', '#EXT-X-MAP:', '#EXT-X-BYTERANGE:', '#EXT-X-DISCONTINUITY\n')):
        raise Unavailable('Unsupported playlist')
    parts=[]
    start=0.
    duration=None
    for line in body.splitlines():
        line=line.strip()
        if line.startswith('#EXTINF:'):
            duration=float(line[8:].split(',')[0])
        elif line and not line.startswith('#'):
            link=urljoin(response.url,line)
            if not duration or urlsplit(link).scheme!='https':
                raise Unavailable('Invalid segment')
            parts.append((start,start+duration,link))
            start+=duration
            duration=None
    if not parts: raise Unavailable('Empty playlist')
    return parts

def fetch(parts,job,workers=6):
    if not performance.parallel():workers=min(workers,2)
    local=threading.local()
    sessions=[]
    def get(part):
        if not hasattr(local,'session'):
            local.session=requests.Session()
            sessions.append(local.session)
        for attempt in range(3):
            if job.get('stop'): return b''
            try:
                r=local.session.get(part[2],timeout=(6,14))
                r.raise_for_status()
                data=r.content
                if not data.startswith(b'G'): raise Unavailable('Not a TS segment')
                return data
            except (requests.RequestException,Unavailable):
                if attempt==2: raise
                time.sleep(.35*(attempt+1))
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for i in range(0,len(parts),workers*2):
                if job.get('stop'): return
                yield from pool.map(get,parts[i:i+workers*2])
    finally:
        for session in sessions: session.close()

def scan(info,job,ffmpeg,moments,clock):
    formats=sorted([f for f in info['formats'] if f.get('height') and
                    str(f.get('protocol')).startswith('m3u8') and f.get('acodec')!='none'],
                   key=lambda f:f.get('tbr') or f['height'])
    if not formats: raise Unavailable('No low bitrate stream')
    parts=playlist(formats[0]['url'])
    full=playlist(info['url'])
    total=parts[-1][1]
    if abs(total-full[-1][1])>4 or (job.get('duration') and total+12<job['duration']):
        raise Unavailable('Incomplete playlist')
    job.update(duration=total,kind='Replay',stage='Scanning Kick replay audio',eta=None)
    start=time.monotonic()
    with closing(fetch(parts,job,8)) as stream:
        for first in range(0,len(parts),24):
            group=parts[first:first+24]
            offset=group[0][0]
            buffer=bytearray()
            for _,end,_ in group:
                if job.get('stop'): return
                buffer.extend(next(stream))
                job['scanned']=end
                job['progress']=(65 if job.get('limit') else 99)*end/total
                job['stage']=f'Scanning replay audio · {clock(int(end))} / {clock(int(total))}'
                elapsed=time.monotonic()-start
                job['eta']=time.time()+elapsed*(total-end)/end+job.get('remainingEstimate',0)
            if job.get('stop'): return
            raw=subprocess.run([ffmpeg,'-v','error','-f','mpegts','-i','pipe:0','-vn','-ac','1',
                                '-ar','16000','-f','f32le','-'],input=buffer,capture_output=True,timeout=60)
            audio=np.frombuffer(raw.stdout,dtype='<f4')
            if raw.returncode or abs(len(audio)/16000-(end-offset))>3:
                raise Unavailable('Audio is incomplete')
            if len(audio)<80000: continue
            local=highlights.candidates(audio,highlights.signals.scan(ffmpeg,buffer,0,end-offset),job.get('prefs',{}).get('seconds',36))
            candidates=[(score,offset+a,offset+b) for score,a,b in local]
            # Cache only shortlisted audio for bounded second-pass review.
            if job.get('limit') and job.get('reviewDir') and local:
                from pathlib import Path
                score,a,b=local[0]
                np.save(Path(job['reviewDir'])/f'{offset+a:.4f}.npy',
                        audio[round(a*16000):round(b*16000)])
            yield full,candidates

import workflow

def selected_window(info,full,a,b,path,job,ffmpeg):
    try:
        return window(full,a,b,path,job,ffmpeg)
    except (requests.RequestException,Unavailable,subprocess.TimeoutExpired) as original:
        # Keep the selected time range, refresh the playlist, then try smaller renditions.
        for fmt in [info]+list(reversed(info.get('formats',[]))):
            if job.get('stop'): return
            if fmt is not info and (not fmt.get('height') or fmt.get('height')>=info.get('height',1080)):
                continue
            try:
                job['stage']='Retrying selected highlight'
                fresh=playlist(fmt['url'])
                if abs(fresh[-1][1]-full[-1][1])>4: continue
                result=window(fresh,a,b,path,job,ffmpeg)
                workflow.event('recovered_window','external',height=fmt.get('height'))
                return result
            except (requests.RequestException,Unavailable,subprocess.TimeoutExpired):
                continue
        raise original

@workflow.trace('fetch_highlight','external')
def window(full,a,b,path,job,ffmpeg):
    pieces=[p for p in full if p[1]>a and p[0]<b]
    if not pieces: raise Unavailable('Missing video window')
    with path.open('wb') as output:
        for data in fetch(pieces,job,4):
            if job.get('stop'): return
            output.write(data)
    if job.get('stop'): return
    dest=path.with_suffix('.mkv')
    result=subprocess.run([ffmpeg,'-v','error','-y','-i',path,'-map','0:v:0','-map','0:a:0',
                           '-c','copy',dest],capture_output=True,timeout=90)
    path.unlink()
    if result.returncode: raise Unavailable('Cannot read selected video')
    return dest,pieces[0][0]
