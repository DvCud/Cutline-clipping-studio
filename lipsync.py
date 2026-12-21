"""Conservative visual speech gate for live clips with multiple voices."""
import subprocess
import numpy as np
import framing

FPS=12


def motion(samples):
    """Return times of mouth articulation on consecutive, stable face tracks."""
    active=[]
    for (t,x,y,w,m,*outer),(u,X,Y,W,M,*other) in zip(samples,samples[1:]):
        if u-t>1.1/FPS or abs(x-X)+abs(y-Y)>.25*w or abs(W-w)>.2*w:
            continue
        strong=max(m,M)>=.025 and abs(M-m)>=.012
        # Subtle openings require corroboration from the outer lip contour.
        subtle=(outer and other and max(m,M)>=.015 and abs(M-m)>=.006
                and (M-m)*(other[0]-outer[0])>0 and abs(other[0]-outer[0])>=.005)
        if strong or subtle:
            active.append((t+u)/2)
    return active


def matched(words,turns,active,uncertain=()):
    # Require sustained evidence for the same speaker, then gate each word.
    votes={}
    candidates=[]
    for word in words:
        a,b,_=word
        if any(start<b and end>a for start,end in uncertain):continue
        labels={k for start,end,k in turns if start<b and end>a}
        if turns and not any(start<=(a+b)/2<end for start,end,_ in turns):continue
        if turns and len(labels)!=1:continue
        label=next(iter(labels),None)
        hits=sum(a-.08<=t<=b+.08 for t in active)
        aligned=hits>=max(1,round((b-a)*3))
        score=votes.setdefault(label,[0,0])
        score[1]+=1
        if aligned:
            score[0]+=1
            candidates.append((word,label))
    ranked=sorted(((hits/(total+2),label) for label,(hits,total) in votes.items()
                   if hits>=2),reverse=True)
    if not ranked or (len(ranked)>1 and ranked[0][0]-ranked[1][0]<.1):
        return []
    hits,total=votes[ranked[0][1]]
    # Long turns can have sparse articulation. Require many observations and
    # a clear lead over every competing voice before relaxing coverage.
    if hits<.4*total and not (hits>=12 and hits>=.25*total and len(votes)>1):
        return []
    return [word for word,label in candidates if label==ranked[0][1]]


def select(ffmpeg,path,a,b,words,job):
    scores=job.get('voiceMatches')
    if scores is not None:
        import voice_profile
        if not any(a-.48<=t<=b+.48 and s>=.32 for t,s in scores):return []
        active=activity(ffmpeg,path,a,b,words,job)
        return voice_profile.filter_words(words,scores,job.get('speakers',[]),
                                          job.get('uncertainVoice',[]),active,job.get('separatedVoice',()))
    active=activity(ffmpeg,path,a,b,words,job)
    return matched(words,job.get('speakers',[]),active,job.get('uncertainVoice',()))


def activity(ffmpeg,path,a,b,words,job):
    box=job.get('cameraBox')
    if not box or not words:return []
    x,y,w,h=box
    # Crop before RGB conversion. Keep extra source detail on tiny tiles.
    scale=2 if w<=160 else 1
    # Pad to the same 16:9 coordinate system used by the camera detector.
    # Only resize the facecam, avoiding full-frame upscaling for tiny faces.
    vf=(fr'fps={FPS},pad=ceil(max(iw\,ih*16/9)/2)*2:ceil(max(ih\,iw*9/16)/2)*2:'
        f'(ow-iw)/2:(oh-ih)/2,crop=iw*{w}/640:ih*{h}/360:iw*{x}/640:ih*{y}/360:exact=1,'
        f'scale={w*scale}:{h*scale},format=rgb24')
    w,h=w*scale,h*scale
    cmd=[ffmpeg,'-v','error','-ss',str(a),'-i',str(path),'-an','-t',str(b-a),
         '-vf',vf,'-pix_fmt','rgb24','-f','rawvideo','-']
    try:
        raw=subprocess.run(cmd,capture_output=True,check=True,timeout=25).stdout
        frames=np.frombuffer(raw,dtype=np.uint8).reshape(-1,h,w,3)
        # Scout at 6 Hz, then fill in adjacent frames around potential speech.
        samples={}
        def observe(i):
            faces=framing.faces(frames[i],lip_detail=True)
            if len(faces)==1 and faces[0][2]*w>=18*scale:
                samples[i]=(a+(i+.5)/FPS,*faces[0])
        for i in range(0,len(frames),2):
            observe(i)
        for i in range(1,len(frames),2):
            adjacent=[samples[k] for k in (i-1,i+1) if k in samples]
            if not adjacent or any(row[4]>=.012 for row in adjacent) or (
                    len(adjacent)==2 and abs(adjacent[0][5]-adjacent[1][5])>=.005):
                observe(i)
        active=motion([samples[i] for i in sorted(samples)])
        return active
    except (OSError,RuntimeError,ValueError,ImportError,subprocess.SubprocessError):
        return []
