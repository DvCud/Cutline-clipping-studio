"""Optional local speaker grouping and independent English caption evidence."""
import re
import sys
import threading
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parent/'.models'
PARA=ROOT/'sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8'
lock=threading.Lock()
_embed=_asr=None


def load():
    global _embed,_asr
    if not (ROOT/'phase11-speaker.onnx').exists():return
    if str(ROOT/'parakeet-lib') not in sys.path:sys.path.append(str(ROOT/'parakeet-lib'))
    import sherpa_onnx as sh
    if _embed is None:
        cfg=sh.SpeakerEmbeddingExtractorConfig(model=str(ROOT/'phase11-speaker.onnx'),num_threads=2)
        _embed=sh.SpeakerEmbeddingExtractor(cfg)
    if _asr is None and (PARA/'tokens.txt').exists():
        paths={k:str(PARA/(k+'.int8.onnx')) for k in ('encoder','decoder','joiner')}
        if all(Path(p).exists() for p in paths.values()):
            _asr=sh.OfflineRecognizer.from_transducer(tokens=str(PARA/'tokens.txt'),
                num_threads=3,feature_dim=128,model_type='nemo_transducer',**paths)


def unit(x):
    return x/max(1e-8,float(np.linalg.norm(x)))


def clusters(vectors):
    """Average linkage with minimum support. IDs exist only for this section."""
    sim=vectors@vectors.T
    groups=[[i] for i in range(len(sim))]
    while len(groups)>1:
        i,j=np.unravel_index(np.argmax(sim-np.eye(len(sim))*2),sim.shape)
        if sim[i,j]<.29:break
        row=(sim[i]*len(groups[i])+sim[j]*len(groups[j]))/(len(groups[i])+len(groups[j]))
        sim[i,:]=row
        sim[:,i]=row
        groups[i]+=groups[j]
        del groups[j]
        sim=np.delete(np.delete(sim,j,axis=0),j,axis=1)
    return sorted((g for g in groups if len(g)>=3),key=len,reverse=True)[:4]


def windows(audio,regions):
    for pos in range(0,len(audio)-16000,12000):
        t=pos/16000
        if sum(max(0,min(t+1.4,b)-max(t,a)) for a,b in regions)<.55:continue
        stream=_embed.create_stream()
        stream.accept_waveform(16000,audio[pos:pos+22400])
        stream.input_finished()
        if not _embed.is_ready(stream):continue
        yield t+.7,unit(np.asarray(_embed.compute(stream)))


def voices(audio,regions,reference=None,matches=None):
    if _embed is None:return [],None
    times=[]
    vectors=[]
    for t,v in windows(audio,regions):
        times.append(t)
        vectors.append(v)
        if reference is not None and matches is not None:
            matches.append((t,round(float(v@reference),4)))
    if len(vectors)<6:return [],None
    vectors=np.stack(vectors)
    groups=clusters(vectors)
    # Merge the same voice split by changing volume or room noise.
    while len(groups)>1:
        centers=np.stack([unit(vectors[g].mean(0)) for g in groups])
        pair=centers@centers.T-np.eye(len(groups))*2
        i,j=np.unravel_index(np.argmax(pair),pair.shape)
        if pair[i,j]<.41:break
        groups[i]+=groups[j]
        del groups[j]
    groups.sort(key=len,reverse=True)
    if len(groups)<2:return [],None
    centres=np.stack([unit(vectors[g].mean(0)) for g in groups])
    scores=vectors@centres.T
    ids=scores.argmax(1)
    turns=[]
    for n,(t,k) in enumerate(zip(times,ids)):
        if scores[n,k]<.3:continue
        a,b=max(0,t-.4),min(len(audio)/16000,t+.35)
        if turns and turns[-1][2]==k and a-turns[-1][1]<.8:
            turns[-1][1]=b
        else:turns.append([a,b,int(k)])
    return turns,(np.asarray(times),scores)


def separate(audio,profile):
    """Soft time-frequency masks from speaker-specific spectral envelopes.
    No source audio or speaker embeddings are written to disk.
    """
    times,scores=profile
    window=np.hanning(512).astype('float32')
    padded=np.pad(audio,(256,512))
    frames=np.lib.stride_tricks.sliding_window_view(padded,512)[::256]
    spec=np.fft.rfft(frames*window,axis=1)
    power=abs(spec)**2
    normalized=power/(power.sum(1,keepdims=True)+1e-8)
    clock=np.arange(len(frames))*.016
    labels=scores.argmax(1)
    masks=[]
    for k in range(scores.shape[1]):
        anchors=times[(labels==k)&(scores[:,k]>.45)]
        if not len(anchors):continue
        confident=np.min(abs(clock[:,None]-anchors),axis=1)<.27
        if not confident.any():continue
        envelope=normalized[confident].mean(0)+1e-7
        gain=np.interp(clock,times,np.maximum(scores[:,k],.02))
        masks.append((k,envelope[None,:]*gain[:,None]**2))
    if len(masks)<2:return []
    total=sum(m for _,m in masks)
    stems=[]
    for k,m in masks:
        chunks=np.fft.irfft(spec*(m/total),axis=1)*window
        track=np.zeros_like(padded)
        for i in (0,1):
            flat=chunks[i::2].reshape(-1)
            track[i*256:i*256+len(flat)]+=flat
        gain=np.tile(window[:256]**2+window[256:]**2,len(audio)//256+1)
        stems.append((k,np.asarray(track[256:256+len(audio)]/gain[:len(audio)],dtype='float32')))
    return stems


def decode(audio):
    if _asr is None:return []
    s=_asr.create_stream()
    s.accept_waveform(16000,audio)
    _asr.decode_stream(s)
    result=s.result
    words=[]
    for token,t in zip(result.tokens,result.timestamps):
        if token.startswith((' ','\u2581')) or not words:
            words.append([float(t),float(t)+.08,token.lstrip(' \u2581')])
        else:
            words[-1][1]=float(t)+.08
            words[-1][2]+=token
    # Subword pieces occasionally share one frame. Keep each complete word.
    for i in range(len(words)-2,-1,-1):
        words[i][0]=max(0.,min(words[i][0],words[i+1][0]-.04))
    for n,w in enumerate(words):
        limit=words[n+1][0] if n+1<len(words) else len(audio)/16000
        w[1]=min(limit,max(w[1],min(w[0]+.36,limit)))
    return [tuple(w) for w in words if w[2] and w[1]>w[0]]


def mark_uncertain(profile,uncertain):
    """Near ties between speaker embeddings indicate unreliable attribution."""
    if profile is None or uncertain is None:return
    times,scores=profile
    for t,row in zip(times,scores):
        best,second=sorted(row,reverse=True)[:2]
        if best-second<.06 and second>=.28:
            uncertain.append((float(t)-.375,float(t)+.375))


def identify(audio,regions,uncertain=None,reference=None,matches=None):
    """Speaker timing without an English decode for Hindi or gated segments."""
    with lock:
        load()
        turns,profile=voices(audio,regions,reference,matches)
        mark_uncertain(profile,uncertain)
        return turns,[],[]


def inspect_audio(audio,regions,languages,uncertain=None,reference=None,matches=None):
    if len(audio)<6*16000 or not (ROOT/'phase11-speaker.onnx').is_file():return [],[],[]
    with lock:
        load()
        turns,profile=voices(audio,regions,reference,matches)
        mark_uncertain(profile,uncertain)
        if _asr is None or 'hi' in languages or (languages and 'en' not in languages):return turns,[],[]
        # A full-mix pass preserves conversational context. Add one isolated
        # pass over secondary turns to check quieter voices and speaker changes.
        mixed=decode(audio)
        if profile is None:return turns,mixed,[]
        stems=separate(audio,profile)
        if not stems:return turns,mixed,[]
        replies=sum(x for k,x in stems if k!=0)
        intervals=[]
        for a,b,k in turns:
            if not k:continue
            a=max(0,a-.6)
            b=min(len(audio)/16000,b+.6)
            if intervals and a<=intervals[-1][1]:
                intervals[-1][1]=b
            else:intervals.append([a,b])
        if not intervals:return turns,mixed,[]
        pieces=[]
        mapping=[]
        cursor=0.
        for a,b in intervals:
            mapping.append((cursor,cursor+b-a,a))
            pieces.extend((replies[round(a*16000):round(b*16000)],np.zeros(4800,dtype='float32')))
            cursor+=b-a+.3
        words=decode(np.concatenate(pieces))
        verified=[(a+x-left,a+min(right,y)-left,w) for x,y,w in words
                  for left,right,a in mapping if left<=x<right]
        # Brief overlap can resemble neither voice strongly. Recheck the
        # strongest uncertain stretch on an isolated track with local context.
        times,scores=profile
        uncertain=[t for t,row in zip(times,scores)
                   if .18<max(row[1:])<.32 and max(row[1:])>row[0]]
        if len(uncertain)>=2:
            peak=max(uncertain,key=lambda t:sum(abs(t-x)<1.6 for x in uncertain))
            a=max(0,round(peak-2.5))
            b=min(len(audio)/16000,peak+5.5)
            if not any(x<=peak<=y for x,y in intervals):
                local=decode(replies[round(a*16000):round(b*16000)])
                verified.extend((x+a,y+a,w) for x,y,w in local if peak-1.1<x+a<peak+1.45)
        return turns,mixed,sorted(verified)


def token(w):
    return re.sub('[^a-z0-9]','',w[2].lower())


def consensus(primary,other,replies):
    """Merge only localized disagreements between time-compatible anchors."""
    if not primary or not other:return primary,0
    p=list(map(token,primary))
    q=list(map(token,other))
    diff=SequenceMatcher(None,p,q,autojunk=False)
    match=sum(n for _,_,n in diff.get_matching_blocks())/max(len(p),len(q))
    if match<.45:return primary,0
    out=[]
    for op,i,j,k,l in diff.get_opcodes():
        old,new=primary[i:j],other[k:l]
        left=primary[i-1][0] if i else 0
        right=primary[j][0] if j<len(p) else primary[-1][1]+.45
        if op=='equal' or not new or len(new)>14 or new[0][0]<left or new[-1][0]>=right:
            out.extend(old)
            continue
        support=sum(any(token(w)==token(v) and abs(w[0]-v[0])<.7 for v in replies) for w in new)
        split=''.join(p[i:j])==''.join(q[k:l])
        # Prefer an independently confirmed reply, split fused names, and
        # fill missing phrases between reliable anchors. Keep ambiguous tails.
        gap=right-left
        plausible=len(new)<=gap*7+1 and not any(len(t)>30 for t in q[k:l])
        choose=split or (support>=len(new)*.55 and len(new)>=len(old)) or (
            i>0 and j<len(p) and len(new)>len(old) and len(new)-len(old)<=6 and gap>.35)
        out.extend(new if plausible and choose else old)
    return [(a,min(b,out[i+1][0]) if i+1<len(out) else b,w)
            for i,(a,b,w) in enumerate(out)],round(match,3)

def reconcile(primary,other,replies,turns):
    fixed,agreement=consensus(primary,other,replies)
    if not agreement:return primary,0
    # In fast exchanges, prefer the transducer's continuous word clock when
    # it covers more speech and both engines agree on the surrounding context.
    duration=max(primary[-1][1],other[-1][1],1)
    switches=sum(a[2]!=b[2] for a,b in zip(turns,turns[1:]))
    if (switches>=3 and len(other)/duration>3.3 and agreement>=.8 and
        len(primary)<=len(other)<=1.18*len(primary) and
        abs(other[-1][1]-primary[-1][1])<1.25 and abs(other[0][0]-primary[0][0])<.7):
        fixed=other
    result=[]
    for a,b,w in fixed:
        if result and re.fullmatch(r'\.\d+[,!?]?',w) and result[-1][2].isdigit() and a-result[-1][1]<.25:
            start,_,left=result.pop()
            result.append((start,b,left+w))
        elif b>a:result.append((a,b,w))
    # Recover short, fast phrases hidden between two primary turns. Require
    # a distinct multi-word run entirely inside a gap and reject repeated ASR.
    for i in reversed(range(1,len(result))):
        a,b=result[i-1][1],result[i][0]
        if not .46<=b-a<=1.7:continue
        nearby=set(map(token,result[max(0,i-3):i+3]))
        extra=[w for w in replies if a-.05<=w[0]<b+.08 and token(w) not in nearby]
        if not 3<=len(extra)<=min(7,round((b-a)*8)):continue
        if len(set(map(token,extra)))<3:continue
        if any(right[0]-left[0]>.4 for left,right in zip(extra,extra[1:])):continue
        step=(b-a)/len(extra)
        result[i:i]=[(a+j*step,a+(j+1)*step,w) for j,(_,_,w) in enumerate(extra)]
    return result,agreement


def confidence(rating,agreement,turns,a,b):
    if not agreement:return rating
    changes=sum(x[2]!=y[2] and a<=y[0]<b for x,y in zip(turns,turns[1:]))
    # Disagreement caps confidence. Speaker changes are a review signal,
    # not evidence of an error when both engines heard the same words.
    rating['score']=min(rating['score'],round(100*agreement))
    if changes>=3:rating['reasons'].append('Rapid speaker changes')
    if agreement<.8:rating['reasons'].append('Transcripts differ')
    rating['agreement']=round(agreement*100)
    if rating['score']<45:rating['reject']=True
    return rating


def reaction_start(lines,a,b,events):
    """Require a strong late expression and a verbal restart after a boundary."""
    best=max(((s,t) for t,s in events if a<t<b),default=(0,0))
    strength,peak=best
    if strength<.64 or peak-a<12 or peak<a+.52*(b-a):return a,lines
    for i in range(1,len(lines)):
        x=lines[i][0]
        if not peak-4<=x<=peak-.3 or b-x<6:continue
        if not (lines[i-1][2].endswith(('.','?','!')) or x-lines[i-1][1]>.45):continue
        if token(lines[i]) not in {'oh','wait','wow','look','hey','whoa','no','arey','arre','dekho','kya'}:continue
        if any(s>.65 and a<t<x-3 for t,s in events):continue
        return max(a,lines[i-1][1],x-.18),lines[i:]
    return a,lines


def clipped_turns(turns,a,b,cuts=()):
    def stamp(t):
        return round(t-a-sum(max(0,min(t,y)-x) for x,y in cuts),3)
    return [[stamp(max(x,a)),stamp(min(y,b)),k] for x,y,k in turns
            if min(y,b)>max(x,a) and stamp(min(y,b))>stamp(max(x,a))]
