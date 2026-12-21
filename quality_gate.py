"""Local acoustic and transcript evidence. Scores are heuristics, not probabilities."""
import re
from collections import Counter
import numpy as np


def overlap(intervals,a,b):
    return sum(max(0,min(b,y)-max(a,x)) for x,y in intervals)


def classify(audio,regions):
    """Detect sustained accompaniment or stationary noise in two-second blocks."""
    spans=[]
    for pos in range(0,len(audio),32000):
        block=audio[pos:pos+32000]
        frames=block[:len(block)//640*640].reshape(-1,640)
        if len(frames)<12:continue
        a,b=pos/16000,(pos+len(block))/16000
        fraction=overlap(regions,a,b)/(b-a)
        if fraction>.35:continue
        levels=10*np.log10(np.mean(frames**2,axis=1)+1e-12)
        power=abs(np.fft.rfft(frames*np.hanning(640)))**2+1e-12
        bass=np.median(power[:,1:6].sum(1)/power.sum(1))
        flat=np.median(np.exp(np.log(power).mean(1))/power.mean(1))
        if np.median(levels)<-52:label='silence'
        elif np.std(levels)<5 and bass>.28 and flat<.35:label='music'
        elif np.std(levels)<4 and flat>.16:label='noise'
        elif not fraction:label='background'
        else:continue
        spans.append((a,b,label))
    return spans


def windows(duration,regions,spans):
    """Keep complete speech islands with padding. Ignore short VAD misses."""
    blocked=sum(y-x for x,y,k in spans if k in ('noise','music'))
    if not regions:return []
    if blocked<3.5:return [(0,duration)]
    groups=[]
    for a,b in regions:
        if groups and a-groups[-1][1]<3.5:groups[-1][1]=b
        else:groups.append([a,b])
    return [(max(0,a-.38),min(duration,b+.35)) for a,b in groups if b-a>=.45]


def suspicious(tokens):
    if len(tokens)<6:return False
    counts=Counter(tokens)
    if counts.most_common(1)[0][1]>=max(5,len(tokens)*.55):return True
    if len(tokens)>=9 and len(counts)<=3:return True
    # Noisy music is often decoded as a run of slightly different initials.
    short=[t for t in tokens if 2<=len(t)<=4 and not re.search('[aeiou]',t)]
    return len(short)>=max(5,len(tokens)*.60)


def clean(lines,regions):
    """Remove unsupported or repetitive runs without deleting a real repeated reply."""
    bad=set()
    for i in range(max(0,len(lines)-7)):
        group=lines[i:i+8]
        if group[-1][0]-group[0][0]>5:continue
        keys=[re.sub(r'\W','',t.lower()) for _,_,t in group]
        if suspicious(keys) and overlap(regions,group[0][0],group[-1][1])<1.5:
            bad.update(range(i,i+8))
    return [w for i,w in enumerate(lines) if i not in bad]


def assess(lines,a,b,regions,spans,confidence=()):
    if not lines:return dict(score=0,reasons=['No subtitles'],reject=True)
    tokens=[re.sub(r'\W','',w.lower()) for _,_,w in lines]
    unsupported=sum(not overlap(regions,x-.35,y+.35) for x,y,_ in lines)/len(lines)
    noise=overlap([(x,y) for x,y,k in spans if k in ('music','noise')],a,b)/max(.1,b-a)
    coverage=overlap(regions,a,b)
    missed=sum(max(0,min(y,b)-max(x,a)) for x,y in regions
               if not any(s<y and e>x for s,e,_ in lines))
    issues=[]
    score=90-50*unsupported-40*noise-40*missed/max(.1,coverage)
    probs=[p for t,p in confidence if a<=t<b and 0<=p<=1]
    if probs:
        mean=sum(probs)/len(probs)
        score-=max(0,.95-mean)*62
        if mean<.64:issues.append('Low recognition confidence')
        if len(probs)>=5 and mean<.28:score=min(score,35)
    if suspicious(tokens):
        issues.append('Repetitive captions')
        score-=65
    if noise>.35:issues.append('Music or background noise')
    if regions and unsupported>.35:issues.append('Weak speech alignment')
    if missed>1.5:issues.append('Missing dialogue')
    if len(lines)/max(.1,b-a)>5.5:
        issues.append('Excessive reading speed')
        score-=35
    if not regions and spans:issues.append('No confirmed speech')
    if len(tokens)<12:
        score-=12
        issues.append('Short speech sample')
    if any(len(w)>4 and re.search(r'(?:aa|ee|oo).*(?:aa|ee|oo)',w) for w in tokens):
        score-=8
        issues.append('Check Roman spelling')
    score=int(np.clip(round(score),0,100))
    return dict(score=score,reasons=issues,reject=bool(score<45 or noise>.5 or
                (not regions and spans) or 'Repetitive captions' in issues))

def reactions(ffmpeg,path,duration,previous=None,camera_box=None):
    """Sample only a verified camera tile. Motion is a ranking hint, never identity."""
    import subprocess,framing
    if duration<4:return []
    try:
        cmd=[ffmpeg,'-v','error','-i',str(path),'-an','-t',str(duration),
             '-vf','fps=3,scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2',
             '-pix_fmt','rgb24','-f','rawvideo','-']
        raw=subprocess.run(cmd,capture_output=True,check=True,timeout=18).stdout
        frames=np.frombuffer(raw,dtype=np.uint8).reshape(-1,360,640,3)
        if len(frames)<5:return []
        sample=frames[np.linspace(0,len(frames)-1,min(len(frames),9),dtype=int)]
        tile=framing.small_camera(sample,previous) or framing.inset(sample) or framing.side_panel(sample)
        if not tile:return []
        key,w,h=tile[:3]
        width,height=round(w*640),round(h*360)
        x=640-width if key in ('tr','br','right') else 0
        y=round(tile[3]*360) if len(tile)>3 else (360-height if key[0]=='b' else 0)
        if camera_box is not None:camera_box.extend((x,y,width,height))
        observations=[]
        for i,frame in enumerate(frames):
            found=framing.faces(frame[y:y+height,x:x+width],expression=True)
            if len(found)==1:observations.append(((i+.5)/3,*found[0]))
        return reaction_scores(observations)
    except (OSError,RuntimeError,ValueError,ImportError,subprocess.SubprocessError):
        return []


def reaction_scores(observations):
    if len(observations)<4:return []
    resting=float(np.median([o[4] for o in observations]))
    result=[]
    expression=len(observations[0])>=7
    if expression:
        brow,stretch=np.median(np.asarray(observations)[:,5:7],axis=0)
    for left,right in zip(observations,observations[1:]):
        t,x,y,w,mouth=right[:5]
        if t-left[0]>1.5 or min(w,left[3])<.1:continue
        movement=((x-left[1])**2+(y-left[2])**2)**.5/w
        # Suppress tracking jumps and ordinary mouth movement.
        if movement>.65:continue
        value=min(1.,max(0.,mouth-resting-.03)*8+max(0.,movement-.1)*1.8)
        if expression:
            lift=max(0,right[5]-brow-.018)
            smile=max(0,right[6]-stretch-.04)
            value=min(1.,value+lift*7+smile*4)
        if value>.19:
            event=(round(t,3),round(float(value),3))
            if result and event[0]-result[-1][0]<1.25:
                if event[1]>result[-1][1]:result[-1]=event
            else:result.append(event)
    return result


def reaction_bonus(events,a,b):
    values=[s for t,s in events if a+.25<t<b-.25]
    return round(min(.85,.6*max(values,default=0)+.08*sum(values)),3)


def speech_end(end,limit,regions,words):
    # Keep a trailing syllable or brief laugh, never the next line.
    release=next((y for x,y in regions if x<end<y),end)
    if release==end:return end
    following=min((a for a,_,_ in words if a>=end),default=limit)
    return min(end+1.3,release+.1,following,limit)
