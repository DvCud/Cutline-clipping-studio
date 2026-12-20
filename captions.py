"""Caption timing, script normalization and repetition checks."""
import re
from hinglish import romanize

def clean(words):
    result=[]
    for start,end,raw in words:
        text=romanize(raw)
        if not text or len(text)>50 or re.search(r'(.{1,10})\1{5,}',text.lower()):
            continue
        # Cap repeated phrases while allowing conversational emphasis.
        result.append((start,end,text))
        tail=[x[2].lower().strip(',.!?') for x in result[-18:]]
        for size in range(1,len(tail)//3+1):
            if tail[-size:]==tail[-2*size:-size]==tail[-3*size:-2*size]:
                del result[-size:]
                break
    return result

def groups(words,begin,finish):
    group=[]
    for start,end,text in clean(words):
        if start>=finish or end<begin: continue
        if group and (start-group[-1][1]>.55 or end-group[0][0]>3.4 or
                      len(' '.join(w[2] for w in group))+len(text)>36 or
                      len(group)>=7 or group[-1][2].endswith(('.','!','?'))):
            yield group
            group=[]
        group.append((max(begin,start),min(finish,start+1.6,max(start+.08,end)),text))
    if group: yield group

def contains_hindi(words):
    from hinglish import DEV, has_urdu
    if any(DEV.search(t) or has_urdu(t) for _,_,t in words):
        return True
    common={'hai','hain','kya','nahi','nahin','bhai','kaise','aap','kaun','tum',
            'bahut','karo','karta','karna','saath','mujhe','mere','hum','abhi','theek'}
    return len({t.lower().strip('.,?!') for _,_,t in words} & common)>=2

def quality(words,regions,duration):
    """Compare speech coverage, implausible timings and repeated output."""
    cleaned=clean(words)
    if not cleaned: return (-10 if regions else 0),bool(regions)
    covered=0
    total=0
    for a,b in regions:
        t=a
        while t<b:
            total+=1
            covered+=any(x-.35<=t<=min(y,x+1.5)+.35 for x,y,_ in cleaned)
            t+=.4
    ratio=covered/max(1,total)
    bad=sum(y-x>2.3 or y<x for x,y,_ in words)
    losses=1-len(cleaned)/len(words)
    density=len(cleaned)/max(duration,1)
    score=ratio-1.8*losses-.18*bad-.2*max(0,density-4)
    return score, bool((total and ratio<.79) or bad or losses>.08 or density>4.5)

def safe_retry(original,alternative,regions,offset):
    """Reject prompt echoes, repetition and extended text over non-speech."""
    text=' '.join(w[2].lower() for w in alternative)
    if "hey, what's up? yeah, i'm here." in text or len(alternative)<.8*len(original):
        return False
    if len(clean(alternative))<.94*len(alternative): return False
    outside=sum(not any(left-.55<=a-offset<=right+.55 for left,right in regions)
                for a,_,_ in alternative)
    return outside<=max(3,.15*len(alternative))

def repair_timing(primary,backup,regions,offset):
    """Keep reliable speech around a timing failure using shared phrase anchors."""
    from difflib import SequenceMatcher
    bad=[i for i,(a,b,_) in enumerate(primary) if b-a>2.3 or b<a]
    if not bad: return primary
    def keys(words):
        return [re.sub(r'[^a-z0-9]','',t.lower()) for _,_,t in words]
    matches=SequenceMatcher(None,keys(primary),keys(backup),autojunk=False)
    left=right=None
    for i,j,n in matches.get_matching_blocks():
        if n<2: continue
        for k in range(n):
            a,b=i+k,j+k
            if abs(primary[a][0]-backup[b][0])>.65: continue
            if a<bad[0] and k>=1: left=(a,b)
            if a>bad[-1] and k+1<n and right is None: right=(a,b)
    if not left or not right: return primary
    i,j=left
    x,y=right
    fill=backup[j+1:y]
    if not fill or fill[0][0]<primary[i][0] or fill[-1][1]>primary[x][0]+.2:
        return primary
    if any(b<a or b-a>2.3 for a,b,_ in fill): return primary
    if not any(l<=b-offset and a-offset<=r for a,b,_ in fill for l,r in regions):
        return primary
    if not safe_retry([],fill,regions,offset): return primary
    return primary[:i+1]+fill+primary[x:]

def channel_spelling(words,title):
    if re.search(r'\bNEYOO\b',title,re.I):
        return [(a,b,re.sub(r'\b(?:Neo|Niyo+|Neyoo|नियो|नियू)\b','NEYOO',word,flags=re.I))
                for a,b,word in words]
    if not re.search(r'\bN3ON\b',title,re.I): return words
    return [(a,b,re.sub(r'\bNeon\b','N3ON',word)) for a,b,word in words]

def spread(lines,duration=None):
    result=[]
    for s in lines:
        tokens=s.text.strip().split()
        if s.end<=s.start or not tokens: continue
        end=min(s.end,duration) if duration is not None else s.end
        if end<=s.start:continue
        step=(end-s.start)/len(tokens)
        result.extend((s.start+i*step,s.start+(i+1)*step,t) for i,t in enumerate(tokens))
    return result

def longest_gap(path,duration):
    """Measure visible subtitle gaps, including the head and tail, without inferring silence."""
    if not path.exists(): return round(duration,2)
    def stamp(raw):
        h,m,s=raw.replace(',','.').split(':')
        return int(h)*3600+int(m)*60+float(s)
    gap=end=0
    for line in path.read_text('utf-8-sig').splitlines():
        if ' --> ' not in line: continue
        try: a,b=map(stamp,line.split(' --> '))
        except ValueError: continue
        gap=max(gap,a-end)
        end=max(end,b)
    return round(max(gap,duration-end),2)


def open_translation(words):
    """Detect a dangling English clause before accepting fast translation."""
    if not words:return True
    tail=' '.join(t.lower() for _,_,t in words[-4:]).strip()
    return bool(re.search(r"\b(?:(?:we|they|you) are|(?:i am|he is|she is|it is)|the|because|with|and|but|of|to|for)$",tail))

def contextual(words,title=''):
    """Normalize broadcast vocabulary only when supported by surrounding speech."""
    words=channel_spelling(words,title)
    keys=[re.sub('[^a-z0-9]','',w.lower()) for _,_,w in words]
    show=bool(re.search(r'\bbigg?\s*boss\b',title,re.I))
    hindi=contains_hindi(words)
    broadcast=show or bool(re.search(r'watch\s*party|episode|interview|podcast',title,re.I))
    common={'aapase':'aapse','aavaaj':'awaaz','aavaaz':'awaaz','aavaj':'awaaz',
            'pahali':'pehli','pahala':'pehla','pahale':'pehle','pahachaan':'pehchaan',
            'paichaan':'pehchaan','yaadh':'yaad','mujhako':'mujhko','muje':'mujhe',
            'yad':'yaad','aapako':'aapko','tumako':'tumko','tumhaaraa':'tumhara','kuchh':'kuch'}
    tv={'sijan':'season','seejan':'season','seezan':'season','episod':'episode',
        'rilaaks':'relax','rilaiks':'relax','problam':'problem','praablam':'problem',
        'phainal':'final','audiyans':'audience','votar':'voter','interavyoo':'interview',
        'hostt':'host','phainale':'finale'}
    result=[]
    for i,(a,b,w) in enumerate(words):
        k=keys[i]
        prev=keys[i-1] if i else ''
        nxt=keys[i+1] if i+1<len(keys) else ''
        change=common.get(k) if hindi else None
        if broadcast and hindi:
            change=tv.get(k,change)
            if k=='vet' and nxt in ('kar','karna','karo','karta','karti'):change='wait'
            if k=='to' and nxt in ('hai','bhi','sab','kar','phir','hoga','kya','ab','fir','ye','main'):change='toh'
        if show:
            if k in ('big','bigg') and nxt in ('boss','bos'):change='Bigg'
            if k in ('boss','bos') and prev in ('big','bigg'):change='Boss'
            if k in ('salmaan','salman','salmaa') and hindi:change='Salman'
        if change:w=re.sub('[A-Za-z0-9]+',change,w,count=1)
        if hindi and k=='ko' and prev in ('much','mujh','tujh','hum','un') and result and a-result[-1][1]<.12:
            start,_,last=result[-1]
            if last.lower()==prev:
                result[-1]=(start,b,('mujh' if prev=='much' else prev)+w)
                continue
        if hindi and k in ('ki','ka','ko','ke','se') and prev=='aap' and result and a-result[-1][1]<.2:
            start,_,last=result[-1]
            if last.lower()=='aap':
                result[-1]=(start,b,last+w)
                continue
        result.append((a,b,w))
    return result
