"""Explainable moment scoring. No network calls or model inference."""
import hashlib
import re

import coverage_check

WEIGHTS={'Opening':20,'Content':20,'Reaction':15,'Audience':15,
         'Context':15,'Speech clarity':10,'Originality':5}
CUES={
 'gaming':r'\b(?:clutch(?:ed)?|ace|headshot|chicken dinner|squad wipe|match point|victory|we won|jeet gaye|last kill|1v[2-5])\b',
 'humor':r'\b(?:lol|lmao|hilarious|funniest|punchline|haha(?:ha)*|mazaak|mazak|hasi|haso|joke|laughs?)\b',
 'insight':r'\b(?:the (?:reason|secret|lesson|problem)|turns out|what i learned|actually|here.s how|because|kyunki|isliye|matlab|wajah)\b',
 'debate':r'\b(?:unpopular opinion|disagree|controversial|debate|wrong about|galat|sehmat nahi|myth)\b',
 'reaction':r'\b(?:wow|omg|arey|arre|insane|crazy|kya baat|no way|unbelievable|let.s go)\b',
 'story':r'\b(?:but then|then|until|finally|but|lekin|phir|fir|tabhi|instead|suddenly)\b',
 'payoff':r'\b(?:finally|won|fixed|solved|result|answer|that.s why|ho gaya|jeet|khatam|isliye|turns out)\b',
}
PATTERNS={k:re.compile(v) for k,v in CUES.items()}
HOOK=re.compile(r'\b(?:why|what|how|imagine|wait|watch|here.s|never|kya|kyun|kaise|dekho|suno|agar)\b')
TRAILING=set('and or because if but the a an to with of that when although aur kyunki lekin agar ki jab par'.split())


def complete(text):
    return text.lower().strip('.,!?') not in TRAILING and not text.endswith(('...', '…')) and (
        text.endswith(('.', '!', '?', '।')) or coverage_check.resolved([(0,0,text)]))


def fingerprint(text):
    tokens=re.findall(r'\w+',text.lower())
    if len(tokens)<16:return []
    # Compare ordered phrases rather than keywords common to the whole channel.
    grams={hashlib.blake2s(' '.join(tokens[i:i+5]).encode(),digest_size=8).hexdigest()
           for i in range(len(tokens)-4)}
    return sorted(grams)[:32] if len(grams)>=10 else []


def duplicate(sig,history):
    if not sig:return False
    return any(len(set(sig).intersection(old))>=.8*max(len(sig),len(old)) for old in history if old)


def share_potential(parts,tags,gap):
    # Ranking heuristic, never a probability of views or shares.
    cues=[]
    if parts['Opening']>=16:cues.append('Strong opening')
    if 'payoff' in tags and 'ending' in tags:cues.append('Resolved payoff')
    if parts['Reaction']>=8:cues.append('Reaction')
    if (parts['Audience'] or 0)>=9:cues.append('Audience peak')
    if 'question' in tags and 'payoff' in tags:cues.append('Question answered')
    blocked=gap>=5 or parts['Originality']==0 or 'ending' not in tags
    level='High' if not blocked and len(cues)>=3 else 'Moderate' if not blocked and len(cues)>=2 else 'Limited'
    return dict(level=level,cues=cues,bonus={'High':.5,'Moderate':.2,'Limited':0}[level])


def assess(lines,seconds,reaction=0,audience=None,clarity=None,history=()):
    if not lines:return dict(score=None,traits=[],reasons=['No speech to assess'],parts={})
    text=' '.join(w for _,_,w in lines).lower()
    words=text.split()
    if not words:return assess([],seconds)
    opening=' '.join(words[:12])
    tags={k for k,p in PATTERNS.items() if p.search(text)}
    question='?' in opening or bool(HOOK.search(opening))
    if question:tags.add('question')
    if reaction or '!' in text:tags.add('reaction')
    if len(words)>=seconds*1.2:tags.add('speech')
    tags.add('short' if seconds<30 else 'longer')
    gap=max((y[0]-x[1] for x,y in zip(lines,lines[1:])),default=0)
    if gap<5:tags.add('coverage')
    if complete(words[-1]):tags.add('ending')
    if '?' in text and len(text.split('?',1)[1].split())>=5 and 'ending' in tags:tags.add('payoff')
    if 'gaming' in tags and re.search(r'\b(won|victory|jeet|clutched)\b',text):tags.add('payoff')
    if 'humor' in tags and 'story' in tags:tags.add('payoff')
    reasons=[label for k,label in [('question','Opening question or hook'),('gaming','Gaming highlight'),
        ('humor','Humor cue'),('insight','Explanation'),('debate','Debate cue'),('story','Story turn'),
        ('payoff','Outcome'),('ending','Complete ending')] if k in tags]
    if reaction:reasons.append('Facecam reaction')
    if gap>=4:reasons.append('Long speech gap')
    if 'ending' not in tags:reasons.append('Check ending')
    hook=question or '!' in opening or any(PATTERNS[k].search(opening) for k in ('reaction','gaming','debate'))
    context=5+7*('ending' in tags)+3*('payoff' in tags)-min(8,max(0,gap-2)*2)
    if words[0] in ('and','but','aur','lekin','because'):context-=3
    variety=min(1,len(set(words))/len(words)*1.7)
    content=5*variety+5*min(1,len(words)/max(1,seconds*1.5))+5*bool(tags&{'gaming','humor','insight','debate','story'})+5*('payoff' in tags)
    parts={'Opening':20 if hook else 8,'Content':round(content),
           'Reaction':min(15,round(15*reaction/.85)+6*('reaction' in tags)),
           'Audience':None if audience is None else round(15*max(0,min(1,audience))),
           'Context':max(0,round(context)),
           'Speech clarity':None if clarity is None else round(clarity/10),
           'Originality':None}
    if history:
        sig=fingerprint(text)
        if sig:parts['Originality']=0 if duplicate(sig,history) else 5
    total=sum(WEIGHTS[k] for k,v in parts.items() if v is not None)
    return dict(score=round(100*sum(v or 0 for v in parts.values())/total),traits=sorted(tags),
                reasons=reasons or ['Limited evidence'],parts=parts,weights=WEIGHTS,
                sharePotential=share_potential(parts,tags,gap))


def include_setup(words,index):
    """Keep a short preceding question or setup when an answer starts the cut."""
    if index<=0 or index>=len(words):return index
    prev=words[index-1]
    if words[index][0]-prev[1]>1.5:return index
    reply=words[index][2].lower().strip(',.!?')
    if not prev[2].endswith('?') and reply not in ('because','kyunki','isliye','actually','lekin','but','then','phir'):
        return index
    start=index-1
    while start and not complete(words[start-1][2]) and words[start][0]-words[start-1][1]<.8:
        if words[index][0]-words[start-1][0]>6:return index
        start-=1
    return start if words[index][0]-words[start][0]<=6 else index


def category(lines):
    text=' '.join(w for _,_,w in lines).lower()
    return next((k for k in ('gaming','humor','debate','insight') if PATTERNS[k].search(text)),None)
