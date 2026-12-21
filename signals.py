"""Bounded, optional ranking signals. Never fetch another video track."""
from pathlib import Path
import subprocess
import numpy as np

def scan(ff,path,offset=0,duration=360,heat=None):
    weights=np.zeros(int(duration)+1)
    for row in heat or ():
        try:
            a,b=int(row['start_time']-offset),int(row['end_time']-offset)
            if b>0 and a<len(weights):
                weights[max(a,0):b]=.65*min(1,max(0,row['value']))
        except (KeyError,TypeError,ValueError): continue
    data=isinstance(path,(bytes,bytearray))
    if not data and not Path(path).is_file(): return weights
    source=['-f','mpegts','-i','pipe:0'] if data else ['-ss',str(offset),'-i',str(path)]
    try:
        raw=subprocess.run([ff,'-v','error','-threads','2','-skip_frame','nokey',*source,
            '-t',str(duration),'-vf','scale=48:28,fps=1','-pix_fmt','gray','-f','rawvideo','-'],
            input=path if data else None,capture_output=True,timeout=12,check=True)
        frames=np.frombuffer(raw.stdout,np.uint8).reshape(-1,48*28).astype(float)
        delta=np.abs(np.diff(frames,axis=0)).mean(axis=1)
        if len(delta):
            jumps=np.clip((delta-np.median(delta)-10)/55,0,1)
            weights[1:1+len(jumps)]+=jumps[:len(weights)-1]*.32
    except (OSError,ValueError,subprocess.SubprocessError): pass
    return weights

def bonus(weights,a,b):
    if weights is None: return 0
    region=weights[int(a):int(b)+1]
    return float(.7*region.max()+.3*region.mean()) if len(region) else 0

# One capture per worker thread. Only anonymous five-second counts enter ranking.
import json,threading,tempfile
from collections import Counter

active=threading.local()

def count_chat(content,counts):
    for line in content.splitlines():
        try:
            row=json.loads(line)
            action=row['replayChatItemAction']
            bucket=int(action.get('videoOffsetTimeMsec',row.get('videoOffsetTimeMsec')))//5000
            if bucket>=0:
                counts[bucket]+=sum('addChatItemAction' in a for a in action['actions'])
        except (ValueError,KeyError,TypeError,AttributeError): continue

def start_chat(info,job):
    tracks=(info.get('subtitles') or {}).get('live_chat') or []
    track=next((t for t in tracks if t.get('protocol') in ('youtube_live_chat','youtube_live_chat_replay')),None)
    if not track or getattr(active,'counts',None) is not None: return
    counts=active.counts=Counter()
    stop=active.stop=threading.Event()
    def read():
        try:
            from yt_dlp import YoutubeDL
            from yt_dlp.downloader.youtube_live_chat import YoutubeLiveChatFD
            class Quiet:
                def debug(self,*args,**kwargs): pass
                warning=error=info=debug
            class Reader(YoutubeLiveChatFD):
                def _append_fragment(self,ctx,content):
                    count_chat(content,counts)
                    super()._append_fragment(ctx,b'')
                    if stop.is_set() or job.get('stop'):
                        ctx['dest_stream'].close()
                        raise InterruptedError
            with tempfile.TemporaryDirectory() as tmp, YoutubeDL(dict(quiet=True,logger=Quiet(),noprogress=True,
                    socket_timeout=8,retries=0,fragment_retries=0)) as dl:
                Reader(dl,dl.params).download(str(Path(tmp)/'activity'),dict(track,video_id=info['id']))
        except Exception:
            return  # Optional chat must never delay or stop a clip.
    threading.Thread(target=read,daemon=True).start()

def end_chat():
    if hasattr(active,'stop'): active.stop.set()
    active.counts=None

def engagement(weights,offset):
    counts=getattr(active,'counts',None)
    if counts:
        counts=counts.copy()
        typical=max(2,np.median(list(counts.values())))
        for i in range(len(weights)):
            weights[i]+=.4*np.clip((counts[int((offset+i)//5)]/typical-1)/3,0,1)
    return weights


def audience(a,b,heat):
    # Scene motion is not audience engagement.
    levels=[row['value'] for row in heat if row['end_time']>a and row['start_time']<b]
    counts=getattr(active,'counts',None)
    if counts:
        counts=counts.copy()
        typical=max(2,float(np.median(list(counts.values()))))
        peak=max((counts[i] for i in range(int(a//5),int(b//5)+1)),default=0)
        levels.append(max(0,(peak/typical-1)/3))
    return min(1,max(levels)) if levels else None
