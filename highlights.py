"""Speech-aware candidate scoring and diversity across an entire replay."""
import re
import numpy as np
from hinglish import romanize
import workflow, signals

def regions(audio):
    from faster_whisper.vad import get_speech_timestamps
    return [(item['start']/16000,item['end']/16000) for item in
            get_speech_timestamps(audio,min_silence_duration_ms=320,
                                  min_speech_duration_ms=200,speech_pad_ms=80)]

@workflow.trace('speech_activity','model')


def candidates(audio,weights=None,seconds=36):
    span=seconds*10
    n=len(audio)//1600
    if n<50: return []
    rms=np.sqrt(np.mean(audio[:n*1600].reshape(-1,1600)**2,axis=1))
    if rms.max()<.0001: return []
    db=20*np.log10(np.maximum(rms,1e-5))
    speech=np.zeros(n)
    for start,end in regions(audio): speech[round(start*10):round(end*10)]=1
    # A pause close to the boundary is preferable to a mid-sentence cut.
    def cut(center,lo,hi):
        idx=np.arange(max(0,center-40,lo),min(n,center+41,hi))
        if not len(idx): return min(n,center)
        return int(idx[np.argmin(db[idx]+speech[idx]*16+.35*abs(idx-center))])
    choices=[]
    for pos in range(0,max(1,n-span+40),20):
        a=cut(pos,0,n)
        b=n if pos+span>=n else cut(pos+span,a+span-80,n)
        if b-a<min(n,span-120): continue
        v=speech[a:b]
        e=db[a:b]
        coverage=v.mean()
        if np.max(e)<-60: continue
        contrast=np.clip((np.percentile(e,93)-np.percentile(e,40))/16,0,1)
        interaction=min(np.count_nonzero(np.diff(v)>0)/5,1)
        # Prefer a reaction inside the clip over a loud entrance or a silent lead.
        center=e[len(e)//4:len(e)*4//5]
        lift=np.clip((np.percentile(center,95)-np.median(e[:max(1,len(e)//5)]))/16,0,1)
        score=(1.8*min(1,coverage/.72)+.5*interaction+.6*contrast+.45*lift
               +.35*v[:40].mean()+.25*v[-40:].mean()-.6*(e<-55).mean())
        choices.append((float(score)+signals.bonus(weights,a/10,b/10),a/10,b/10))
    kept=[]
    for item in sorted(choices,reverse=True):
        if all(item[2]<=x or item[1]>=y for _,x,y in kept): kept.append(item)
    return kept

def terms(words):
    return re.findall(r'[a-z0-9]+',romanize(' '.join(t for _,_,t in words)).lower())

def content_score(words,duration):
    tokens=terms(words)
    if not tokens: return -2
    variety=len(set(tokens))/len(tokens)
    density=len(tokens)/max(1,duration)
    # A music break between two conversations can be mistaken for a reaction.
    last=0
    gaps=[]
    for start,end,_ in sorted(words):
        gaps.append(max(0,start-last))
        last=max(last,min(end,start+1.6))
    gaps.append(max(0,duration-last))
    interruption=min(4,max(0,max(gaps)-3)*.5)
    hook=bool(set(tokens[:18]) & {'how','why','what','imagine','wait','kya','kyun','kaise','dekho','suno','agar'})
    payoff=bool(set(tokens) & {'because','actually','finally','but','isliye','lekin','kyunki','phir','matlab'})
    return (.8*min(1,density/1.8)+.7*variety+.4*hook+.3*payoff-interruption
            +.25*words[-1][2].endswith(('.','!','?','।'))-.6*max(0,density-4))

def diverse(items,limit,duration,transcripts=None):
    """Use soft penalties so short or sparse streams can still fill a request."""
    remaining=sorted(items,reverse=True)
    selected=[]
    transcripts=transcripts or {}
    terms_by_time={a:set(terms(words)) for a,words in transcripts.items()}
    gap=min(600,duration/max(2,limit*1.5))
    while remaining and len(selected)<limit:
        def value(item):
            score,a,b=item
            for _,x,y in selected:
                score-=2.1*max(0,1-abs(a-x)/max(gap,1))
                left,right=terms_by_time.get(a,set()),terms_by_time.get(x,set())
                score-=2.5*len(left&right)/max(1,len(left|right))
            return score
        best=max(remaining,key=value)
        selected.append(best)
        remaining.remove(best)
    return selected

def fresh(pool,prior,limit):
    """Prefer previously unseen ranges, backfill by score only if necessary."""
    if not prior: return pool
    free=[]
    repeats=[]
    for item in pool:
        _,a,b=item
        overlap=max(min(b,y)-max(a,x) for x,y in prior)
        (repeats if overlap>2 else free).append(item)
    return free+sorted(repeats,reverse=True)[:max(0,limit-len(free))]
