import os, sys, json, time, re, subprocess, threading, queue, uuid, webbrowser
from pathlib import Path
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone
from collections import Counter
from bisect import bisect_left

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT/'.runtime'))
os.environ.update(HF_HOME=str(ROOT/'.models'), HF_HUB_DISABLE_XET='1')
import numpy as np
import imageio_ffmpeg, requests
from topics import boundaries
import postiz_link, studio, signals, library, recording, captions, speech_engine, framing, base64
import kick_replay, workflow, highlights, monitor
from functools import wraps
from concurrent.futures import ThreadPoolExecutor
from hinglish import romanize

FF = imageio_ffmpeg.get_ffmpeg_exe()
OUT = ROOT/'Clips'
OUT.mkdir(exist_ok=True)
model = None
LIVE_SECONDS = 42
jobs = {}
pending = queue.Queue()
config = Path('postiz.json')

def ff(*args):
    p = subprocess.run([FF,'-loglevel','error','-y',*args],capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors='replace')[-350:])
    return p.stdout

translator=None
model_lock=threading.RLock()

def serialized(fn):
    @wraps(fn)
    def locked(*args,**kwargs):
        with model_lock:
            return fn(*args,**kwargs)
    return locked

@serialized
def prepare_models():
    global model,translator
    if model is None:
        model=speech_engine.load_model()
    if translator is None and (getattr(model,'cutline_turbo',False) is True or
                               getattr(model,'cutline_full',False) is True):
        translator=speech_engine.load_model(cpu=True)

def warm_live(job):
    try:
        start=time.monotonic()
        prepare_models()
        workflow.event('models_ready','model',job=job,seconds=round(time.monotonic()-start,3))
    except Exception:
        workflow.event('warmup_deferred','model',job=job)
    if job.get('layout','auto') in ('auto','speaker') and not job.get('stop'):
        try:
            start=time.monotonic()
            framing.faces(np.zeros((180,320,3),dtype='uint8'))
            workflow.event('vision_ready','model',job=job,seconds=round(time.monotonic()-start,3))
        except Exception:
            workflow.event('vision_warmup_deferred','model',job=job)

@workflow.trace('transcribe','model')
@serialized
def speech(audio,job):
    global model
    if model is None: job['stage']='Preparing multilingual captions'
    prepare_models()
    job['stage']='Listening for Hindi, Hinglish and English'
    try:
        return captions.channel_spelling(speech_engine.decode(model,audio,translator,title=job.get('title','')),job.get('title',''))
    except RuntimeError:
        if model.model.device!='cuda': raise
        model=None
        model=speech_engine.load_model(cpu=True)
        job['stage']='Transcribing on CPU'
        return captions.channel_spelling(speech_engine.decode(model,audio,translator,title=job.get('title','')),job.get('title',''))

@workflow.trace('translate','model')
@serialized
def english_track(dest):
    import html
    audio=np.frombuffer(ff('-i',dest,'-vn','-ac','1','-ar','16000','-f','f32le','-'),dtype='<f4')
    global translator
    engine=model
    if engine is None or getattr(engine,'cutline_turbo',False) is True:
        if translator is None: translator=speech_engine.load_model(cpu=True)
        engine=translator
    full=getattr(engine,'cutline_full',False) is True
    def translate(retry=False):
        params=dict(beam_size=3,no_repeat_ngram_size=5,repetition_penalty=1.05)
        if retry or not full: params.update(chunk_length=15)
        segments,_=engine.transcribe(audio,language='hi',task='translate',**params,
                                    temperature=0,vad_filter=retry or not full,condition_on_previous_text=False)
        return captions.spread(segments)
    words=translate()
    duration=len(audio)/16000
    if full:
        regions=highlights.regions(audio)
        score,needs_retry=captions.quality(words,regions,duration)
        if needs_retry:
            with workflow.step('retry_translation','model'):
                alt=translate(True)
                if captions.quality(alt,regions,duration)[0]>score:
                    words=alt
                    workflow.event('replaced_translation')
    cues=['WEBVTT','']
    for group in captions.groups(words,0,duration):
        times=[stamp(t).replace(',','.') for t in (group[0][0],group[-1][1])]
        text=' '.join(t for _,_,t in group)
        if text: cues.extend([' --> '.join(times),html.escape(text),''])
    if len(cues)>2:
        dest.with_suffix('.en.vtt').write_text('\n'.join(cues),encoding='utf8')
        return True
    return False

@workflow.trace('rank','fixed')
def moments(audio, words, require_speech=False,weights=None):
    # Compare adjacent 15-second blocks with cosine similarity.
    duration=len(audio)/16000
    n = len(audio)//16000
    bags = [Counter() for _ in range(n//5+2)]
    for a,b,t in words:
        bags[min(int(a/5),len(bags)-1)].update(re.findall(r'\w{3,}',romanize(t).lower()))
    gaps=[]
    for i in range(1,len(bags)):
        x,y = sum(bags[max(i-3,0):i],Counter()),sum(bags[i:i+3],Counter())
        norm=lambda c: sum(v*v for v in c.values())**.5
        gaps.append(sum(v*y[k] for k,v in x.items())/(norm(x)*norm(y)+1e-6))
    cuts = 5*(np.flatnonzero(boundaries(gaps))+1)
    energy=np.sqrt((audio[:n*16000].reshape(n,-1)**2).mean(1))
    if energy.max()<.0001:
        return []
    intensity=np.log1p(energy/(np.median(energy)+.001))
    starts=[a for i,(a,b,t) in enumerate(words) if not i or a-words[i-1][1]>.45 or words[i-1][2].endswith(('.','!','?','।'))]
    ends=[b for i,(a,b,t) in enumerate(words) if i==len(words)-1 or words[i+1][0]-b>.45 or t.endswith(('.','!','?','।'))]
    # End the cut before the next utterance. A fixed pad can flash a single
    # word from the next sentence for only a few frames.
    breaks={}
    end_set=set(ends)
    for i,(start,end,text) in enumerate(words):
        if end not in end_set: continue
        following=words[i+1][0] if i+1<len(words) else duration
        complete=text.endswith(('.', '!', '?',chr(2404))) and not text.endswith('...')
        breaks[end]=(min(duration,end+.25,max(end,following)),complete)
    choices=[]
    times=[w[0] for w in words]
    ordered=all(a<=b for a,b in zip(times,times[1:]))
    seen=set()
    for peak in range(0,n,2):
        a=max(0,min(peak-13,n-34))
        a=min([s for s in starts if abs(s-a)<7] or [a],key=lambda s:abs(s-a)+min(abs(cuts-s))*.25)
        b=min(n,a+36)
        nearest=min((s for s in ends if abs(s-b)<7 and s>a+18),
                    key=lambda s:abs(s-b)-(2 if breaks[s][1] else 0),default=None)
        if require_speech and (nearest is None or not breaks[nearest][1]):
            # A finished thought is preferable to a longer cut ending mid-sentence.
            finished=[s for s in ends if a+22<=s<=b+6 and breaks[s][1]]
            if finished: nearest=min(finished,key=lambda s:abs(s-b))
        if nearest is not None:
            b=breaks[nearest][0]
        else:
            # Continuous speech without punctuation. Avoid cutting a word in half.
            b=min((end for _,end,_ in words if abs(end-b)<1 and end<=n),key=lambda end:abs(end-b),default=b)
        a=max(0,a-.18)
        if b-a<min(15,n): continue
        if (a,b) in seen: continue
        seen.add((a,b))
        lines=words[bisect_left(times,a):bisect_left(times,b)] if ordered else [w for w in words if a<=w[0]<b]
        if require_speech:
            spoken={int(t) for t,_,word in lines if any(c.isalpha() for c in word)}
            if len(spoken)<min(6,max(2,int((b-a)/4))): continue
        e=intensity[int(a):int(b)]
        score=e.mean()+e.std()+e.max()*.5+min(len(lines),60)/100
        score+=min(3,sum(t.endswith(('!','?')) for _,_,t in lines))*.12
        score+=.22*(min(abs(cuts-a))<3)
        if require_speech:
            score+=len(spoken)/(b-a)
            if nearest is not None and breaks[nearest][1]: score+=.38
            gap=max((right[0]-left[1] for left,right in zip(lines,lines[1:])),default=0)
            score-=min(.55,max(0,gap-4)*.12)
        choices.append((score+signals.bonus(weights,a,b),a,b,lines))
    chosen=[]
    for score,a,b,lines in sorted(choices,reverse=True):
        if all(b<=x or a>=y for _,x,y,_ in chosen):
            if intensity[int(a):int(b)].max()>.05:
                chosen.append((float(score),a,b,lines))
    return chosen

def stamp(s):
    m,ms=divmod(round(max(0,s)*1000),60000)
    return f'00:{m:02}:{ms//1000:02},{ms%1000:03}'

@workflow.trace('render','fixed')
def render(path,a,b,lines,dest,live=False,job=None):
    groups=list(captions.groups(lines,a,b))
    sub=Path(dest.stem+'.srt')
    graph='[0:v]split[fg][bg];[bg]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=24:2,eq=brightness=-0.17[back];[fg]scale=720:1280:force_original_aspect_ratio=decrease[front];[back][front]overlay=(W-w)/2:(H-h)/2,setsar=1'
    if live:
        graph=graph.replace('scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=24:2',
                            'scale=180:320:force_original_aspect_ratio=increase,crop=180:320,boxblur=6:2,scale=720:1280')
    inputs=path if isinstance(path,tuple) else (path,)
    wide=graph
    if job is not None:
        job.pop('layoutPreview',None)
        job['stage']='Choosing camera framing'
        try:
            with workflow.step('camera_framing','model'):
                graph,label,spans=framing.plan(FF,inputs[0],a,b,lines,job.get('layout','auto'),wide)
            workflow.event('layout_selected',layout=label,shots=len(spans))
            if graph!=wide:
                # Render the first planned close-up as a small dashboard preview.
                sample=spans[0][0] if spans else 0
                preview=ff('-ss',str(a+sample),'-i',inputs[0],'-filter_complex',
                           f'[0:v]setpts=PTS-STARTPTS+{sample}/TB[src];'+graph.replace('[0:v]','[src]',1)+
                           ',scale=144:256','-frames:v','1','-c:v','mjpeg','-f','image2pipe','-')
                if preview: job['layoutPreview']=base64.b64encode(preview).decode()
        except Exception as exc:
            workflow.event('layout_fallback',reason=type(exc).__name__)
            graph,label=wide,'Full frame'
        job.update(framing=label,stage='Rendering vertical video')
    subtitle=''
    if groups:
        with sub.open('w',encoding='utf8') as f:
            for i,group in enumerate(groups,1):
                stop=groups[i][0][0] if i<len(groups) else b
                end=min(stop,max(group[-1][1],group[0][0]+.65))
                if end<=group[0][0]: continue
                f.write(f"{i}\n{stamp(group[0][0]-a)} --> {stamp(end-a)}\n")
                f.write(' '.join(t for _,_,t in group)+'\n\n')
        margin=32 if graph!=wide else 57
        subtitle=f",subtitles={sub}:force_style='FontName=Arial,FontSize=13,Bold=1,Outline=1,MarginV={margin}'"
    tmp=dest.with_suffix('.part.mp4')
    try:
        args=[arg for track in inputs for arg in ('-ss',str(a),'-i',track)]
        def encode(*codec):
            ff(*args,'-t',str(b-a),'-filter_complex',graph+subtitle,'-map',f'{len(inputs)-1}:a:0',
               '-af','loudnorm=I=-16:TP=-1.5:LRA=11','-ar','48000','-c:a','aac',
               *codec,'-pix_fmt','yuv420p','-movflags','+faststart',tmp)
        hardware=False
        if live:
            try:
                encode('-c:v','h264_nvenc','-preset','p4','-rc','vbr','-cq','21','-b:v','0')
                hardware=True
                workflow.event('nvenc')
            except RuntimeError:
                workflow.event('cpu_fallback')
        if not hardware:
            try:
                encode('-c:v','libx264','-preset','veryfast','-crf','21')
            except RuntimeError:
                if graph==wide: raise
                graph=wide
                job['framing']='Full frame'
                job.pop('layoutPreview',None)
                workflow.event('layout_fallback',reason='encode')
                encode('-c:v','libx264','-preset','veryfast','-crf','21')
        tmp.replace(dest)
        if groups: dest.with_suffix('.srt').write_bytes(sub.read_bytes())
    finally:
        if sub.resolve()!=dest.with_suffix('.srt').resolve(): sub.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)

@workflow.trace('postiz_draft','external')
def draft(dest,title,expected=None):
    c=json.loads(config.read_text(encoding='utf-8-sig'))
    if expected is not None and expected!=c['channel']: raise ValueError
    if c['settings'].get('__type')=='youtube': c['settings']['title']=title.splitlines()[0][:100]
    base=c.get('url','https://api.postiz.com/public/v1').rstrip('/')
    def send(route,**kw):
        r=requests.post(base+route,headers={'Authorization':c['key']},timeout=120,allow_redirects=False,**kw)
        if r.is_redirect is True: raise ConnectionError
        r.raise_for_status()
        return r.json()
    with dest.open('rb') as f:
        media=send('/upload',files={'file':(dest.name,f,'video/mp4')})
    send('/posts',json=dict(type='draft',shortLink=False,date=datetime.now(timezone.utc).isoformat(),tags=[],
        posts=[dict(integration=dict(id=c['channel']),settings=c['settings'],
                    value=[dict(content=title,image=[dict(id=media['id'],path=media['path'])])])]))

@workflow.trace('analyze_section','mixed')
def analyze(path,job):
    job['stage']='Listening for peaks'
    audio=np.frombuffer(ff('-i',path,'-vn','-ac','1','-ar','16000','-f','f32le','-'),dtype='<f4')
    if len(audio)<5*16000: return 0,[]
    with ThreadPoolExecutor(max_workers=1) as executor:
        scene=executor.submit(signals.scan,FF,path,0,len(audio)/16000)
        try:
            words=speech(audio,job)
        except Exception as exc:
            job['note']='Captions unavailable · using sound peaks ('+type(exc).__name__+')'
            words=[]
        weights=signals.engagement(scene.result(),job.get('scanned',0))
        workflow.event('scene_scan',active_seconds=int(np.count_nonzero(weights)))
    if job.get('live'):
        if not words and job.get('note','').startswith('Captions unavailable'):
            raise RuntimeError('Live transcription failed')
        return len(audio)/16000,moments(audio,captions.clean(words),True,weights)
    return len(audio)/16000,moments(audio,words,weights=weights)

def publish(items,job):
    for _,offset,path,a,b,lines in items:
        if job.get('stop') and (not job['live'] or job.get('watch')): break
        started=time.time()
        job['stage']='Rendering vertical video'
        folder=library.folder_for(OUT,job['source'],job['title'],datetime.fromtimestamp(job.get('started',started)))
        dest=folder/(time.strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:6]+'.mp4')
        hindi=captions.contains_hindi(lines)
        with workflow.step('romanize_and_clean'):
            lines=captions.clean(lines)
        with library.lock: library.pending_exports.add(dest.name)
        try:
            render(path,a,b,lines,dest,live=job.get('live',False),job=job)
            meta=dict(source=job['source'],title=job['title'],start=round(offset+a),
                      kind=job.get('kind','Recording'),capture=job.get('started'),layout=job.get('framing'),
                      duration=round(b-a),excerpt=' '.join(t for _,_,t in lines[:12]))
            meta['captionGap']=captions.longest_gap(dest.with_suffix('.srt'),b-a)
            workflow.event('caption_coverage',longest_gap=meta['captionGap'])
            if hindi:
                job['stage']='Preparing English subtitles'
                try: meta['english']=english_track(dest)
                except Exception:
                    job['note']='English translation unavailable. Hinglish captions saved.'
            meta['social']=studio.suggest(meta)
            dest.with_suffix('.json').write_text(json.dumps(meta),encoding='utf8')
            library.summary(folder)
            job['count']+=1
            if job.get('watch'): watches.progress(job)
            workflow.event('indexed',file=dest.name,start=meta['start'],duration=meta['duration'],
                           subtitles=dest.with_suffix('.srt').exists(),english=bool(meta.get('english')))
            if config.exists():
                try:
                    if json.loads(config.read_text('utf-8-sig')).get('automatic',True):
                        job['stage']='Saving draft to Postiz'
                        social=meta['social']
                        draft(dest,'\n\n'.join(social[k] for k in ('title','caption','tags') if social[k]))
                        social.update(status='Sent to Postiz',target='postiz')
                        studio.write(dest,meta)
                except Exception as e: job['note']='Postiz draft failed · saved locally ('+type(e).__name__+')'

        finally:
            with library.lock:
                library.pending_exports.discard(dest.name)
                library.invalidate()
        job['renderSeconds']=.65*job['renderSeconds']+.35*(time.time()-started)
        update_eta(job)

def update_eta(job):
    if job['live']: return
    if job.get('fastReplay'): return
    scanned=job['scanned']
    length=job['duration']
    if job.get('finalizing'):
        left=(job['target']-job['count'])*job['renderSeconds']
        job['progress']=80+19*job['count']/max(1,job['target'])
    elif length:
        rate=(time.time()-job['started'])/scanned if scanned else 0.55
        left=max(0,length-scanned)*rate
        if job.get('limit'):
            left+=min(job['limit'],length/36)*job['renderSeconds']
        else:
            left+=max(0,job.get('batchEnd',0)-job['count'])*job['renderSeconds']
            if not job['count']: left+=max(0,length-scanned)/45*job['renderSeconds']
        job['progress']=min(99,scanned/length*(80 if job.get('limit') else 99))
    else: return
    job['eta']=time.time()+left

@workflow.trace('select','fixed')
def shortlist(pool,candidates,limit):
    items=sorted(pool+candidates,key=lambda item:item[0],reverse=True)
    if not items or len(items[0])!=6 or limit==1: return items[:limit]
    chosen=[]
    scores=[]
    for score,offset,_,a,b,words in items:
        if words:
            relative=[(t-a,end-a,text) for t,end,text in words]
            score+=.4*highlights.content_score(relative,b-a)
        scores.append(score)
    times=[x[1]+x[3] for x in items]
    topics=[set(re.findall(r'\w{4,}',' '.join(w[2] for w in item[-1]).lower())) for item in items]
    repeated=[0.]*len(items)
    nearest=[300]*len(items)
    remaining=list(range(len(items)))
    while remaining and len(chosen)<limit:
        winner=max(remaining,key=lambda i:scores[i]-repeated[i]-1.4*(1-nearest[i]/300))
        remaining.remove(winner)
        chosen.append(items[winner])
        for i in remaining:
            shared=topics[i]&topics[winner]
            if len(shared)>=3:
                repeated[i]=max(repeated[i],1.2*len(shared)/len(topics[i]|topics[winner]))
            nearest[i]=min(nearest[i],abs(times[i]-times[winner]))
    return chosen

def download_recording(url,job):
    import tempfile
    job.update(eta=None,progress=0)
    with tempfile.TemporaryDirectory(dir=ROOT/'work') as folder:
        info=recording.download(url,job,Path(folder))
        process_recording(info,job,Path(folder))

def capture(url,job):
    import yt_dlp
    try:
        return segment_source(url,job)
    except (ValueError,RuntimeError,KeyError,yt_dlp.utils.DownloadError):
        if job.get('live') or job.get('stop') or job.get('scanned') or job['count'] or job.get('downloading'):
            raise
    download_recording(url,job)

def process_recording(info,job,folder):
    tracks=tuple(info['paths'])
    limit=job.get('limit')
    job.update(source=job.get("source") or library.source_id(info,uuid.uuid4().hex),title=info.get('title') or job['title'],
               duration=info.get('duration') or 0,live=False,started=time.time(),scanned=0,
               renderSeconds=15,progress=0,kind='Replay' if info.get('was_live') else 'Recording')
    words=recording.words_from(folder/'transcript.json')
    times=[w[0] for w in words]
    intro=' '.join(t.lower() for a,_,t in words if a<300)
    has_intro='before we start' in intro or 'before we begin' in intro
    pool=[]
    offset=0
    update_eta(job)
    while not job.get('stop'):
        job['stage']=f"Ranking highlights · {library.clock(offset)} scanned"
        raw=ff('-ss',str(offset),'-i',tracks[-1],'-t','360','-vn','-ac','1','-ar','16000','-f','f32le','-')
        audio=np.frombuffer(raw,dtype='<f4')
        if len(audio)<80000: break
        section=words[bisect_left(times,offset):bisect_left(times,offset+360)]
        lines=[(t-offset,end-offset,text) for t,end,text in section]
        workflow.event('caption_source',timed_words=len(lines))
        if not lines:
            try: lines=speech(audio,job)
            except Exception as exc: job['note']='Speech recognition unavailable: '+type(exc).__name__
        batch=[]
        for score,a,b,group in moments(audio,lines,weights=signals.engagement(signals.scan(FF,tracks[0],offset,360,info.get('heatmap')),offset)):
            if limit and group:
                if has_intro and offset+a<240: score*=.45
                if group[0][2][:1].isupper(): score+=.35
                if group[-1][2].endswith(('.','?','!')): score+=.35
            absolute=[(t+offset,end+offset,text) for t,end,text in group]
            batch.append((score,0,tracks,offset+a,offset+b,absolute))
        job['scanned']=offset+len(audio)/16000
        if limit: pool=shortlist(pool,batch,limit)
        else:
            job['batchEnd']=job['count']+len(batch)
            publish(batch,job)
        update_eta(job)
        if len(audio)<359*16000: break
        offset+=360
    if job.get('stop'): return
    if not job['scanned'] or job['scanned']+10<job['duration']:
        raise RuntimeError('Incomplete recording audio')
    if pool:
        job.update(finalizing=True,target=len(pool))
        update_eta(job)
        publish(pool,job)

def fast_replay(info,job):
    import tempfile
    limit=job.get('limit')
    job.update(fastReplay=True,remainingEstimate=(limit or 0)*50)
    pool=[]
    reviewed={}
    def export(full,items,folder):
        for score,a,b in items:
            if job.get('stop'): return
            started=time.monotonic()
            job['stage']=f"Fetching full-quality clip {job['count']+1}"
            result=kick_replay.selected_window(info,full,a,b,folder/'highlight.ts',job,FF)
            if job.get('stop'): return
            path,origin=result
            try:
                audio=np.frombuffer(ff('-ss',str(a-origin),'-i',path,'-t',str(b-a),
                                       '-vn','-ac','1','-ar','16000','-f','f32le','-'),dtype='<f4')
                if len(audio)<(b-a-2)*16000:
                    raise kick_replay.Unavailable('Partial clip')
                try:
                    words=reviewed.get(a) or speech(audio,job)
                except Exception as exc:
                    job['note']='Captions unavailable: '+type(exc).__name__
                    words=[]
                if job.get('stop'): return
                lines=[(x+a-origin,y+a-origin,text) for x,y,text in words]
                publish([(score,origin,path,a-origin,b-origin,lines)],job)
            finally:
                path.unlink(missing_ok=True)
            if limit:
                job['progress']=77+22*job['count']/max(1,job['target'])
                job['eta']=time.time()+(job['target']-job['count'])*(time.monotonic()-started)
            elif job.get('scanned'):
                elapsed=time.time()-job['started']
                job['eta']=time.time()+elapsed*max(0,job['duration']/job['scanned']-1)
    with tempfile.TemporaryDirectory(dir=ROOT/'work') as folder:
        job['reviewDir']=folder
        workflow.event('kick_scan_started','external')
        for full,batch in kick_replay.scan(info,job,FF,moments,library.clock):
            workflow.event('kick_batch','external',scanned=round(job.get('scanned',0)),candidates=len(batch))
            if limit:
                pool.extend(batch)
            else:
                export(full,batch,Path(folder))
            if job.get('stop'): return
        job.pop('reviewDir',None)
        if pool and not job.get('stop'):
            duration=job.get('duration') or max(b for _,_,b in pool)
            prior=[]
            for file in library.files(OUT):
                meta=library.read_meta(file)
                if (meta.get('source')==job.get('source') and meta.get('kind')!='Live'
                        and isinstance(meta.get('start'),(int,float)) and meta.get('duration')):
                    prior.append((meta['start'],meta['start']+meta['duration']))
            before=len(pool)
            pool=highlights.fresh(pool,prior,limit)
            workflow.event('exclude_previous',removed=before-len(pool))
            # Compare the strongest candidate in each time band, including quieter sections.
            count=min(8,limit*2)
            bands={}
            for item in sorted(pool,reverse=True):
                if (Path(folder)/f'{item[1]:.4f}.npy').exists():
                    bands.setdefault(min(count-1,int(item[1]*count/duration)),item)
            for i,(_,a,b) in enumerate(bands.values()):
                if job.get('stop'): return
                job['stage']=f'Reviewing moment {i+1} of {len(bands)}'
                job['progress']=65+12*i/len(bands)
                try:
                    reviewed[a]=speech(np.load(Path(folder)/f'{a:.4f}.npy',allow_pickle=False),job)
                except (ValueError,RuntimeError,OSError):
                    job['note']='Some highlights were ranked from audio alone.'
            with workflow.step('compare_highlights'):
                ranked=[(score+highlights.content_score(reviewed[a],b-a) if a in reviewed else score,a,b)
                        for score,a,b in pool]
                pool=highlights.diverse(ranked,limit,duration,reviewed)
                workflow.event('finalists',reviewed=len(reviewed),starts=[round(x[1]) for x in pool])
            job['target']=len(pool)
            export(full,pool,Path(folder))

def segment_source(url,job,local=None,live_info=None):
    import yt_dlp
    folder=Path('work')/uuid.uuid4().hex
    job['stage']='Connecting to stream'
    options=dict(quiet=True,noplaylist=True,socket_timeout=20,retries=2,
                 js_runtimes={'node':{}},format='b[height<=1080]/bv[height<=1080]+ba/b')
    folder.parent.mkdir(exist_ok=True)
    if live_info is not None:
        info=live_info
    elif local:
        info=local
    else:
        with yt_dlp.YoutubeDL(options) as dl:
            with workflow.step('resolve_source','external'):
                info=dl.extract_info(url,download=False)
    job['title']=info.get('title') or job['title']
    live=info.get('live_status')=='is_live' or (info.get('is_live') and info.get('live_status') not in ('was_live','post_live'))
    limit=job.get('limit')
    job.update(source=job.get("source") or library.source_id(info,uuid.uuid4().hex),live=bool(live),duration=info.get('duration') or 0,
               started=time.time(),scanned=0,renderSeconds=15,progress=0,
               kind='Live' if live else ('Replay' if info.get('was_live') or info.get('live_status') in ('was_live','post_live') else 'Recording'))
    signals.start_chat(info,job)
    workflow.event('route',live=bool(live),platform=info.get('extractor_key'),duration=job['duration'])
    if not live and not local and info.get('extractor_key')=='KickVOD':
        try:
            return fast_replay(info,job)
        except (kick_replay.Unavailable,requests.RequestException,subprocess.TimeoutExpired) as exc:
            if job['count'] or job.get('stop'): raise
            workflow.event('standard_fallback','external',error=type(exc).__name__)
            job.update(scanned=0,progress=0,started=time.time(),fastReplay=False,
                       note='Fast scan unavailable. Using standard replay processing.')
    if not live and not local and info.get('extractor')=='youtube' and job['duration']>=600:
        job['downloading']=True
        return download_recording(url,job)
    if live: job.update(nextPass=time.time()+LIVE_SECONDS,scanInterval=LIVE_SECONDS)
    update_eta(job)
    pool=[]
    args=[FF,'-hide_banner','-loglevel','error','-y']
    for fmt in info.get('requested_formats') or [info]:
        headers=''.join(f'{k}: {v}\r\n' for k,v in fmt.get('http_headers',info.get('http_headers',{})).items()
                        if k.lower() in ('user-agent','referer','origin','accept','accept-language'))
        if headers: args+=['-headers',headers]
        if not local:
            if not live and info.get('extractor_key')!='KickVOD': args+=['-readrate','3']
            args+=['-rw_timeout','30000000']
        args+=['-i',fmt['url']]
    args+=['-map','0:v:0','-map','1:a:0' if len(info.get('requested_formats') or [])>1 else '0:a:0',
           '-c','copy','-f','segment','-segment_time',str(LIVE_SECONDS) if live else '360',
           '-reset_timestamps','1',str(folder/'%06d.mkv')]
    job['live']=bool(live)
    job['stage']=f'Recording live · first pass after {LIVE_SECONDS} seconds' if live else 'Reading video'
    folder.mkdir()
    workflow.event('capture_started','external')
    proc=subprocess.Popen(args,stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
    if live and model is None:
        threading.Thread(target=warm_live,args=(job,),daemon=True).start()
    i=0
    try:
        while True:
            if job.get('stop') and proc.poll() is None:
                try: proc.communicate(b'q',timeout=8)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            if job.get('stop') and (not live or job.get('watch')):
                for part in folder.glob('*.mkv'): part.unlink()
                break
            done=proc.poll() is not None
            piece=folder/f'{i:06}.mkv'
            if piece.exists() and (done or (folder/f'{i+1:06}.mkv').exists()):
                workflow.event('section_received','external',section=i)
                duration,highlights=analyze(piece,job)
                offset=job['scanned']
                job['scanned']+=duration
                batch=[(score,offset,piece,a,b,lines) for score,a,b,lines in highlights]
                if limit and not live:
                    previous={x[2] for x in pool}|{piece}
                    pool=shortlist(pool,batch,limit)
                    for obsolete in previous-{x[2] for x in pool}: obsolete.unlink()
                else:
                    if limit: batch=batch[:limit-job['count']]
                    job['batchEnd']=job['count']+len(batch)
                    update_eta(job)
                    publish(batch,job)
                    piece.unlink()
                    if limit and job['count']>=limit: return
                update_eta(job)
                if live: job['nextPass']=job['started']+job['scanned']+LIVE_SECONDS
                i+=1
                job['stage']='Recording live' if live else 'Reading video'
                if live and not batch:
                    job['stage']='Waiting for clear speech'
            elif done: break
            else: time.sleep(.8)
        if pool and not job.get('stop'):
            job.update(finalizing=True,target=len(pool))
            update_eta(job)
            publish(pool,job)
        if not job.get('stop') and (proc.returncode or not i):
            raise ValueError('Stream interrupted or unavailable. Try a public video link again.')
    finally:
        if proc.poll() is None: proc.kill(); proc.wait()
        for part in folder.glob('*.mkv'): part.unlink()
        if not any(folder.iterdir()): folder.rmdir()

def run_job(url,j,info=None):
    try:
        with workflow.run(j):
            try:
                if not j.get('stop'):
                    if info is None: capture(url,j)
                    else: segment_source(url,j,live_info=info)
                j['stage']='Stopped' if j.get('stop') else ('Finished' if j['count'] else 'No usable audio found')
            except Exception as e:
                print(type(e).__name__,flush=True)
                j['stage']='Stopped' if j.get('stop') else 'Failed during '+j['stage'].lower()
                if not j.get('stop'):
                    j['note']=('No accessible audio and video tracks. Check availability or sign-in requirements.'
                               if 'track' in j['stage'] else 'Processing failed ('+type(e).__name__+').')
    finally:
        signals.end_chat()
        j.pop('layoutPreview',None)
        j['done']=True
        if j.get('watch'): watches.finish(j)

def worker():
    while True:
        run_job(*pending.get())

def launch_live(j,info):
    workflow.event('live_detected','external',job=j,limit=j['limit'])
    threading.Thread(target=run_job,args=(j['url'],j,info),daemon=True).start()

watches=monitor.Watchlist(ROOT/'watchlist.json',jobs,launch_live)

HOST='127.0.0.1:8741'
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,data,mime='application/json'):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host')!=HOST: return self.send_error(403)
        if self.path=='/': return self.reply(Path('index.html').read_bytes(),'text/html; charset=utf-8')
        if self.path=='/state' or self.path.startswith('/state?revision='):
            catalog=library.snapshot(OUT,self.path.partition('?revision=')[2])
            return self.reply(json.dumps(dict(channels=watches.snapshot(),jobs=jobs.copy(),postiz=config.exists(),now=time.time(),**catalog)).encode())
        if re.fullmatch(r'/[\d-]+[a-f0-9]{6}\.en\.vtt',self.path):
            p=library.lookup(OUT,self.path[1:])
            if p.exists(): return self.reply(p.read_bytes(),'text/vtt; charset=utf-8')
        if re.fullmatch(r'/[\d-]+[a-f0-9]{6}\.mp4',self.path):
            p=library.lookup(OUT,self.path[1:])
            if p.exists(): return self.video(p)
        self.send_error(404)
    def video(self,p):
        size=p.stat().st_size
        start,end=0,size-1
        partial=self.headers.get('Range')
        if partial:
            m=re.fullmatch(r'bytes=(\d*)-(\d*)',partial)
            if not m or not any(m.groups()): return self.send_error(416)
            a,b=m.groups()
            start=int(a) if a else max(0,size-int(b))
            if a and b: end=min(end,int(b))
            if start>end: return self.send_error(416)
        self.send_response(206 if partial else 200)
        self.send_header('Content-Type','video/mp4')
        self.send_header('Accept-Ranges','bytes')
        if partial: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        left=end-start+1
        self.send_header('Content-Length',str(left))
        self.end_headers()
        try:
            with p.open('rb') as stream:
                stream.seek(start)
                while left:
                    data=stream.read(min(left,262144))
                    if not data: break
                    self.wfile.write(data)
                    left-=len(data)
        except ConnectionError: pass

    def do_POST(self):
        if self.headers.get('Host')!=HOST or self.headers.get('Origin')!='http://'+HOST:
            return self.send_error(403)
        size=int(self.headers.get('Content-Length',0))
        if not 0<=size<=16384: return self.send_error(413)
        data=self.rfile.read(size).decode(errors='replace').strip()
        if self.path=='/postiz':
            try: return self.reply(json.dumps(postiz_link.setup(config,json.loads(data))).encode())
            except PermissionError: return self.send_error(401)
            except KeyError: return self.send_error(400)
            except LookupError: return self.send_error(409)
            except (ValueError,TypeError,AttributeError): return self.send_error(400)
            except Exception: return self.send_error(502)
        if self.path in ('/edit','/plan','/suggest'):
            try:
                payload=json.loads(data)
                result={}
                if self.path=='/edit': result=studio.edit(OUT,payload,ff)
                elif self.path=='/plan': studio.save(OUT,payload,config)
                else:
                    meta=library.read_meta(studio.clip(OUT,payload['file']))
                    result=meta.get('social') or studio.suggest(meta)
                return self.reply(json.dumps(result).encode())
            except (TypeError,ValueError,KeyError,OverflowError): return self.send_error(400)
            except FileNotFoundError: return self.send_error(404)
            except PermissionError: return self.send_error(423)
            except Exception: return self.send_error(500)
        if self.path in ('/delete','/restore','/purge'):
            try:
                with library.lock:
                    if self.path=='/delete':
                        if data in studio.busy: raise PermissionError
                        if library.NAME.fullmatch(data) and library.read_meta(library.lookup(OUT,data)).get('social',{}).get('status')=='Scheduled':
                            return self.send_error(412)
                    if self.path=='/purge':
                        if self.headers.get('X-Confirm-Delete')!='permanent': return self.send_error(400)
                        library.purge_clip(OUT,data)
                    else: library.move_clip(OUT,data,self.path=='/restore')
            except ValueError: return self.send_error(400)
            except FileNotFoundError: return self.send_error(404)
            except FileExistsError: return self.send_error(409)
            except OSError: return self.send_error(423)
        elif self.path=='/watch':
            try: watches.edit(json.loads(data))
            except FileExistsError: return self.send_error(409)
            except (ValueError,TypeError,KeyError): return self.send_error(400)
            except OSError: return self.send_error(500)
        elif self.path=='/stop' and data in jobs:
            if jobs[data].get('watch') and not jobs[data].get('done'):
                watches.progress(jobs[data],stop=True)
            jobs[data]['stop']=True
            workflow.event('stop_requested','human',job=jobs[data])
        elif self.path=='/open':
            if data:
                folder=next((p.parent for p in library.files(OUT) if p.parent.name==data),None)
                if not folder: return self.send_error(404)
                os.startfile(folder)
            else: os.startfile(OUT)
        elif self.path=='/start':
            limit=None
            layout='auto'
            if data.startswith('{'):
                try:
                    payload=json.loads(data)
                    data=payload['url'].strip()
                    limit=payload.get('limit')
                    layout=payload.get('layout','auto')
                    if layout not in framing.MODES: return self.send_error(400)
                    if limit is not None and (type(limit)!=int or limit<1 or limit>9007199254740991):
                        return self.send_error(400)
                except (ValueError,KeyError,AttributeError): return self.send_error(400)
            try: u=urlsplit(data)
            except ValueError: return self.send_error(400)
            if u.scheme!='https' or not any((u.hostname or '').endswith('.'+h) or u.hostname==h for h in
                 ['youtube.com','youtu.be','kick.com','twitch.tv']) or '\\' in data or u.username:
                return self.send_error(400)
            j=dict(url=data,limit=limit,title=u.hostname,stage='Queued',count=0,layout=layout)
            j['run_id']=uuid.uuid4().hex
            jobs[j['run_id']]=j
            workflow.event('validated_and_queued',job=j,limit=limit)
            pending.put((data,j))
        else: return self.send_error(404)
        self.reply(b'{}')

if __name__=='__main__':
    if os.name=='nt':
        ThreadingHTTPServer.allow_reuse_address=False
    try:
        server=ThreadingHTTPServer(('127.0.0.1',8741),Handler)
    except OSError as exc:
        if getattr(exc,'winerror',None)!=10048: raise
        webbrowser.open('http://'+HOST)
        sys.exit(0)
    library.migrate(OUT)
    threading.Thread(target=studio.scheduler,args=(OUT,config,draft),daemon=True).start()
    threading.Thread(target=watches.run,daemon=True).start()
    threading.Thread(target=worker,daemon=True).start()
    print('Keep this window open while clipping. http://'+HOST,flush=True)
    webbrowser.open('http://'+HOST)
    server.serve_forever()
