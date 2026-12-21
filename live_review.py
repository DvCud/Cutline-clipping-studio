"""Conservative audio-only fallbacks for live sections."""
from collections import defaultdict
import numpy as np
import quality_gate


def conversation(regions, duration):
    """Discard isolated lead-in chatter before a sustained exchange."""
    for i in range(len(regions)-1, 0, -1):
        start = regions[i][0]
        if start-regions[i-1][1] < 6 or duration-start < 13:
            continue
        if sum(b-a for a,b in regions[:i]) < 4 and sum(b-a for a,b in regions[i:]) >= 9:
            return regions[i:]
    return regions


def foreground(audio, turns):
    """Require repeated, sustained, consistently louder turns. Identity is unknown."""
    levels = defaultdict(list)
    length = defaultdict(float)
    for a,b,label in turns:
        if b-a < .65:
            continue
        part = audio[round(a*16000):round(b*16000)]
        if len(part) < 8000:
            continue
        levels[label].append(float(10*np.log10(np.mean(part*part)+1e-10)))
        length[label] += b-a
    if len(levels) < 2:
        return None
    ranks = sorted(((np.median(v),k) for k,v in levels.items()),key=lambda row:row[0],reverse=True)
    level,key = ranks[0]
    if level < -35 or level-ranks[1][0] < 5 or length[key] < 5 or len(levels[key]) < 2:
        return None
    return key


def select(words, turns, label, uncertain):
    result=[]
    for a,b,text in words:
        if b<=a or quality_gate.overlap(uncertain,a,b)>0:
            continue
        if any(x< b and y>a and k!=label for x,y,k in turns):
            continue
        if any(x<=(a+b)/2<y and k==label for x,y,k in turns):
            result.append((a,b,text))
    return result


def sparse(regions, duration):
    return (duration>=15 and len(regions)>=3 and
            (sum(b-a for a,b in regions)<duration*.65 or
             any(c-b>=5 for (_,b),(c,_) in zip(regions,regions[1:]))))


def decode(engine, audio, regions, confidence):
    import captions, speech_review, workflow
    left=max(0,regions[0][0]-.2)
    right=min(len(audio)/16000,regions[-1][1]+.2)
    sample=speech_review.suppress(audio,regions)[round(left*16000):round(right*16000)]
    words=[]
    with workflow.step('isolated_hindi','model'):
        segments,_=engine.transcribe(sample,language='hi',beam_size=2,temperature=0,
            vad_filter=True,word_timestamps=True,condition_on_previous_text=False)
        for seg in segments:
            if seg.no_speech_prob>.65 and seg.avg_logprob<-.8:
                continue
            batch=seg.words or []
            if not batch:
                continue
            tokens=[w.word.strip().lower() for w in batch]
            # The consonant-run check in suspicious() only applies to Latin script.
            repeated=len(tokens)>=8 and len(set(tokens))<=2
            if (repeated or (all(t.isascii() for t in tokens) and quality_gate.suspicious(tokens))
                    or (len(batch)>=5 and seg.avg_logprob<-.85
                        and np.mean([w.probability for w in batch])<.28)):
                # Leave a gap for the bounded retry rather than publishing a guess.
                continue
            for word in batch:
                a,b=left+word.start,min(right,left+word.end)
                if b<=a or not word.word.strip() or not quality_gate.overlap(regions,a-.12,b+.12):
                    continue
                words.append((a,b,word.word.strip()))
                confidence.append((a,float(word.probability)))
    return captions.clean(words)
