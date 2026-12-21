"""Local, explicitly enrolled streamer voices. No audio or names in profiles."""
from pathlib import Path
import hashlib
import os
import tempfile

import numpy as np
import dialogue

ROOT=dialogue.ROOT/'voices-v1'


def location(key):
    if not isinstance(key,str) or not key.strip():raise ValueError('Missing channel')
    return ROOT/(hashlib.sha256(key.encode()).hexdigest()+'.npy')


def read(key):
    if not key:return None
    try:
        v=np.load(location(key),allow_pickle=False)
        if v.shape==(256,) and np.isfinite(v).all() and .99<np.linalg.norm(v)<1.01:
            return v
        raise ValueError('Invalid profile')
    except FileNotFoundError:return None


def centroid(vectors):
    if len(vectors)<7:raise ValueError('Too little clear speech')
    vectors=np.stack(vectors)
    center=dialogue.unit(vectors.sum(0))
    good=vectors@center>=.36
    if good.sum()<max(6,.75*len(vectors)):raise ValueError('Inconsistent voice')
    selected=vectors[good]
    # Test agreement between independent parts of the sample.
    mid=len(selected)//2
    if dialogue.unit(selected[:mid].sum(0))@dialogue.unit(selected[mid:].sum(0))<.32:
        raise ValueError('Inconsistent voice')
    return dialogue.unit(selected.sum(0)).astype('float32')


def combine(recordings):
    """Give each separately recorded voice equal influence after outlier checks."""
    if len(recordings)<2:raise ValueError('Use at least two recordings')
    centers=np.stack([centroid(windows) for windows in recordings])
    if not np.isfinite(centers).all() or np.min(centers@centers.T)<.4:
        raise ValueError('Recordings disagree')
    return dialogue.unit(centers.sum(0)).astype('float32')


def save(key,vector):
    if vector.shape!=(256,) or not .99<np.linalg.norm(vector)<1.01:
        raise ValueError('Invalid voice profile')
    target=location(key)
    ROOT.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=ROOT,delete=False) as tmp:
        name=Path(tmp.name)
    try:
        with name.open('wb') as f:np.save(f,vector,allow_pickle=False)
        os.replace(name,target)
    finally:name.unlink(missing_ok=True)


def manage(path,key,data,ff,regions):
    target=location(key)
    action=data['action']
    if action=='remove':
        target.unlink(missing_ok=True)
    elif action in ('save','improve'):
        start=float(data.get('start',0))
        duration=float(data.get('seconds',15))
        if not 0<=start<=3600 or not 7<=duration<=30:raise ValueError
        audio=np.frombuffer(ff('-ss',str(start),'-i',path,'-t',str(duration),
            '-vn','-ac','1','-ar','16000','-f','f32le','-'),'<f4')
        if len(audio)<7*16000:raise ValueError
        spans=regions(audio)
        with dialogue.lock:
            dialogue.load()
            if dialogue._embed is None:raise RuntimeError('Speaker model unavailable')
            vector=centroid([v for _,v in dialogue.windows(audio,spans)])
        if action=='improve':
            current=read(key)
            if current is None or current@vector<.42:raise ValueError('Voice mismatch')
            vector=dialogue.unit(.75*current+.25*vector).astype('float32')
        save(key,vector)
    elif action!='status':raise ValueError
    return dict(saved=target.is_file())


def filter_words(words,scores,turns,uncertain,active,separated=()):
    """Strong consecutive matches can bridge a hidden mouth, never a voice clash."""
    result=[]
    # A sliding voice window may straddle a short teammate reply. Veto
    # turns with repeated negative evidence before evaluating individual words.
    excluded=[]
    for start,end,_ in turns:
        inside=[s for t,s in scores if start+.15<=t<=end-.15]
        if len(inside)>=2 and max(inside)<.28:
            excluded.append((start,end))
    solo=not turns and len(scores)>=4 and sum(s>=.5 for _,s in scores)>=len(scores)*.6
    for word in words:
        a,b,_=word
        if b<=a or any(x<b and y>a for x,y in excluded):continue
        if turns and not any(x<=(a+b)/2<y for x,y,_ in turns):continue
        if any(x<b and y>a for x,y in uncertain):
            # Never restore a separated word without corroboration from the facecam.
            if not any(x<=a and b<=y for x,y in separated):continue
            if not any(a<=t<=b for t in active):continue
        if len({k for x,y,k in turns if x<b and y>a})>1:continue
        mid=(a+b)/2
        nearby=[(abs(t-mid),s) for t,s in scores if abs(t-mid)<=.82]
        if not nearby:continue
        nearby.sort()
        distance,best=nearby[0]
        isolated=solo and best>=.6 and distance<=.65 and len(nearby)==1
        if (distance>.48 and not isolated) or best<.32:continue
        if any(d<.45 and s<.22 for d,s in nearby):continue
        # A nearby negative window can contain a teammate finishing the
        # previous sentence. Require visual support at that transition.
        transition=any(d<=.75 and s<.28 for d,s in nearby)
        visible=any(a-.08<=t<=b+.08 for t in active)
        if transition and not visible:continue
        sustained=best>=.53 and len(nearby)>1 and nearby[1][1]>=.48
        if visible or sustained or isolated:result.append(word)
    return result
