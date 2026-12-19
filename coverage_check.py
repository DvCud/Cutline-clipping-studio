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
    elif not lines[-1][2].rstrip().endswith(('.','!','?','।')) or lines[-1][2].endswith('...'):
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
    if not (repeated or trailing or clipped or not complete(-1)):return end,lines
    candidates=pauses or [i for i,(_,stop,_) in enumerate(lines[:-1]) if complete(i) and stop-start>=13 and end-stop<=12]
    if not candidates:return end,lines
    i=candidates[-1]
    return min(end,lines[i][1]+.18,lines[i+1][0]),lines[:i+1]
