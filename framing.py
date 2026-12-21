"""Local vertical framing. Coordinates are fractions of the landscape source."""
import performance
import sys
import threading
import subprocess
from pathlib import Path
from statistics import median

MODES=('auto','speaker','full','tl','tr','bl','br')
ROOT=Path(__file__).resolve().parent
_lock=threading.Lock()
_detector=None
FPS=5

def faces(frame,expression=False,lip_detail=False):
    import numpy as np
    global _detector
    with _lock:
        if _detector is None:
            lib=str(ROOT/'.models/vision-lib')
            if lib not in sys.path: sys.path.append(lib)
            import mediapipe as mp
            vision=mp.tasks.vision
            opts=vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(ROOT/'.models/face_landmarker.task')),
                num_faces=4,min_face_detection_confidence=.43,min_face_presence_confidence=.48)
            _detector=vision.FaceLandmarker.create_from_options(opts)
        import mediapipe as mp
        result=_detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=np.ascontiguousarray(frame)))
    found=[]
    for f in result.face_landmarks:
        x=(f[234].x+f[454].x)/2
        y=(f[10].y+f[152].y)/2
        width=abs(f[454].x-f[234].x)
        height=abs(f[152].y-f[10].y)
        opening=abs(f[13].y-f[14].y)/max(height,.001)
        if .01<x<.99 and .01<y<.99:
            item=(x,y,width,opening)
            if lip_detail:
                # Measure three lip gaps along the face axis to tolerate head roll.
                dx=(f[152].x-f[10].x)*frame.shape[1]
                dy=(f[152].y-f[10].y)*frame.shape[0]
                def gap(i,j):
                    return abs((f[i].x-f[j].x)*frame.shape[1]*dx+
                               (f[i].y-f[j].y)*frame.shape[0]*dy)/max(dx*dx+dy*dy,1)
                inner=median([gap(82,87),gap(13,14),gap(312,317)])
                item=(x,y,width,inner,gap(0,17))
            if expression:
                brow=((f[159].y-f[105].y)+(f[386].y-f[334].y))/(2*max(height,.001))
                stretch=abs(f[291].x-f[61].x)/max(width,.001)
                item+=(brow,stretch)
            found.append(item)
    return found

def locate(frame):
    found=faces(frame)
    if len(found)==1 and abs(found[0][0]-.5)>.17:
        # Look again on the opposite side for a smaller or side-on guest.
        side=0 if found[0][0]>.5 else 1
        mid=frame.shape[1]//2
        for x,y,w,m in faces(frame[:,side*mid:(side+1)*mid]):
            found.append(((side+x)/2,y,w/2,m))
    return found

def focus(samples,speaking,ratio,mode,multi=False):
    # Match by horizontal position within a short shot. Avoid unreliable profile crops.
    tracks=[]
    for n,frame in enumerate(samples):
        for face in frame:
            x,y,w,mouth=face
            if w<.055 or w>.94*ratio: continue
            nearby=[t for t in tracks if t[-1][0]!=n and abs(x-t[-1][1])<.105]
            if nearby:
                min(nearby,key=lambda t:abs(x-t[-1][1])).append((n,x,y,w,mouth))
            else: tracks.append([(n,x,y,w,mouth)])
    stable=[t for t in tracks if len(t)>=max(2,len(samples)*.52)]
    if not stable: return None
    def motion(track):
        import numpy as np
        vals=np.array([v[-1] for v in track])
        return float(np.percentile(vals,90)-np.percentile(vals,10))
    stable.sort(key=motion,reverse=True)
    top=stable[0]
    if multi or len(stable)>1 or sum(len(f)>1 for f in samples)>=len(samples)*.35:
        if not speaking or motion(top)<.033 or (len(stable)>1 and motion(top)<1.35*motion(stable[1])):
            return None
    elif mode=='auto' and median(t[3] for t in top)<.10:
        return None
    x=median(t[1] for t in top)
    if any(abs(t[1]-x)+t[3]/2>ratio*.51 for t in top): return None
    return round(x,4)

def shots(frames,words,duration,aspect,mode):
    ratio=9/16/aspect
    multi=sum(len(f)>1 for f in frames)>=len(frames)*.15
    result=[]
    for k in range(0,len(frames),FPS):
        start=k/FPS
        if start>=duration: break
        end=min(start+1,duration)
        speaking=sum(max(0,min(b,end)-max(a,start)) for a,b,_ in words)>=.45
        center=focus(frames[k:k+FPS],speaking,ratio,mode,multi)
        result.append([start,end,center])
    # Bridge isolated detector dropouts, then suppress single-frame speaker cuts.
    original=[s[2] for s in result]
    for i,c in enumerate(original):
        l=original[i-1] if i else None
        r=original[i+1] if i+1<len(original) else None
        if not multi and l is not None and r is not None and abs(l-r)<.06 and c is None:
            result[i][2]=(l+r)/2
        elif multi and c is not None and all(v is None or abs(c-v)>.13 for v in (l,r)):
            result[i][2]=None
    merged=[]
    for a,b,x in result:
        if x is None: continue
        if merged and merged[-1][1]==a and abs(merged[-1][2]-x)<.04:
            merged[-1][1]=b
        else: merged.append([a,b,x])
    return merged

def camera_corner(frames,*,sampled=False):
    """Require a single persistent face in the same corner across the clip."""
    if len(frames)<(5 if sampled else FPS*2): return None
    h,w=frames.shape[1:3]
    hits=[]
    for key in MODES[3:]:
        ys=slice(0,int(.36*h)) if key[0]=='t' else slice(int(.64*h),h)
        xs=slice(0,int(.36*w)) if key[1]=='l' else slice(int(.64*w),w)
        centers=[]
        for n in range(5):
            group=faces(frames[(2*n+1)*len(frames)//10,ys,xs])
            if len(group)==1 and .11<group[0][2]<.65: centers.append(group[0][:2])
        if len(centers)>=4 and all(max(v)-min(v)<.24 for v in zip(*centers)):
            hits.append(key)
    return hits[0] if len(hits)==1 else None

def inset(frames):
    """Find persistent corner edges, then verify a face at the inset's native scale."""
    import numpy as np
    if len(frames)<6: return None
    h,w=frames.shape[1:3]
    hits=[]
    def edge(data,start):
        # Favor long boundaries over individual high contrast features on a face.
        diff=np.abs(np.diff(data.astype(np.int16),axis=2)).mean(axis=3)
        profile=np.median(np.minimum(diff,65).mean(axis=1),axis=0)
        region=profile[start-1:]
        if not len(region): return None
        idx=int(region.argmax())
        if region[idx]<max(11,2.2*np.median(region)): return None
        return start+idx
    for key in MODES[3:]:
        view=frames[:,::(-1 if key[0]=='b' else 1),::(-1 if key[1]=='r' else 1)]
        patch=view[:,:int(.42*h),:int(.36*w)]
        x=edge(patch[:,:int(.29*h)],int(.09*w))
        if not x: continue
        y=edge(patch[:,:,:x].transpose(0,2,1,3),int(.10*h))
        if not y or not .75<x/y<2.6: continue
        tile=patch[:,:y,:x]
        if key[0]=='b': tile=tile[:,::-1]
        if key[1]=='r': tile=tile[:,:,::-1]
        centers=[]
        for f in tile:
            group=faces(f)
            if len(group)==1 and .08<=group[0][2]<=.7:
                centers.append(group[0][:2])
        if len(centers)<max(3,len(tile)*.4): continue
        if any(np.ptp(v)>.41 for v in zip(*centers)): continue
        if np.mean(np.abs(np.diff(tile.astype(np.int16),axis=0)))<.6: continue
        hits.append((key,x/w,y/h))
    return hits[0] if len(hits)==1 else None

def side_panel(frames):
    """Find rectangular cameras set below the top edge, away from HUD elements."""
    import numpy as np
    if len(frames)<6: return None
    h,w=frames.shape[1:3]
    hits=[]
    for key,view in [('left',frames),('right',frames[:,:,::-1])]:
        strip=view[:,:,:int(.36*w)].astype(np.int16)
        def gradient(data,axis):
            diff=np.minimum(abs(np.diff(data,axis=axis)),80)
            return np.median(diff.mean(axis=(3-axis,3)),axis=0)
        rows=gradient(strip[:,:,:int(.19*w)],1)
        peaks=[]
        for k in rows.argsort()[::-1]:
            if len(peaks)>=12 or rows[k]<max(10,2*np.median(rows)): break
            if all(abs(k+1-p)>.018*h for p in peaks): peaks.append(int(k+1))
        choices=[]
        for top in peaks:
            for bottom in peaks:
                height=bottom-top
                if not .11*h<=height<=.42*h: continue
                cols=gradient(strip[:,top:bottom],2)
                width=int(cols[int(w*.09):].argmax())+int(w*.09)+1
                if not .85<=width/height<=2.35 or cols[width-1]<max(10,2*np.median(cols)): continue
                strength=min(rows[top-1],rows[bottom-1],cols[width-1])
                choices.append((strength,top,bottom,width))
        for _,top,bottom,width in sorted(choices,reverse=True)[:3]:
            tile=view[:,top:bottom,:width]
            if key=='right': tile=tile[:,:,::-1]
            if np.mean(abs(np.diff(tile.astype(np.int16),axis=0)))<.6: continue
            centers=[]
            for frame in tile:
                group=faces(frame)
                if len(group)==1 and .08<=group[0][2]<=.65: centers.append(group[0][:2])
            if len(centers)>=len(tile)*.55 and all(np.ptp(v)<.38 for v in zip(*centers)):
                hits.append((key,width/w,(bottom-top)/h,top/h))
                break
    return hits[0] if len(hits)==1 else None

def corner(mode,width=.36,height=.36,top=None):
    x='iw-ow' if mode.endswith('r') else '0'
    y='ih-oh' if mode.startswith('b') else '0'
    if top is not None:
        x='iw-ow' if mode=='right' else '0'
        y=f'ih*{top:.6f}'
    # Stack each source once. Only the caption strip needs a blurred background.
    return (f'[0:v]split=3[bg][game][cam];[bg]scale=120:60,boxblur=4:2,'
            'eq=brightness=-0.22,scale=720:364,setsar=1[back];'
            f'[cam]crop=iw*{width:.6f}:ih*{height:.6f}:{x}:{y},'
            'scale=720:500:force_original_aspect_ratio=decrease:force_divisible_by=2,'
            'pad=720:508:(ow-iw)/2:(oh-ih)/2:color=0x101614,setsar=1[reaction];'
            '[game]scale=720:408:force_original_aspect_ratio=decrease:force_divisible_by=2,'
            'pad=720:408:(ow-iw)/2:0:color=0x101614,setsar=1[play];'
            '[reaction][play][back]vstack=inputs=3,setsar=1')

def speaker_graph(wide,spans):
    # FFmpeg crop evaluates x per frame. Close cuts jump, small movements glide.
    enabled='+'.join(f'gte(t,{a})*lt(t,{b})' for a,b,_ in spans)
    xexpr='0'
    # Later conditions must wrap earlier ones so the latest cut wins.
    for i in range(len(spans)):
        a,_,x=spans[i]
        pos=str(x)
        if i and spans[i-1][1]==a and abs(spans[i-1][2]-x)<.14:
            last=spans[i-1][2]
            pos=f'{last}+({x-last:.4f})*clip((t-{a})/0.45,0,1)'
        xexpr=f'if(gte(t,{a}),{pos},{xexpr})'
    return ('[0:v]split[base][portrait];'+wide.replace('[0:v]','[base]',1)+
            f"[wide];[portrait]crop=w=trunc(ih*9/32)*2:h=ih:x='clip(iw*({xexpr})-ow/2,0,iw-ow)':y=0,"
            f"scale=720:1280,setsar=1[close];[wide][close]overlay=0:0:enable='{enabled}',setsar=1")

def track_stream(cmd,height,duration,auto):
    """Stream one RGB frame at a time, keeping only landmarks and five corner probes."""
    import numpy as np
    count=round(duration*FPS)
    probes={(2*i+1)*count//10 for i in range(5)} if auto and count>=FPS*2 else set()
    samples,kept=[],[]
    frame_size=height*640*3
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        watchdog=threading.Timer(90,proc.kill)
        watchdog.daemon=True
        watchdog.start()
        try:
            while True:
                raw=proc.stdout.read(frame_size)
                if not raw: break
                frame=np.frombuffer(raw,dtype=np.uint8).reshape(height,640,3)
                if len(samples) in probes: kept.append(frame)
                samples.append(locate(frame))
            if proc.wait(): raise RuntimeError('Camera scan interrupted')
        finally:
            watchdog.cancel()
            if proc.poll() is None: proc.kill()
    key=None
    if len(kept)==5 and not any(samples[::FPS*3]):
        key=camera_corner(np.stack(kept),sampled=True)
    return samples,key

def small_camera(frames, previous=None):
    """Confirm an isolated corner face even without a rectangular inset border."""
    import numpy as np
    if len(frames)<5:return None
    h,w=frames.shape[1:3]
    matches=[]
    for key in sorted(MODES[3:],key=lambda k:k!=previous):
        # Limit the search to the edge so nearby players in the main feed
        # do not overwhelm the smaller streamer in a transparent overlay.
        width,height=int(w*.215),int(h*.33)
        x=w-width if key[1]=='r' else 0
        y=h-height if key[0]=='b' else 0
        tiles=frames[:,y:y+height,x:x+width]
        centers=[]
        for tile in tiles[::2]:
            group=faces(tile)
            if len(group)==1 and .16<group[0][2]<.75:
                centers.append(group[0][:2])
        if len(centers)<(3 if key==previous else 4):continue
        if any(np.ptp(v)>.29 for v in zip(*centers)):continue
        if np.mean(np.abs(np.diff(tiles.astype(np.int16),axis=0)))<.5:continue
        cx,cy=map(median,zip(*centers))
        if (cx if key[1]=='l' else 1-cx)>.78:continue
        if (cy if key[0]=='t' else 1-cy)>.81:continue
        matches.append((key,.215,.33))
    return matches[0] if len(matches)==1 else None

def plan(ffmpeg,path,a,b,lines,mode,wide,previous=None):
    if mode=='full': return wide,'Full frame',[]
    if mode in MODES[3:]: return corner(mode),'Facecam '+mode.upper(),[]
    import av,numpy as np
    with av.open(str(path)) as video:
        stream=video.streams.video[0].codec_context
        aspect=stream.width/stream.height
        width=min(performance.preview(),stream.width)
    if aspect<1.15: return wide,'Full frame',[]
    if mode=='auto' and b-a>=3:
        # Stop early for fixed insets instead of tracking the show at five fps.
        height=round(width/aspect/2)*2
        cmd=[ffmpeg,'-v','error','-ss',str(a),'-t',str(b-a),'-i',str(path),'-an',
             '-vf',f'fps={9/(b-a):.8f},scale={width}:{height}:flags=fast_bilinear',
             '-frames:v','9','-pix_fmt','rgb24','-f','rawvideo','-']
        raw=subprocess.run(cmd,capture_output=True,timeout=45,check=True).stdout
        preview=np.frombuffer(raw,dtype=np.uint8).reshape(-1,height,width,3)
        match=small_camera(preview,previous) or inset(preview)
        if match: return corner(*match),'Facecam '+match[0].upper(),[]
        match=side_panel(preview)
        if match: return corner(*match),'Facecam '+match[0],[]
        del raw,preview
    h=round(640/aspect/2)*2
    cmd=[ffmpeg,'-v','error','-ss',str(a),'-i',str(path),'-t',str(b-a),'-an',
         '-vf',f'fps={FPS},scale=640:{h}:flags=fast_bilinear','-pix_fmt','rgb24','-f','rawvideo','-']
    samples,key=track_stream(cmd,h,b-a,mode=='auto')
    if key: return corner(key),'Facecam '+key.upper(),[]
    relative=[(s-a,e-a,t) for s,e,t in lines]
    spans=shots(samples,relative,b-a,aspect,mode)
    if not spans: return wide,'Full frame',[]
    return speaker_graph(wide,spans),'Speaker tracking',spans

def shutdown():
    global _detector
    with _lock:
        detector,_detector=_detector,None
        if detector is not None:detector.close()
