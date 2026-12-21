"""Download validated recording tracks with yt-dlp's native downloaders."""
import performance
import json
from pathlib import Path
import time

import workflow

@workflow.trace('download_tracks','external')
def download(url,job,folder):
    import yt_dlp
    def progress(status):
        if job.get('stop'): raise InterruptedError('Stopped')
        if status.get('eta') is not None:
            job['downloadEta']=time.time()+status['eta']
        n=status.get('total_bytes') or status.get('total_bytes_estimate')
        if n: job['progress']=min(99,100*status.get('downloaded_bytes',0)/n)
    error=None
    for index,selector in enumerate((
        'bv[height<=1080][protocol=https]+ba[protocol=https]',
        'bv[height<=1080][protocol^=m3u8]+ba[protocol^=m3u8]',
        'b[height<=1080]/b')):
        if job.get('stop'): raise InterruptedError('Stopped')
        job['stage']='Checking available podcast tracks'
        options=dict(quiet=True,noplaylist=True,js_runtimes={'node':{}},socket_timeout=20,
                     retries=2,fragment_retries=3,skip_unavailable_fragments=False,
                     concurrent_fragment_downloads=5 if performance.parallel() else 2,check_formats=True,
                     format=selector,progress_hooks=[progress],noprogress=True)
        try:
            with yt_dlp.YoutubeDL(options) as dl:
                info=dl.extract_info(url,download=False)
                if info.get('is_live'): raise ValueError('Source is still live')
                tracks=info.get('requested_formats') or [info]
                size=sum(performance.track_size(t,info.get('duration')) for t in tracks)
                performance.check_space(folder,job,size+120_000_000)
                paths=[]
                for n,track in enumerate(tracks):
                    job['stage']=f'Downloading recording · track {n+1} of {len(tracks)}'
                    path=folder/f'input{index}-{n}.{track["ext"]}'
                    success,_=dl.dl(str(path),track)
                    if not success or not path.is_file(): raise ValueError('Track unavailable')
                    paths.append(str(path))
                original_captions(info,folder)
                job.pop('downloadEta',None)
                return {k:info.get(k) for k in ('channel_id','uploader_id','channel','title','duration','was_live','id','extractor','extractor_key','live_status','heatmap')} | {'paths':paths}
        except (yt_dlp.utils.DownloadError,ValueError) as exc:
            error=exc
            if job.get('stop'): raise InterruptedError('Stopped')
    raise RuntimeError('No accessible recording tracks') from error

def original_captions(info,folder):
    import requests
    auto=info.get('automatic_captions') or {}
    tracks=next((items for key,items in auto.items() if key.endswith('-orig')),[])
    for track in tracks:
        if track.get('ext')!='json3': continue
        try:
            response=requests.get(track['url'],timeout=12)
            response.raise_for_status()
            if response.json().get('events'):
                (folder/'transcript.json').write_bytes(response.content)
        except (requests.RequestException,ValueError):
            pass
        break

def words_from(path):
    if not path.exists(): return []
    tokens=[]
    try:
        for event in json.loads(path.read_bytes())['events']:
            for part in event.get('segs',[]):
                text=part.get('utf8','').replace('>>','').strip()
                if text:
                    tokens.append(((event['tStartMs']+part.get('tOffsetMs',0))/1000,text))
    except (ValueError,TypeError,KeyError):
        return []
    tokens.sort(key=lambda t:t[0])
    return [(t,min(t+.8,tokens[i+1][0] if i+1<len(tokens) else t+.5),text)
            for i,(t,text) in enumerate(tokens)]
