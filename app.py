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
import export_check, performance, durable, coverage_check, postiz_link, studio, signals, library, recording, captions, speech_engine, framing, base64
import live_review, moment_quality, voice_profile, dialogue, quality_gate, personalization, kick_replay, workflow, highlights, monitor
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
    p = subprocess.run([FF,'-loglevel','error','-y',*args],capture_output=True,
                       creationflags=0 if performance.mode=='auto' else getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0))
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
def prepare_models(hinglish=False):
    global model,translator
    import bilingual
    requested=hinglish and bilingual.available()
    if model is not None and (getattr(model,'cutline_hinglish',False) is True)!=requested and not (
            requested and getattr(model,'prime_fallback',False) is True):
        model=None
    if model is None:
        free=performance.free_vram()
        options={'hinglish':True} if requested else {}
        if free is not None and free<1400:options['cpu']=True
        model=speech_engine.load_model(**options)
        performance.model_changed()
        if requested and getattr(model,'cutline_hinglish',False) is not True:
            model.prime_fallback=True
    if translator is None and (getattr(model,'cutline_turbo',False) is True or
                               getattr(model,'cutline_full',False) is True):
        translator=speech_engine.load_model(cpu=True)

def release_models():
    global model,translator
    import gc, bilingual
    with model_lock:
        if not pending.empty() or any(not j.get('done') for j in jobs.copy().values()):
            return False
        model=translator=None
        with dialogue.lock:
            dialogue._asr=dialogue._embed=None
        with bilingual.separation_lock:
            bilingual.separator.cache_clear()
        framing.shutdown()
    gc.collect()
    performance.model_changed()
    return True

last_job_end=time.monotonic()

def idle_models():
    released=None
    while True:
        time.sleep(15)
        last=last_job_end
        if last!=released and time.monotonic()-last >= (60 if performance.mode=='eco' else 600):
            if release_models():released=last

def warm_live(job):
    try:
        start=time.monotonic()
        prepare_models(job.get('prefs',{}).get('language')=='prime')
        workflow.event('models_ready','model',job=job,seconds=round(time.monotonic()-start,3))
    except Exception:
        workflow.event('warmup_deferred','model',job=job)
    if job.get('effectiveLayout',job.get('layout','auto')) in ('auto','speaker') and not job.get('stop'):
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
    prepare_models(job.get('prefs',{}).get('language')=='prime')
    hint=job.get('prefs',{}).get('language','auto')
    if hint=='prime':
        hint='hi'
        if getattr(model,'cutline_hinglish',False) is not True:
            job['note']='Hinglish Prime unavailable. Using standard Hindi.'
    job['stage']='Listening for Hindi, Hinglish and English'
    regions=job.get('_vad')
    isolated=False
    try:
        if (regions and (job.get('_trimmedLead') or live_review.sparse(regions,len(audio)/16000)) and hint!='en'
                and getattr(model,'cutline_hinglish',False) is not True):
            lang=hint
            if lang=='auto':
                lang,_,_=(translator or model).detect_language(audio=audio)
                if lang in ('hi','ur'):hint='hi'
                elif lang=='en':hint='en'
            if hint=='hi':
                words=live_review.decode(model,audio,regions,job['_confidence'])
                job['_languages'].append('hi')
                isolated=True
        if not isolated:
            words=speech_engine.decode(model,audio,translator,title=job.get('title',''),hint=hint,confidence=job.get('_confidence'),languages=job.get('_languages'))
    except RuntimeError:
        if model.model.device!='cuda': raise
        model=None
        model=speech_engine.load_model(cpu=True)
        performance.model_changed()
        if job.get('prefs',{}).get('language')=='prime':
            model.prime_fallback=True
            job['note']='Hinglish Prime unavailable. Using standard Hindi on CPU.'
        job['stage']='Transcribing on CPU'
        words=speech_engine.decode(model,audio,translator,title=job.get('title',''),hint=hint,confidence=job.get('_confidence'),languages=job.get('_languages'))
    words=captions.channel_spelling(words,job.get('title',''))
    if len(audio)>=5*16000:
        if regions is None:regions=highlights.regions(audio)
        lang='hi' if captions.contains_hindi(words) else ('en' if words else None)
        hindi=lang=='hi' or 'hi' in job.get('_languages',[])
        retries=[]
        if hindi and job.get('subtitles',True):
            import speech_review
            words=speech_review.rescue(model,audio,words,regions,job.get('_confidence',[]),retries)
        if not retries and not isolated:words=coverage_check.repair(model,audio,words,lang,regions)
        if hindi:
            import speech_review
            words=speech_review.sentences(speech_review.polish(captions.clean(words),job.get('title','')))
    return words

@workflow.trace('translate','model')
@serialized
def english_track(dest,title=''):
    import html
    audio=np.frombuffer(ff('-i',dest,'-vn','-ac','1','-ar','16000','-f','f32le','-'),dtype='<f4')
    global translator
    engine=model
    if engine is None or getattr(engine,'cutline_turbo',False) is True or getattr(engine,'cutline_hinglish',False) is True:
        if translator is None: translator=speech_engine.load_model(cpu=True)
        engine=translator
    full=getattr(engine,'cutline_full',False) is True
    duration=len(audio)/16000
    def translate(retry=False):
        params=dict(beam_size=3 if retry or not full else 1,no_repeat_ngram_size=5,repetition_penalty=1.05)
        if (retry and not incomplete) or not full: params.update(chunk_length=15)
        segments,_=engine.transcribe(audio,language='hi',task='translate',**params,
                                    temperature=0,vad_filter=(retry and not incomplete) or not full,condition_on_previous_text=False)
        return captions.spread(segments,duration)
    incomplete=False
    words=translate()
    if full:
        regions=highlights.regions(audio)
        score,needs_retry=captions.quality(words,regions,duration)
        incomplete=captions.open_translation(words)
        if needs_retry or incomplete:
            with workflow.step('retry_translation','model'):
                alt=translate(True)
                alt_score=captions.quality(alt,regions,duration)[0]
                if alt and not captions.open_translation(alt) and (alt_score>score or
                        (incomplete and alt_score>=score-.12)):
                    words=alt
                    workflow.event('replaced_translation')
    words=captions.contextual(words,title)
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
def moments(audio, words, require_speech=False,weights=None,prefs=None,evidence=None):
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
        breaks[end]=(min(duration,end+.25,max(end,following)),moment_quality.complete(text))
    choices=[]
    times=[w[0] for w in words]
    ordered=all(a<=b for a,b in zip(times,times[1:]))
    seen=set()
    target=(prefs or {}).get("seconds",36)
    for peak in range(0,n,2):
        a=max(0,min(peak-round(target*.36),n-target+2))
        a=min([s for s in starts if abs(s-a)<7] or [a],key=lambda s:abs(s-a)+min(abs(cuts-s))*.25)
        b=min(n,a+target)
        nearest=min((s for s in ends if abs(s-b)<7 and s>a+18),
                    key=lambda s:abs(s-b)-(2 if breaks[s][1] else 0),default=None)
        if nearest is None or not breaks[nearest][1]:
            # A finished thought is preferable to a longer cut ending mid-sentence.
            finished=[s for s in ends if a+13<=s<=b+6 and breaks[s][1]]
            if finished: nearest=min(finished,key=lambda s:abs(s-b))
        if nearest is not None:
            b=breaks[nearest][0]
        else:
            # Continuous speech without punctuation. Avoid cutting a word in half.
            b=min((end for _,end,_ in words if abs(end-b)<1 and end<=n),key=lambda end:abs(end-b),default=b)
        if ordered and times:
            index=bisect_left(times,a)
            setup=moment_quality.include_setup(words,index)
            if setup<index:a=times[setup]
            # Pre-roll must not include the preceding speaker's last syllable.
            previous=words[setup-1][1] if setup else 0
            a=max(0,a-.18,min(previous,a))
        else:a=max(0,a-.18)
        if b-a<min(13 if require_speech and nearest and breaks[nearest][1] else 15,n): continue
        if (a,b) in seen: continue
        seen.add((a,b))
        lines=words[bisect_left(times,a):bisect_left(times,b)] if ordered else [w for w in words if a<=w[0]<b]
        if len(lines)>=5 and not moment_quality.complete(lines[-1][2]):
            # Back up to the previous sentence instead of leaving a dangling clause.
            stop=next((i for i in range(len(lines)-2,3,-1)
                       if lines[i][1]-a>=13 and b-lines[i][1]<=7 and moment_quality.complete(lines[i][2])),None)
            if stop is not None:
                b=min(lines[stop+1][0],lines[stop][1]+.2)
                lines=lines[:stop+1]
        if evidence:
            regions,spans,events=evidence
            evidence_score=quality_gate.assess(lines,a,b,regions,spans)
            if evidence_score['reject']:continue
        if require_speech:
            spoken={int(t) for t,_,word in lines if any(c.isalpha() for c in word)}
            if len(spoken)<min(6,max(2,int((b-a)/4))): continue
        e=intensity[int(a):int(b)]
        score=e.mean()+e.std()+e.max()*.5+min(len(lines),60)/100
        score+=min(3,sum(t.endswith(('!','?')) for _,_,t in lines))*.12
        score+=.22*(min(abs(cuts-a))<3)
        if require_speech:
            score+=len(spoken)/(b-a)
            if nearest is not None and breaks[nearest][1]: score+=1.8
            if lines and lines[0][2][:1].isupper():score+=.18
            if lines and lines[-1][2].lower().strip('.,!?') in ('the','and','or','but','to','a','with','ki','aur'):score-=.8
            gap=max((right[0]-left[1] for left,right in zip(lines,lines[1:])),default=0)
            score-=min(.9,max(0,gap-3)*.15)
            if evidence:
                # Prefer an exchange with a payoff over a static wait or a lone shout.
                burst=quality_gate.reaction_bonus(events,a,b)
                if gap>=6 and burst<.2 and len(lines)<12:continue
                if burst>=.45 and len(lines)>=8 and moment_quality.complete(lines[-1][2]):
                    score+=.35
        if evidence:
            score+=quality_gate.reaction_bonus(events,a,b)+evidence_score['score']/200
        if lines:
            grade=moment_quality.assess(lines,b-a,quality_gate.reaction_bonus(events,a,b) if evidence else 0,
                                        clarity=evidence_score['score'] if evidence else None)
            score+=(grade['score']-50)/32+grade['sharePotential']['bonus']
            if 'ending' not in grade['traits']:score-=.65
            if 'Long speech gap' in grade['reasons']:score-=1.45
            score+=personalization.bonus(prefs,lines,b-a,grade)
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
def render(path,a,b,lines,dest,live=False,job=None,source_words=None):
    source_end=b
    original_lines=lines if source_words is None else source_words
    cuts=coverage_check.quiet_cuts(original_lines,job.get('regions',[]),a,b) if live and job else []
    if job and not job.get('subtitles',True):lines=[]
    if cuts:
        lines=coverage_check.retime(lines,cuts)
        b-=sum(y-x for x,y in cuts)
    groups=list(captions.groups(lines,a,b))
    sub=Path(dest.stem+'.srt')
    graph='[0:v]split[fg][bg];[bg]scale=180:320:force_original_aspect_ratio=increase,crop=180:320,boxblur=6:2,eq=brightness=-0.17,scale=720:1280:flags=fast_bilinear[back];[fg]scale=720:1280:force_original_aspect_ratio=decrease[front];[back][front]overlay=(W-w)/2:(H-h)/2,setsar=1'
    inputs=path if isinstance(path,tuple) else (path,)
    wide=graph
    if job is not None:
        job.pop('layoutPreview',None)
        job['stage']='Choosing camera framing'
        try:
            with workflow.step('camera_framing','model'):
                graph,label,spans=framing.plan(FF,inputs[0],a,source_end,original_lines,job.get('effectiveLayout',job.get('layout','auto')),wide,job.get('lastCamera'))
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
        job['lastCamera']=label.split()[-1].lower() if label.startswith('Facecam ') else None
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
    clean=dest.with_suffix('.master.part.mp4')
    keep=bool(groups and durable.retention())
    try:
        args=[arg for track in inputs for arg in ('-ss',str(a),'-i',track)]
        def encode(*codec):
            # Encode both versions from the same frames. Reuse final audio on later caption edits.
            audio_filter='loudnorm=I=-16:TP=-1.5:LRA=11'
            base=graph
            if cuts:
                # Keep audio, camera and caption clocks on the same timeline.
                skip='+'.join(f'between(t,{x-a:.5f},{y-a:.5f})' for x,y in cuts)
                base=graph+f",select='not({skip})',setpts=N/FRAME_RATE/TB"
                audio_filter=f"aselect='not({skip})',asetpts=N/SR/TB,"+audio_filter
            video=base+(',split[clean][caption];[caption]null' if keep else '')+subtitle+'[out]'
            codec=(*codec,'-threads:v',str(performance.threads()))
            extra=['-map','[clean]','-t',str(b-a),*codec,'-pix_fmt','yuv420p',clean] if keep else []
            ff('-threads',str(performance.threads()),*args,'-filter_complex_threads',str(performance.threads()),'-filter_complex',video,'-map','[out]','-map',f'{len(inputs)-1}:a:0','-t',str(b-a),
               '-af',audio_filter,'-ar','48000','-c:a','aac',
               *codec,'-pix_fmt','yuv420p','-movflags','+faststart',tmp,*extra)
            with workflow.step('verify_export'):
                export_check.verify(tmp,b-a)
                if keep:export_check.verify(clean,b-a,audio=False)
        hardware=False
        if performance.nvenc(live):
            try:
                encode('-c:v','h264_nvenc','-preset','p4','-rc','vbr','-cq','21','-b:v','0')
                hardware=True
                workflow.event('nvenc')
            except RuntimeError:
                performance.retry_at=time.monotonic()+120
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
        if job is not None:job["encoder"]="NVENC" if hardware else "CPU"
        if keep:clean.replace(dest.with_suffix('.master.mp4'))
        tmp.replace(dest)
        if groups: dest.with_suffix('.srt').write_bytes(sub.read_bytes())
        return cuts
    finally:
        if sub.resolve()!=dest.with_suffix('.srt').resolve(): sub.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
        clean.unlink(missing_ok=True)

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
    live=job.get('live')
    if live:
        regions=highlights.regions(audio)
        spans=quality_gate.classify(audio,regions)
        focus=live_review.conversation(regions,len(audio)/16000)
        windows=quality_gate.windows(len(audio)/16000,regions,spans)
        if focus and focus!=regions:
            edge=max(0,focus[0][0]-.45)
            windows=[(max(edge,a),b) for a,b in windows if b>edge]
        job['foregroundVoice']=None
        workflow.event('audio_gate',music=sum(k=='music' for _,_,k in spans),
                       noise=sum(k=='noise' for _,_,k in spans),windows=len(windows))
        if not windows:
            job['gateReason']='Waiting for dialogue above music or noise'
            return len(audio)/16000,[]
    with ThreadPoolExecutor(max_workers=3 if performance.parallel() else 1) as executor:
        voices=None
        if live:
            recognized=[]
            job['cameraBox']=[]
            job['uncertainVoice']=[]
            job['separatedVoice']=[]
            try:
                reference=voice_profile.read(job.get('profileKey')) if job.get('subtitles',True) else None
                job['voiceMatches']=[] if reference is not None else None
            except (OSError,ValueError,EOFError):
                reference=None
                job['voiceMatches']=[]
                job['note']='Voice profile unreadable. Replace or remove it.'
            evidence=(job['uncertainVoice'],reference,job['voiceMatches'])
            job['speakers']=[]
            job['agreement']=0
            # A second full English decode is wasteful on noisy, sparse windows.
            sparse_window=live_review.sparse(regions,len(audio)/16000)
            if not sparse_window and job.get('prefs',{}).get('language') not in ('hi','prime') and len(windows)==1 and windows[0][0]==0 and windows[0][1]==len(audio)/16000:
                voices=executor.submit(dialogue.inspect_audio,audio,regions,recognized,*evidence)
            elif job.get('subtitles',True):
                voices=executor.submit(dialogue.identify,audio,regions,*evidence)
        if live:camera=executor.submit(quality_gate.reactions,FF,path,len(audio)/16000,job.get('lastCamera'),job['cameraBox'])
        scene=executor.submit(signals.scan,FF,path,0,len(audio)/16000)
        try:
            if live:
                words=[]
                confidence=[]
                job['hindiSpans']=[]
                english=False
                speech_audio=audio
                import bilingual
                if voices is not None and reference is not None and performance.mode!='eco' and bilingual.SEP.is_file():
                    try:
                        voices.result()
                        speech_audio=bilingual.isolate(audio,reference,job['uncertainVoice'],job['separatedVoice'])
                    except Exception as exc:
                        workflow.event('separation_unavailable',reason=type(exc).__name__)
                for start,stop in windows:
                    job['_confidence']=[]
                    job['_languages']=[]
                    job['_trimmedLead']=focus!=regions
                    job['_vad']=[(max(0,a-start),min(stop,b)-start) for a,b in regions if b>start and a<stop]
                    try:group=speech(speech_audio[round(start*16000):round(stop*16000)],job)
                    finally:
                        job.pop('_vad',None)
                        job.pop('_trimmedLead',None)
                    detected=job.pop('_languages')
                    recognized.extend(detected)
                    english=english or 'en' in detected
                    if 'hi' in detected:job['hindiSpans'].append((start,stop))
                    confidence.extend((start+t,p) for t,p in job.pop('_confidence'))
                    words.extend((start+x,start+y,t) for x,y,t in group)
                if voices is not None:
                    try:
                        turns,second,replies=voices.result()
                        job['speakers']=turns
                        if reference is None and job.get('voiceMatches') is None:
                            job['foregroundVoice']=live_review.foreground(audio,turns)
                        if english and not job['hindiSpans'] and second:
                            words,job['agreement']=dialogue.reconcile(words,second,replies,turns)
                        workflow.event('speaker_review',turns=len(turns),agreement=job['agreement'])
                    except Exception as exc:
                        workflow.event('speaker_fallback',reason=type(exc).__name__)
                words=quality_gate.clean(captions.contextual(captions.clean(words),job.get('title','')),regions)
            else:words=speech(audio,job)
        except Exception as exc:
            job['note']='Captions unavailable · using sound peaks ('+type(exc).__name__+')'
            words=[]
        weights=signals.engagement(scene.result(),job.get('scanned',0))
        workflow.event('scene_scan',active_seconds=int(np.count_nonzero(weights)))
    if job.get('live'):
        if not words and job.get('note','').startswith('Captions unavailable'):
            raise RuntimeError('Live transcription failed')
        events=camera.result()
        job['reactionEvents']=events
        job['gateReason']='Waiting for clear speech'
        job['captionRatings']={}
        ranked=[]
        for start,stop in windows:
            if stop-start<5:continue
            if stop-start<13 and (start>0 or stop<len(audio)/16000):
                group=[w for w in words if start<=w[0]<stop]
                ranked.append((quality_gate.reaction_bonus(events,start,stop),start,stop,group))
                continue
            # Score within the speech island so music cannot move the boundaries.
            local=[(x-start,y-start,w) for x,y,w in words if start<=x<stop]
            relative=lambda pairs:[(x-start,y-start) for x,y in pairs]
            evidence=(relative(regions),[(x-start,y-start,k) for x,y,k in spans],
                      [(t-start,v) for t,v in events])
            for score,a,b,group in moments(audio[round(start*16000):round(stop*16000)],local,True,
                    weights[int(start):],job.get('prefs'),evidence):
                ranked.append((score,start+a,start+b,[(x+start,y+start,w) for x,y,w in group]))
        ranked.sort(key=lambda r:r[0],reverse=True)
        job['regions']=coverage_check.pause_regions(audio,regions,weights)
        checked=[]
        for score,a,b,group in ranked:
            a,group=dialogue.reaction_start(group,a,b,events)
            a,b,group,issues=coverage_check.refine(group,a,b,regions)
            if any(issue in issues for issue in ('Incomplete thought','Unrelated moderation aside')):continue
            if 'Check ending' in issues and not coverage_check.resolved(group):continue
            if b-a<5 or len(group)<5:continue
            b=quality_gate.speech_end(b,len(audio)/16000,regions,words)
            rating=quality_gate.assess(group,a,b,regions,spans,confidence)
            dialogue.confidence(rating,job['agreement'],job['speakers'],a,b)
            if (rating['score']<55 and 'Low recognition confidence' in rating['reasons']
                    and quality_gate.reaction_bonus(events,a,b)<.2):
                rating['reject']=True
            if job.get('subtitles',True) and rating['reject']:
                workflow.event('reject_caption',score=rating['score'])
                continue
            job['captionRatings'][str(a)]=rating
            checked.append((score,a,b,group))
        if ranked and not checked:job['gateReason']='Skipped an incomplete or low-confidence highlight'
        workflow.event('quality_gate',candidates=len(ranked),accepted=len(checked),reaction_samples=len(events))
        ranked=checked
        ranked.sort(key=lambda item:len(coverage_check.report(item[3],item[1],item[2],regions)))
        job['qualityChecks']={str(a):coverage_check.report(group,a,b,regions) for _,a,b,group in ranked}
        return len(audio)/16000,ranked
    return len(audio)/16000,moments(audio,words,weights=weights,prefs=job.get("prefs"))

def publish(items,job):
    for _,offset,path,a,b,lines in items:
        if job.get('stop') and (not job['live'] or job.get('watch')): break
        history=job.setdefault('_prior',[])
        signature=moment_quality.fingerprint(' '.join(w for _,_,w in lines))
        if moment_quality.duplicate(signature,history):
            workflow.event('skip_repeated_highlight')
            continue
        started=time.time()
        job['stage']='Rendering vertical video'
        folder=library.folder_for(OUT,job['source'],job['title'],datetime.fromtimestamp(job.get('started',started)))
        name=time.strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:6]+'.mp4'
        if durable.active(job):
            performance.check_space(OUT,job,(b-a)*2_000_000)
            if job.get('limit') and job['count']>=job['limit']:break
            slot=str(round(offset+a,1)) if not job.get('live') else 'live-'+str(job.get('nextPiece',0))+'-'+str(round(a,2))
            name=durable.db.slot(job,slot,name)
            prev=library.lookup(OUT,name)
            if prev.is_file() and library.read_meta(prev).get('run')==job['run_id']:continue
        rating=job.get('captionRatings',{}).get(str(a))
        enabled=job.get('subtitles',True)
        if enabled and rating and rating['reject']:continue
        reaction=quality_gate.reaction_bonus(job.get('reactionEvents',[]),a,b)
        dest=folder/name
        hindi=captions.contains_hindi(lines) or (job.get('live') and quality_gate.overlap(job.get('hindiSpans',[]),a,b)>0)
        with workflow.step('romanize_and_clean'):
            lines=durable.replace(captions.clean(lines),durable.prefs(job.get('creator')))
        source_words=lines
        mode='all' if enabled else 'off'
        if not enabled:
            lines=[]
        elif job.get('live'):
            import lipsync
            if len({k for _,_,k in job.get('speakers',[])})>1:
                job['multiVoice']=True
            if job.get('multiVoice') or job.get('voiceMatches') is not None:
                job['stage']='Checking streamer lip sync'
                with workflow.step('lip_sync','mixed'):
                    lines=lipsync.select(FF,path,a,b,source_words,job)
                mode='streamer' if lines else 'unverified'
                if (not lines and not job.get('cameraBox') and job.get('voiceMatches') is None
                        and job.get('foregroundVoice') is not None):
                    lines=live_review.select(source_words,job['speakers'],job['foregroundVoice'],job['uncertainVoice'])
                    if lines:mode='foreground'
                workflow.event('lip_sync_result',kept=len(lines),total=len(source_words))
        with library.lock: library.pending_exports.add(dest.name)
        try:
            with durable.encoder:
                options={} if mode=='all' else dict(source_words=source_words)
                cuts=render(path,a,b,lines,dest,live=job.get('live',False),job=job,**options) or []
            original_end=b
            if cuts:
                lines=coverage_check.retime(lines,cuts)
                b-=sum(y-x for x,y in cuts)
                workflow.event('pause_trim',seconds=round(original_end-b,3))
            meta=dict(source=job['source'],title=job['title'],start=round(offset+a),
                      kind=job.get('kind','Recording'),capture=job.get('started'),layout=job.get('framing'),
                      duration=round(b-a),excerpt=' '.join(t for _,_,t in lines[:12]))
            meta['subtitleMode']=mode
            if enabled and job.get('voiceMatches') is not None:meta['voiceProfileUsed']=True
            if mode=='foreground':
                meta.update(review=True,checks=['Estimated foreground speaker. Check attribution.'])
            if mode!='all':rating=None
            if rating:meta['captionConfidence']=rating
            if job.get('live'):
                meta['reactionBonus']=reaction
                meta['speakerTurns']=dialogue.clipped_turns(job.get('speakers',[]),a,original_end,cuts)
                meta['reactionPeaks']=sum(a<=t<=original_end and s>=.35 for t,s in job.get('reactionEvents',[]))
            if cuts: meta['sourceEnd']=round(offset+original_end,2)
            if cuts: meta['removedPauses']=[[round(x-a,3),round(y-a,3)] for x,y in cuts]
            if durable.active(job):
                issues=job.get('qualityChecks',{}).get(str(a),coverage_check.report(lines,a,b,[]))
                if mode!='all':issues=['No verified streamer voice' if meta.get('voiceProfileUsed') else 'No verified lip sync'] if mode=='unverified' else []
                if mode=='foreground':issues=['Estimated foreground speaker. Check attribution.']
                if rating and (rating['score']<70 or any(r in rating['reasons'] for r in ('Short speech sample','Rapid speaker changes','Transcripts differ'))):issues=issues+(rating['reasons'] or ['Check captions'])
                if job.get('effectiveLayout',job.get('layout'))=='speaker' and job.get('framing')=='Full frame':issues.append('Check crop')
                meta.update(run=job['run_id'],creator=job.get('creator',job['source']),checks=issues,
                            review=bool(issues),master=dest.with_suffix('.master.mp4').exists())
                if lines:
                    dest.with_suffix('.words.json').write_text(json.dumps([[max(0,round(t-a,3)),min(round(b-a,3),round(e-a,3)),w] for t,e,w in lines]),'utf8')
            meta['captionGap']=captions.longest_gap(dest.with_suffix('.srt'),b-a) if mode=='all' else 0
            if job.get('profileKey'): meta['profileKey']=job['profileKey']
            if signature:meta['momentSignature']=signature
            scored=coverage_check.retime(source_words,cuts) if cuts else source_words
            meta['highlight']=moment_quality.assess(scored,b-a,reaction,
                signals.audience(offset+a,offset+original_end,job.get('_heat',[])),
                rating['score'] if rating else None,history)
            if mode=='all':workflow.event('caption_coverage',longest_gap=meta['captionGap'])
            if hindi and mode=='all':
                job['stage']='Preparing English subtitles'
                try: meta['english']=english_track(dest,job.get('title',''))
                except Exception:
                    job['note']='English translation unavailable. Hinglish captions saved.'
            meta['social']=studio.suggest(meta)
            studio.write(dest,meta)
            library.summary(folder)
            job['count']+=1
            if signature:history.append(signature)
            if job.get('live'):
                job['lastCut']=offset+original_end
                job['signatures']=(job.get('signatures',[])+[durable.signature(source_words)])[-12:]
            durable.save(job)
            if job.get('watch'): watches.progress(job)
            workflow.event('indexed',file=dest.name,start=meta['start'],duration=meta['duration'],
                           subtitles=dest.with_suffix('.srt').exists(),english=bool(meta.get('english')))
            if config.exists() and not meta.get('review'):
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
    categories=[moment_quality.category(item[-1]) for item in items]
    signatures=[moment_quality.fingerprint(' '.join(w[2] for w in item[-1])) for item in items]
    repeated=[0.]*len(items)
    nearest=[300]*len(items)
    remaining=list(range(len(items)))
    while remaining and len(chosen)<limit:
        winner=max(remaining,key=lambda i:scores[i]-repeated[i]-1.4*(1-nearest[i]/300))
        remaining.remove(winner)
        chosen.append(items[winner])
        if signatures[winner]:
            remaining=[i for i in remaining if not moment_quality.duplicate(signatures[i],[signatures[winner]])]
        for i in remaining:
            if categories[i] and categories[i]==categories[winner]:
                repeated[i]=max(repeated[i],.45)
            shared=topics[i]&topics[winner]
            if len(shared)>=3:
                repeated[i]=max(repeated[i],1.2*len(shared)/len(topics[i]|topics[winner]))
            nearest[i]=min(nearest[i],abs(times[i]-times[winner]))
    return chosen

def apply_preferences(url,info,job):
    creator=info.get('channel_id') or info.get('uploader_id') or info.get('channel')
    fallback=durable.identity(url) if urlsplit(url).hostname else job['source']
    job['creator']=str(creator or fallback)
    job['profileKey']=personalization.scope(url,job['creator'])
    catalog=library.snapshot(OUT)['clips']
    job['_prior']=[m['momentSignature'] for m in catalog.values()
                   if m.get('momentSignature') and m.get('profileKey')==job['profileKey']
                   and m.get('source')!=job['source']]
    job['_heat']=info.get('heatmap') or []
    job['prefs']=personalization.for_job(durable.db,catalog,job['profileKey'],job['source'])
    job['effectiveLayout']=job['prefs']['layout'] if job.get('layout','auto')=='auto' else job['layout']
    workflow.event('creator_preferences',votes=sum(job['prefs']['votes'].values()),learning=job['prefs']['learn'])

def download_recording(url,job):
    import tempfile
    job.update(eta=None,progress=0)
    with tempfile.TemporaryDirectory(prefix='cutline-scratch-',dir=ROOT/'work') as folder:
        (Path(folder)/'.cutline-temp').touch()
        info=recording.download(url,job,Path(folder))
        if 'prefs' not in job:
            job['source']=job.get('source') or library.source_id(info,uuid.uuid4().hex)
            apply_preferences(url,info,job)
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
        cached=durable.db.section(job,offset) if durable.active(job) else None
        if cached is not None:
            length,saved=cached
            batch=[(score,0,tracks,a,b,group) for score,a,b,group in saved]
            if limit:pool=shortlist(pool,batch,limit)
            else:publish(batch,job)
            job['scanned']=offset+length
            if length<359:break
            offset+=360
            continue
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
        for score,a,b,group in moments(audio,lines,prefs=job.get("prefs"),weights=signals.engagement(signals.scan(FF,tracks[0],offset,360,info.get('heatmap')),offset)):
            if job.get('_prior') and moment_quality.duplicate(moment_quality.fingerprint(' '.join(w for _,_,w in group)),job['_prior']):continue
            if limit and group:
                if has_intro and offset+a<240: score*=.45
                if group[0][2][:1].isupper(): score+=.35
                if group[-1][2].endswith(('.','?','!')): score+=.35
            absolute=[(t+offset,end+offset,text) for t,end,text in group]
            batch.append((score,0,tracks,offset+a,offset+b,absolute))
        job['scanned']=offset+len(audio)/16000
        if durable.active(job):durable.db.section(job,offset,[len(audio)/16000,[(s,a,b,group) for s,_,_,a,b,group in batch]])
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
    with tempfile.TemporaryDirectory(prefix='cutline-scratch-',dir=ROOT/'work') as folder:
        (Path(folder)/'.cutline-temp').touch()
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
                ranked=[(score+highlights.content_score(reviewed[a],b-a)+personalization.bonus(job.get("prefs"),reviewed[a],b-a) if a in reviewed else score,a,b)
                        for score,a,b in pool]
                ranked=[item for item in ranked if not moment_quality.duplicate(
                    moment_quality.fingerprint(' '.join(w for _,_,w in reviewed.get(item[1],[]))),job.get('_prior',[]))]
                pool=highlights.diverse(ranked,limit,duration,reviewed)
                workflow.event('finalists',reviewed=len(reviewed),starts=[round(x[1]) for x in pool])
            job['target']=len(pool)
            export(full,pool,Path(folder))

def analyze_piece(folder,piece,job):
    i=int(piece.stem)
    previous=folder/f'{i-1:06}.mkv'
    unused=job.get('liveOffset',0)-job.get('lastCut',0)
    path,lead=piece,0
    if previous.exists() and unused>=2:
        path,lead=durable.join_tail(folder,previous,piece,min(10,unused),ff,prefix=f'pass{i}-')
    duration,choices=analyze(path,job)
    state={k:job[k] for k in ('qualityChecks','cameraBox','foregroundVoice','uncertainVoice','separatedVoice','voiceMatches','speakers','agreement','regions','hindiSpans','reactionEvents','captionRatings','gateReason','note') if k in job}
    return path,lead,duration,choices,state


def overlap_export(publish_current,prepare_next,ready):
    """One speculative section at most. Never access an open capture file."""
    from contextvars import copy_context
    finished=threading.Event()
    def wait_for_section():
        while not finished.is_set():
            if ready():return prepare_next()
            finished.wait(.2)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(copy_context().run,wait_for_section)
        try:publish_current()
        finally:finished.set()
        return future.result()


def live_piece(folder,piece,job,ahead=None,closed=None):
    i=int(piece.stem)
    job['nextPiece']=i
    durable.save(job)
    previous=folder/f'{i-1:06}.mkv'
    base=job.get('liveOffset',0)
    prepared=ahead.pop(i,None) if ahead is not None else None
    path,lead,duration,choices,state=prepared or analyze_piece(folder,piece,job)
    if prepared:job.update(state)
    if len({k for _,_,k in job.get('speakers',[])})>1:job['multiVoice']=True
    origin=base-lead
    job['scanned']=max(base,origin+duration)
    batch=[]
    for score,a,b,lines in choices:
        if origin+a<job.get('lastCut',0)-.05:
            a=job['lastCut']-origin
            lines=[w for w in lines if w[0]>=a]
            if b-a<13 or not lines:continue
        if durable.duplicate(lines,job.get('signatures',[])):continue
        if job.get('_prior') and moment_quality.duplicate(moment_quality.fingerprint(' '.join(w for _,_,w in lines)),job['_prior']):continue
        batch.append((score,origin,path,a,b,lines))
    # Prefer one coherent thought over several adjacent fragments.
    batch=batch[:1]
    job['batchEnd']=job['count']+len(batch)
    if ahead is not None and batch and (not job.get('limit') or job['count']+1<job['limit']) and performance.allow_lookahead():
        expected=origin+batch[0][4]
        following=folder/f'{i+1:06}.mkv'
        snapshot=dict(job,liveOffset=job['scanned'],lastCut=expected)
        def ready():
            return (not job.get('stop') and following.exists() and
                    ((folder/f'{i+2:06}.mkv').exists() or (closed and closed())))
        def prepare():
            workflow.event('overlap_analysis',section=i+1)
            try:return analyze_piece(folder,following,snapshot)
            except Exception as exc:
                workflow.event('overlap_retry',reason=type(exc).__name__)
                return None
        result=overlap_export(lambda:publish(batch,job),prepare,ready)
        if result and job.get('lastCut')==expected:ahead[i+1]=result
    else:publish(batch,job)
    job.update(nextPiece=i+1,liveOffset=job['scanned'])
    durable.save(job)
    previous.unlink(missing_ok=True)
    for name in ('tail.mkv','joined.mkv','parts.txt'):(folder/f'pass{i}-{name}').unlink(missing_ok=True)
    return batch

def resume_capture(j):
    import av
    folder=Path('work')/j['run_id']
    if not j.get('recovering'):return
    # Reconcile a completed atomic export even if interrupted before updating SQLite.
    done=[library.read_meta(p) for p in library.files(OUT)]
    done=[m for m in done if m.get('run')==j['run_id'] and not m.get('edited')]
    j['count']=max(j['count'],j.get('baseCount',0)+len(done))
    if j.get('watch'):watches.progress(j)
    if j.get('limit') and j['count']>=j['limit']:
        if folder.is_dir():
            for part in folder.glob('[0-9]*.mkv'):part.unlink(missing_ok=True)
        return
    if j.get('kind')!='Live' or not folder.is_dir():return
    j.update(live=True,scanned=j.get('liveOffset',0),renderSeconds=15)
    for part in sorted(folder.glob('[0-9]*.mkv')):
        if not part.stem.isdigit() or int(part.stem)<j.get('nextPiece',0):continue
        if j.get('stop') or j.get('limit') and j['count']>=j['limit']:break
        try:
            with av.open(str(part)) as media:
                if not media.streams.audio or not media.streams.video:continue
        except (ValueError,OSError):continue
        live_piece(folder,part,j)
    # A new stream connection is discontinuous, so do not splice the old tail.
    for part in folder.glob('[0-9]*.mkv'):part.unlink(missing_ok=True)

def guard_capture(proc,folder,j):
    while proc.poll() is None:
        try:
            durable.space(folder)
            if sum(1 for p in folder.glob('[0-9]*.mkv') if p.stem.isdigit() and int(p.stem)>=j.get('nextPiece',0))>9:
                raise BufferError
        except (OSError,BufferError) as exc:
            j['note']='Capture paused. Free disk space or reduce concurrent streams.'
            try:proc.terminate()
            except OSError:pass
            return
        time.sleep(2)

def segment_source(url,job,local=None,live_info=None):
    import yt_dlp
    folder=Path('work')/(job['run_id'] if durable.active(job) else uuid.uuid4().hex)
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
    apply_preferences(url,info,job)
    if live and durable.active(job):
        broadcast=library.source_id(info,job['source'])
        if job.get('broadcast') and job['broadcast']!=broadcast:
            job['note']='Previous broadcast ended. Start a new job for the next one.'
            return
        job['broadcast']=broadcast
        with durable.lock:
            for other in jobs.copy().values():
                if other is not job and not other.get('done') and other.get('claimed')==broadcast and durable.key(other)[1:]==durable.key(job)[1:]:
                    job['note']='This broadcast is already being captured.'
                    return
            job['claimed']=broadcast
    durable.save(job)
    signals.start_chat(info,job)
    workflow.event('route',live=bool(live),platform=info.get('extractor_key'),duration=job['duration'])
    if job.get('recovering') and job.get('broadcast') and not live:
        job['note']='Broadcast finished while offline. Saved available sections.'
        return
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
    first=job.get('nextPiece',0) if live else 0
    args+=['-segment_start_number',str(first),'-map','0:v:0','-map','1:a:0' if len(info.get('requested_formats') or [])>1 else '0:a:0',
           '-c','copy','-f','segment','-segment_time',str(LIVE_SECONDS) if live else '360',
           '-reset_timestamps','1',str(folder/'%06d.mkv')]
    job['live']=bool(live)
    job['stage']=f'Recording live · first pass after {LIVE_SECONDS} seconds' if live else 'Reading video'
    folder.mkdir(exist_ok=True)
    workflow.event('capture_started','external')
    proc=subprocess.Popen(args,stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
    if live and model is None:
        threading.Thread(target=warm_live,args=(job,),daemon=True).start()
    if durable.active(job) and live:threading.Thread(target=guard_capture,args=(proc,folder,job),daemon=True).start()
    i=first
    ahead={}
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
                if live and durable.active(job):
                    batch=live_piece(folder,piece,job,ahead,lambda:proc.poll() is not None)
                    if limit and job['count']>=limit:return
                    job['nextPass']=time.time()+max(0,LIVE_SECONDS-(time.time()-job['started']-job['scanned']))
                    job['stage']='Recording live' if batch else job.get('gateReason','Waiting for clear speech')
                    i+=1
                    continue
                duration,highlights=analyze(piece,job)
                offset=job['scanned']
                job['scanned']+=duration
                batch=[(score,offset,piece,a,b,lines) for score,a,b,lines in highlights]
                if job.get('_prior'):
                    batch=[row for row in batch if not moment_quality.duplicate(
                        moment_quality.fingerprint(' '.join(w for _,_,w in row[-1])),job['_prior'])]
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
        for manifest in folder.glob('pass*-parts.txt'):manifest.unlink(missing_ok=True)
        if not any(folder.iterdir()): folder.rmdir()

def run_job(url,j,info=None):
    global last_job_end
    try:
        with workflow.run(j):
            try:
                if not j.get('stop'):
                    j['stage']='Waiting for available processing slot'
                    with durable.capacity:
                        durable.space(OUT)
                        resume_capture(j)
                        for attempt in range(3):
                            if j.get('stop') or (j.get('limit') and j['count']>=j['limit']):break
                            try:
                                if info is None or attempt:capture(url,j)
                                else:segment_source(url,j,live_info=info)
                                break
                            except Exception as exc:
                                if attempt>=2 or not (type(exc).__name__ in ('DownloadError','TimeoutExpired','Unavailable') or
                                        isinstance(exc,requests.RequestException) or 'Stream interrupted' in str(exc)):raise
                                j['stage']='Retrying source connection'
                                workflow.event('retry_source','external',attempt=attempt+1)
                                time.sleep(2**attempt)
                j['stage']='Stopped' if j.get('stop') else ('Finished' if j['count'] else 'No usable audio found')
            except Exception as e:
                print(type(e).__name__,flush=True)
                j['stage']='Stopped' if j.get('stop') else 'Failed during '+j['stage'].lower()
                if not j.get('stop'):
                    j['note']=('No accessible audio and video tracks. Check availability or sign-in requirements.'
                               if 'track' in j['stage'] else 'Processing failed ('+type(e).__name__+').')
                    if isinstance(e,export_check.InvalidExport):j["note"]="Export failed audio or video checks. Retry this source."
                    if isinstance(e,performance.LowSpace):j["note"]=str(e)
    finally:
        signals.end_chat()
        j.pop('layoutPreview',None)
        j.pop('_prior',None)
        j.pop('_heat',None)
        last_job_end=time.monotonic()
        j['done']=True
        if durable.active(j):durable.db.finish(j)
        if j.get('watch'): watches.finish(j)

def worker():
    while True:
        item=pending.get()
        try:run_job(*item)
        finally:pending.task_done()

def launch_live(j,info):
    j['baseCount']=j['count']
    durable.save(j)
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
            return self.reply(json.dumps(dict(performance=performance.mode,channels=watches.snapshot(),jobs={k:{n:v for n,v in j.copy().items() if n not in ('voiceMatches','_prior','_heat')} for k,j in jobs.copy().items()},postiz=config.exists(),now=time.time(),**catalog)).encode())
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
        if not 0<=size<=65536: return self.send_error(413)
        data=self.rfile.read(size).decode(errors='replace').strip()
        if self.path=='/performance':
            if data not in performance.MODES:return self.send_error(400)
            durable.db.set('performance',data)
            performance.mode=data
            return self.reply(b'{}')
        if self.path=='/postiz':
            try: return self.reply(json.dumps(postiz_link.setup(config,json.loads(data))).encode())
            except PermissionError: return self.send_error(401)
            except KeyError: return self.send_error(400)
            except LookupError: return self.send_error(409)
            except (ValueError,TypeError,AttributeError): return self.send_error(400)
            except Exception: return self.send_error(502)
        if self.path in ('/feedback','/profile','/edit','/plan','/suggest','/captions','/batch','/voice'):
            try:
                payload=json.loads(data)
                result={}
                if self.path in ('/feedback','/profile'): result=personalization.update(OUT,payload,self.path=='/feedback')
                elif self.path=='/voice':
                    path=studio.clip(OUT,payload['file'])
                    key=library.read_meta(path).get('profileKey')
                    result=voice_profile.manage(path,key,payload,ff,highlights.regions)
                elif self.path=='/batch':
                    result=library.batch(OUT,payload['files'],payload.get('restore') is True,studio.busy)
                elif self.path=='/captions': result=studio.caption_data(OUT,payload,ff)
                elif self.path=='/edit': result=studio.edit(OUT,payload,ff)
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
            durable.save(jobs[data])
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
            subtitles=True
            if data.startswith('{'):
                try:
                    payload=json.loads(data)
                    data=payload['url'].strip()
                    limit=payload.get('limit')
                    subtitles=payload.get('subtitles',True)
                    if type(subtitles) is not bool:return self.send_error(400)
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
            j=dict(url=data,limit=limit,title=u.hostname,stage='Queued',count=0,layout=layout,subtitles=subtitles)
            j['run_id']=uuid.uuid4().hex
            with durable.lock:
                if any(not x.get('done') and durable.key(x)==durable.key(j) for x in jobs.copy().values()):
                    return self.send_error(409)
                if sum(not x.get('done') for x in jobs.copy().values())>=32:return self.send_error(429)
                try:durable.space(OUT)
                except OSError:return self.send_error(507)
                durable.save(j)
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
    durable.db=durable.Queue(ROOT/'work'/'cutline.sqlite3')
    saved=durable.db.get('performance','auto')
    if saved in performance.MODES:performance.mode=saved
    try:performance.cleanup(ROOT/'work')
    except OSError:pass
    for j in durable.db.recover():
        if j.get('stop'):
            durable.db.finish(j)
            continue
        jobs[j['run_id']]=j
        if j.get('watch'):watches.active[j['watch']]=j
        pending.put((j['url'],j))
    threading.Thread(target=idle_models,daemon=True).start()
    def expire():
        while True:
            try:durable.cleanup(OUT)
            except OSError:pass
            time.sleep(3600)
    threading.Thread(target=expire,daemon=True).start()
    threading.Thread(target=studio.scheduler,args=(OUT,config,draft),daemon=True).start()
    threading.Thread(target=watches.run,daemon=True).start()
    threading.Thread(target=worker,daemon=True).start()
    print('Keep this window open while clipping. http://'+HOST,flush=True)
    webbrowser.open('http://'+HOST)
    try:server.serve_forever()
    finally:
        server.server_close()
        framing.shutdown()
