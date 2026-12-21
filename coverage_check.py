"""Evaluate speech coverage without penalizing actual silence."""
import re
import captions, highlights, workflow

def gaps(words,regions):
    spans=[]
    for a,b in regions:
        cursor=a
        for start,end,_ in words:
            if start>b:break
            if end<=cursor:continue
            if start-cursor>=1.5:spans.append((cursor,start))
            cursor=max(cursor,end)
        if b-cursor>=1.5:spans.append((cursor,b))
    return spans

def repair(engine,audio,words,language,regions):
    for a,b in sorted(gaps(words,regions),key=lambda r:r[0]-r[1])[:2]:
        left=max(0,a-.35)
        sample=audio[int(left*16000):int((b+.35)*16000)]
        try:
            with workflow.step('repair_uncovered_speech','model'):
                segments,_=engine.transcribe(sample,language=language,beam_size=3,vad_filter=False,
                    word_timestamps=True,condition_on_previous_text=False,temperature=0)
                additions=[(max(a,left+w.start),min(b,left+w.end),w.word.strip())
                    for s in segments if getattr(s,'no_speech_prob',0)<.65 and getattr(s,'avg_logprob',0)>-1
                    for w in s.words or [] if a<=left+(w.start+w.end)/2<=b and w.end>w.start and w.word.strip()]
            if not additions or len(additions)>6*(b-a):continue
            if re.search('subscribe|thanks for watching|amara.org|subtitles by',' '.join(t for _,_,t in additions),re.I):continue
            candidate=sorted(words+additions)
            if (len(captions.clean(additions))==len(additions) and
                sum(y-x for x,y in gaps(candidate,regions))<sum(y-x for x,y in gaps(words,regions))):
                words=candidate
        except (RuntimeError,ValueError):continue
    return words

def report(lines,a,b,regions):
    issues=[]
    if not lines: issues.append('No captions')
    elif not resolved(lines) and not settled(lines,b,regions) and (not lines[-1][2].rstrip().endswith(('.','!','?','।')) or lines[-1][2].endswith('...')):
        issues.append('Check ending')
    if any(min(b,y)-max(a,x)>1.5 for x,y in gaps(lines,regions)):
        issues.append('Uncaptioned speech')
    return issues

def finish(lines,start,end):
    """Trim an incomplete closing utterance to its last strong pause."""
    if len(lines)<4:return end,lines
    tokens=[re.sub(r"[^\w']",'',t.lower()) for _,_,t in lines]
    complete=lambda i:lines[i][2].endswith(('.','?','!','।')) and not lines[i][2].endswith('...')
    repeated=any(tokens[i:i+4]==tokens[j:j+4] for i in range(max(0,len(lines)-18),len(lines)-7)
                 for j in range(i+4,len(lines)-3))
    pauses=[i for i,(_,stop,_) in enumerate(lines[:-1]) if complete(i) and stop-start>=13
            and end-stop<=11 and lines[i+1][0]-stop>=.5]
    trailing=tokens[-1] in {'the','with','but','because','and','or','to','if','ki','aur','lekin'}
    # A short terminal sound after a naming verb is often a partial word.
    clipped=len(tokens[-1])<=2 and tokens[-2] in {'call','called','named','says','the','to'}
    if not (repeated or trailing or clipped or not (complete(-1) or resolved(lines))):return end,lines
    candidates=pauses or [i for i,(_,stop,_) in enumerate(lines[:-1]) if complete(i) and stop-start>=13 and end-stop<=12]
    if not candidates:return end,lines
    i=candidates[-1]
    return min(end,lines[i][1]+.18,lines[i+1][0]),lines[:i+1]

def refine(lines,start,end,regions):
    """Separate a story from an unrelated moderation aside. Never fabricate punctuation."""
    if not lines:return start,end,[],['No captions']
    tokens=[re.sub(r"[^a-z0-9]",'',t.lower()) for _,_,t in lines]
    mod={'spam','spamming','moderator','mods','timeout','slowmode','ban'}
    for i,token in enumerate(tokens):
        if token not in mod or i<6:continue
        nearby=tokens[max(0,i-5):i+10]
        if not ({'chat','chatting','mods'} & set(nearby) or len(mod & set(tokens[i:]))>=2):continue
        if set(tokens[:i-5]) & (mod|{'chat'}):continue
        # Seek the beginning of the interjection, never cut through a phrase.
        cut=next((j for j in range(max(4,i-5),i+1) if tokens[j] in
                  ('ab','abhi','arey','arre','hey','wait','guys','ye','why','kya','what')
                  or lines[j-1][2].endswith(('.','!','?'))),None)
        if cut and lines[cut][0]-start>=5 and tokens[cut-1] not in ('and','but','aur','ki','to','the'):
            end=min(end,lines[cut][0],lines[cut-1][1]+.12)
            lines=lines[:cut]
        else:
            return start,end,lines,['Unrelated moderation aside']
        break
    end,lines=finish(lines,start,end)
    issues=report(lines,start,end,regions)
    last=re.sub('[^a-z]','',lines[-1][2].lower())
    if last in {'the','and','but','because','with','aur','lekin','ki','agar','kyunki'}:
        issues.append('Incomplete thought')
    return start,end,lines,issues


def quiet_cuts(lines,regions,start,end):
    """Compress only long VAD gaps with no independently timed words inside."""
    cuts=[]
    for (_,left),(right,_) in zip(regions,regions[1:]):
        if not start<left<right<end or right-left<2.8:continue
        # A word straddling either boundary is still speech.
        if any(a<right-.28 and b>left+.28 for a,b,_ in lines):continue
        cuts.append((left+.28,right-.28))
    return cuts


def retime(lines,cuts):
    def shift(t):
        return t-sum(max(0,min(t,y)-x) for x,y in cuts)
    return [(shift(a),shift(b),w) for a,b,w in lines]

def resolved(lines):
    """Speech in Roman Hindi often has no terminal punctuation."""
    if not lines:return False
    return re.sub('[^a-z]','',lines[-1][2].lower()) in {
        'hai','hain','tha','thi','theek','hoon','gaya','gayi','karo','hoga','hua','diya','liya','done'}

def pause_regions(audio,regions,weights=None):
    """Protect noisy gameplay or a scene change during a speech break."""
    import numpy as np
    if len(regions)<2:return regions
    threshold=max(.001,float(np.sqrt(np.mean(audio*audio)))*.22)
    merged=[regions[0]]
    for x,y in regions[1:]:
        a,b=merged[-1]
        if x-b>=2.8:
            window=audio[int((b+.25)*16000):int((x-.25)*16000)]
            active=weights is not None and any(v>.15 for v in weights[int(b)+1:int(x)])
            if active or not len(window) or np.sqrt(np.mean(window*window))>threshold:
                merged[-1]=(a,y)
                continue
        merged.append((x,y))
    return merged

def settled(lines,end,regions):
    """A sustained pause after a full phrase can substitute for punctuation."""
    if len(lines)<5 or end-lines[-1][1]<1.0:return False
    last=re.sub('[^a-z]','',lines[-1][2].lower())
    if not last or last in {'a','to','of','or','if','for','the','with','and','but','because','ki','aur','lekin','agar'}:
        return False
    return not any(min(y,end)-max(x,lines[-1][1]+.18)>.2 for x,y in regions)
