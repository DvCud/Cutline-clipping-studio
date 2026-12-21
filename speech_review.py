"""Bounded second pass for uncertain speech and Roman Hindi captions."""
import re
import numpy as np
import captions,workflow

ROMAN={'isake':'iske','usake':'uske','sabake':'sabke','jisake':'jiske','kisake':'kiske',
       'vaise':'waise','vahaan':'wahan','yahaan':'yahan','likhate':'likhte',
       'karate':'karte','rahate':'rehte','bolate':'bolte','milate':'milte','lagata':'lagta',
       'saamane':'saamne','pichhe':'peeche',
       'karake':'karke','aajakal':'aajkal','usako':'usko','isako':'isko',
       'samajha':'samajh','bahuta':'bahut','aisaa':'aisa','kaisaa':'kaisa','apanaa':'apna'}
GAME={'hedshot':'headshot','hedashot':'headshot','klach':'clutch','reelod':'reload',
      'reeloda':'reload','reecoil':'recoil','krosheyar':'crosshair','snayapar':'sniper',
      'vailorent':'Valorant','valo':'Valo','reepeek':'repeek',
      'hp':'HP','mvp':'MVP','ads':'ADS','bgmi':'BGMI','pubg':'PUBG'}


PAIRS={('head','shot'):'headshot',('cross','hair'):'crosshair',
       ('re','peek'):'repeek',('re','load'):'reload',('aim','bot'):'aimbot',
       ('mouse','pad'):'mousepad',('wall','bang'):'wallbang'}


def polish(words,title):
    import gaming_speech
    game=gaming_speech.GAMES.search(title or '')
    keys=[gaming_speech.key(t) for _,_,t in words]
    out=[]
    for i,(a,b,w) in enumerate(words):
        k=keys[i]
        if game and i and out and -.05<=a-words[i-1][1]<=.18:
            merged=PAIRS.get((keys[i-1],k))
            if merged and out[-1][2].isalnum() and re.fullmatch(r'[a-zA-Z]+[,.!?]*',w):
                start,_,_=out.pop()
                out.append((start,b,re.sub('[a-zA-Z]+',merged,w,count=1)))
                continue
        change=ROMAN.get(k)
        if game:change=GAME.get(k,change)
        if k=='bar' and i and keys[i-1] in ('ek','do','teen','har','kitni'):change='baar'
        if change:w=re.sub('[A-Za-z0-9]+',change,w,count=1)
        if i and a-words[i-1][1]>=.8 and out:
            x,y,z=out[-1]
            if z[-1:].isalnum():out[-1]=(x,y,z+'.')
        out.append((a,b,w))
    return out


def suppress(audio,regions):
    # Estimate the persistent background from non-speech frames only.
    padded=np.pad(audio,(256,512))
    frames=np.lib.stride_tricks.sliding_window_view(padded,512)[::256]
    t=np.arange(len(frames))*.016
    quiet=np.ones(len(t),bool)
    for a,b in regions:quiet&=(t<a-.08)|(t>b+.08)
    if quiet.sum()<12:return audio
    win=np.sqrt(np.hanning(512))
    spec=np.fft.rfft(frames*win)
    mag=np.abs(spec)
    floor=np.median(mag[quiet],axis=0)
    gain=np.clip(1-floor/(mag+1e-8),.35,1)
    result=np.fft.irfft(spec*gain)*win
    out=np.zeros_like(padded)
    for offset in (0,1):
        samples=result[offset::2].reshape(-1)
        out[offset*256:offset*256+len(samples)]+=samples
    return out[256:256+len(audio)]


def rescue(engine,audio,words,regions,confidence,retries=None):
    # Reject a timestamp pile-up outside detected speech before looking for gaps.
    bad=[t for t,p in confidence if p<.5]
    if regions and sum(t>regions[-1][1]+.25 for t in bad)>=3:
        cutoff=regions[-1][1]+.25
        words=[w for w in words if w[0]<cutoff and w[1]>w[0]]
        confidence[:]=[(t,p) for t,p in confidence if t<cutoff]
    candidates=[]
    for a,b in regions:
        if not .55<=b-a<=7:continue
        inside=[w for w in words if a<=(w[0]+w[1])/2<b]
        if not inside or sum(a<=t<b for t in bad)>=max(3,len(inside)*.5):
            candidates.append((a,b,inside))
    if not candidates:return words
    a,b,inside=candidates[0]
    left=max(0,a-1.6)
    sample=audio[int(left*16000):int((b+2.2)*16000)]
    sample=suppress(sample,[(x-left,y-left) for x,y in regions])
    extractor=getattr(engine,'feature_extractor',None)
    original={k:getattr(extractor,k) for k in ('n_samples','nb_max_frames') if hasattr(extractor,k)}
    try:
        if retries is not None:retries.append((a,b))
        with workflow.step('selective_hindi_retry','model'):
            segments,_=engine.transcribe(np.pad(sample,(4800,6400)),language='hi',temperature=0,
                beam_size=2,word_timestamps=True,initial_prompt="Hindi aur English mein baat karte hain.",condition_on_previous_text=False,vad_filter=False,
                chunk_length=max(3,int(len(sample)/16000)+2))
            found=[w for s in segments if s.no_speech_prob<.6 and s.avg_logprob>-.9
                   for w in s.words or [] if w.end>w.start and w.word.strip()]
        found=[w for w in found if a<=left+(w.start+w.end)/2-.3<b]
        if not found or len(found)>8*(b-a) or np.mean([w.probability for w in found])<.55:return words
        extra=captions.clean([(max(a,left+w.start-.3),min(b,left+w.end-.3),w.word.strip())
                              for w in found])
        if not extra or len(extra)<len(inside)*.7:return words
        if re.search('subscribe|thanks for watching|amara.org|subtitles by',' '.join(w[2] for w in extra),re.I):return words
        if any(w not in inside and w[0]<extra[-1][1] and w[1]>extra[0][0] for w in words):return words
        confidence[:]=[(t,p) for t,p in confidence if not a<=t<b]
        confidence.extend((max(a,left+w.start-.3),float(w.probability)) for w in found)
        return sorted([w for w in words if w not in inside]+extra)
    except (RuntimeError,ValueError,AttributeError):return words
    finally:
        for name,value in original.items():setattr(extractor,name,value)


def sentences(words):
    """Use neighboring words to disambiguate Roman Hindi within one utterance."""
    out=[]
    start=0
    for i,(_,end,text) in enumerate(words):
        if i+1<len(words) and words[i+1][0]-end<.75 and not text.endswith(('.','?','!')):
            continue
        sentence=words[start:i+1]
        start=i+1
        keys=[re.sub('[^a-z]','',w.lower()) for _,_,w in sentence]
        question=any(k in ('kaun','kyun','kyu','kaise','kab','kahaan','kahan','kitna','kitni') for k in keys)
        for n,(a,b,w) in enumerate(sentence):
            key=keys[n]
            nxt=keys[n+1] if n+1<len(keys) else ''
            prev=keys[n-1] if n else ''
            change={'nahin':'nahi','yeh':'ye','woh':'wo','yahan':'yahan','aapane':'aapne',
                    'unako':'unko','unake':'unke','aapaka':'aapka','aapaki':'aapki',
                    'chaahiye':'chahiye','chaahie':'chahiye','achchha':'achha',
                    'kahaan':'kahan','kyon':'kyun','kaunasa':'kaunsa'}.get(key)
            if key=='lie' and prev in ('ke','iske','uske','mere','tere','liye','aapke'):change='liye'
            if key=='pa' and nxt in ('raha','rahi','rahe','sakta','sakti'):change='paa'
            if key=='yah' and nxt not in ('yeah','yes'):change='ye'
            if key in ('mai','mein','main','me'):
                if prev in ('ghar','game','team','match','room','india','lobby','chat','school','college'):change='mein'
                elif nxt in ('hoon','hu','hun') or 'hoon' in keys[n+1:n+5]:change='main'
            if key in ('he','hey','hay') and prev in ('raha','rahi','hota','hoti','sakta','sakti','nahi'):change='hai'
            if key=='or' and prev in ('main','tum','aap','hum') and nxt in ('main','tum','aap','hum'):change='aur'
            if change:w=re.sub('[a-zA-Z]+',change,w,count=1)
            if n==0:w=w[:1].upper()+w[1:]
            if n==len(sentence)-1 and len(sentence)>=3 and w[-1:].isalnum():
                w+='?' if question else '.'
            out.append((a,b,w))
    return out
