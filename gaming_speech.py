"""Dual-language decoding for Hindi esports broadcasts. All times local to a window."""
import re
import captions

GAMES=re.compile(r'\b(?:esports?|gaming|gameplay|lcq|vct|valorant|bgmi|pubg|cs2|counter.strike|fortnite|warzone|codm|free fire|apex legends|ranked|scrims?|dota|minecraft|gta|watchparty|watch party)\b',re.I)
HINDI=set('hai hain ho hoon yaar bhai mujhe tumhe tum tumko meko merko meri mera mere agar abhi thori thodi kya nahi nahin tha thi main mein pata itna itni dekho chahiye kaise karna karne kar raha wali wala bhi bahut apna aapko jisamen'.split())
STYLE="Bhai, ye kya play tha! Aapko kya lagta hai? Mujhe nahi pata, but I think abhi bhi chance hai. Meri aim aaj achhi nahi hai yaar."
HINDI_STYLE="Bhai, ye toh bahut achha play tha. Mujhe lagta hai ki tum stream pe ho. Haan, ye game ka best round tha. Maine pehle bhi bola tha ki agar aim improve karna hai toh thoda practice kar lo. I think we can win this match. Kya kar rahe ho yaar?"
TERMS="Valorant, esports, LCQ, rank, Radiant, ace, clutch, headshot, crosshair, aim, sensitivity, DPI, mousepad, keyboard, controller, frag, round, defense, timeout, team, spike, clutch, Operator, Vandal, Phantom"
GENERAL="Hinglish esports livestream. Bhai, yeh round kaise jeeta? Aim, headshot, clutch, ace, pistol, rifle, sniper, map, mousepad, sensitivity, FPS, rank, teammates, attack, defense, match, tournament."

def key(t):
    return re.sub('[^a-z0-9]','',t.lower())

def combine(english,hindi):
    # Retain the English commentary unless a local phrase has multiple Hindi
    # markers and plausible timing. Do not splice over an unaligned pause.
    result=list(english)
    spans=[]
    for word in hindi:
        if not spans or word[0]-spans[-1][-1][1]>.85: spans.append([])
        spans[-1].append(word)
    for span in spans:
        markers=[i for i,(_,_,t) in enumerate(span) if key(t) in HINDI]
        if len(markers)<2: continue
        first=max(0,markers[0]-1)
        last=min(len(span),markers[-1]+1)
        # Align joins on nearby shared words, even if the two clocks drift.
        for j in range(last,min(last+5,len(span))):
            if any(key(t)==key(span[j][2]) and abs(a-span[j][0])<.65 for a,_,t in english):
                last=j
                break
        start,end=span[first][0],span[last-1][1]
        if end-start<.45 or last-first>6*(end-start)+3: continue
        # Stop at a long token rather than deleting another speaker's reply.
        if any(b-a>1.8 for a,b,_ in span[first:last]): continue
        left=[w for w in result if (w[0]+w[1])/2<start]
        right=[w for w in result if (w[0]+w[1])/2>=end]
        old=[w for w in result if start<=(w[0]+w[1])/2<end]
        if len(old)>2*(last-first) or sum(key(t) in HINDI for _,_,t in old)>=len(markers): continue
        insert=span[first:last]
        if left and key(left[-1][2])==key(insert[0][2]):left.pop()
        if last<len(span):
            anchor=next((n for n,w in enumerate(result) if key(w[2])==key(span[last][2])
                         and abs(w[0]-span[last][0])<.65 and w[0]>start),None)
            if anchor is not None: right=result[anchor:]
        if right and key(right[0][2])==key(insert[-1][2]):right.pop(0)
        if right and right[0][0]<insert[-1][0]:
            # Anchor disagreement can cover more than one quick Hindi word.
            if insert[-1][0]-right[0][0]>.65: continue
            boundary=right[0][0]
            insert=list(insert)
            for n in reversed(range(len(insert))):
                a,b,t=insert[n]
                if a<boundary: break
                insert[n]=(boundary-.06,boundary,t)
                boundary-=.06
            if boundary<start: continue
        result=left+insert+right
    return [(a,max(a,min(b,result[i+1][0])) if i+1<len(result) else max(a,b),t)
            for i,(a,b,t) in enumerate(result)]

def decode(engine,audio,regions=(),confidence=None):
    evidence=[]
    short=len(audio)<=30*16000
    def run(language,**options):
        segments,_=engine.transcribe(audio,language=language,beam_size=1,temperature=0,
            word_timestamps=True,vad_filter=options.pop("vad_filter",False),condition_on_previous_text=False,**options)
        items=[x for s in segments for x in s.words or []]
        if language=='hi':
            evidence.extend((float(x.start),float(x.probability)) for x in items
                            if isinstance(getattr(x,'probability',None),(int,float)))
        return captions.clean([(x.start,x.end,x.word.strip()) for x in items])
    # Hindi is already established by language detection. Avoid an English
    # transcription pass translating entire Hindi exchanges into English.
    if any(right[0]-left[1]>=4 for left,right in zip(regions,regions[1:])):
        # Skip long pauses in the encoder, restoring timestamps via Whisper's VAD.
        hi=run('hi',vad_filter=True,initial_prompt='Haan bhai, main toh abhi stream pe hoon. Aap kaise ho?')
    else:
        hi=run('hi',initial_prompt=HINDI_STYLE,chunk_length=28,
               no_repeat_ngram_size=5,repetition_penalty=1.05)
    markers=sum(key(t) in HINDI for _,_,t in hi)
    if markers>=max(2,len(hi)*.10) and len(hi)>=len(audio)/16000*.55:
        if confidence is not None:confidence.extend(evidence)
        return polish(hi)
    # Sparse Hindi amidst English casting still benefits from dual decoding.
    en=run('en',initial_prompt=GENERAL,chunk_length=10) if short else run('en',initial_prompt=STYLE,
        hotwords=TERMS,chunk_length=14,no_repeat_ngram_size=5)
    return polish(combine(en,hi))


def polish(result):
    # Preserve spoken abbreviations and common peripheral names in Latin text.
    spelling={'radiant':'Radiant','mp44':'MP44','spinbot':'SpinBot','redgear':'Redgear',
              'yooz':'use','chie':'chahiye','thori':'thodi','sonic':'Sonic','dpi':'DPI','fps':'FPS'}
    fixed=[]
    for a,b,t in result:
        token=key(t)
        if token in spelling:
            t=re.sub(r'[A-Za-z0-9]+',spelling[token],t,count=1)
        if fixed and (key(fixed[-1][2]),token) in [('spin','bot'),('red','gear'),('mouse','pad')]:
            start,_,last=fixed.pop()
            a=start
            t=spelling.get(key(last)+token,'mousepad')+t[len(token):]
        fixed.append((a,b,t))
    # Whisper sometimes places a whole phrase on one timestamp. Spread it
    # within the local interval so the subtitle writer doesn't drop a cue.
    for i in range(len(fixed)-2,-1,-1):
        a,b,t=fixed[i]
        next_start=fixed[i+1][0]
        if a>=next_start-.04:
            fixed[i]=(max(0,next_start-.06),next_start,t)
        elif b>next_start:
            fixed[i]=(a,next_start,t)
    return fixed
