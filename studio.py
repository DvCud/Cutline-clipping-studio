from pathlib import Path
"""Local clip edits and draft planning. No public publishing routes."""
import json,math,re,threading,time,uuid
import library, captions, durable

busy=set()
encode_slot=durable.encoder

def clip(root,name):
    if not isinstance(name,str) or not library.NAME.fullmatch(name): raise ValueError
    p=library.lookup(root,name)
    if p.parent==root or not p.is_file() or p.resolve()!=p or p.with_suffix('.json').is_symlink():
        raise FileNotFoundError
    if name in busy or name in library.pending_exports: raise PermissionError
    return p

def write(p,m):
    tmp=p.parent/(uuid.uuid4().hex[:12]+'.tmp')
    tmp.write_text(json.dumps(m),encoding='utf8')
    tmp.replace(p.with_suffix('.json'))
    library.invalidate()

def suggest(m):
    title=re.sub(r'\s*\d{4}-\d\d-\d\d \d\d:\d\d$','',m.get('title','')).strip()
    excerpt=' '.join(m.get('excerpt','').split())
    topic=re.split(r'\s+[|·]\s+',title)[0][:80]
    hook=next((s for s in re.split(r'(?<=[?!.])\s+',excerpt) if 16<=len(s)<=75),None)
    tags=['#Shorts','#Highlights']
    for term,tag in [('valorant|lcq|vct','Valorant'),('bgmi|pubg','BGMI'),('podcast','Podcast'),('gaming|gameplay|esports','Gaming'),('watch ?party','WatchParty')]:
        if re.search(term,title+' '+excerpt,re.I): tags.append('#'+tag)
    if m.get('english'): tags.append('#Hinglish')
    return dict(title=hook or topic or 'Stream highlight',caption=(topic if hook else excerpt) or title,
                tags=' '.join(tags),status='Suggested',due=None,target='local')

def save(root,data,config):
    with library.lock:
        p=clip(root,data['file'])
        m=library.read_meta(p)
        if not m: raise ValueError
        fields={}
        for k,limit in [('title',100),('caption',2000),('tags',300)]:
            v=data[k]
            if not isinstance(v,str) or len(v)>limit: raise ValueError
            fields[k]=v.strip()
        if not fields['title']: raise ValueError
        due=data.get('due')
        target=data.get('target','local')
        if target not in ('local','postiz'): raise ValueError
        if due is not None and (type(due) not in (int,float) or not math.isfinite(due) or not 0<due<32503680000):
            raise ValueError
        if target=='postiz':
            if not config.exists() or due is None or data.get('confirmed') is not True: raise ValueError
            fields['channel']=json.loads(config.read_text('utf-8-sig'))['channel']
        fields.update(target=target,due=due,status='Scheduled' if due else 'Saved')
        m['social']=fields
        write(p,m)

def tick(root,config,send):
    catalog=library.snapshot(root)['clips']
    for name,m in catalog.items():
        item=m.get('social',{})
        if name in busy: continue
        if item.get('status')!='Scheduled' or item['due']>time.time(): continue
        with library.lock:
            try: p=clip(root,name)
            except (PermissionError,FileNotFoundError): continue
            meta=library.read_meta(p)
            if meta.get('social')!=item: continue
            draft=meta['social']
            if draft['target']=='local':
                draft['status']='Ready'
                write(p,meta)
                continue
            draft['status']='Sending'
            write(p,meta)
            busy.add(name)
        try:
            text='\n\n'.join(draft[k] for k in ('title','caption','tags') if draft[k])
            send(p,text,expected=draft['channel'])
            draft['status']='Sent to Postiz'
        except Exception:
            draft['status']='Check Postiz before retrying'
        finally:
            with library.lock:
                busy.discard(name)
                write(p,meta)

def scheduler(root,config,send):
    while True:
        try: tick(root,config,send)
        except Exception as exc: print('Draft planner',type(exc).__name__,flush=True)
        time.sleep(5)

def retime(src,dest,start,end):
    if not src.is_file(): return ''
    vtt=src.suffix=='.vtt'
    def stamp(t):
        mins,ms=divmod(round(t*1000),60000)
        return f'{mins//60:02}:{mins%60:02}:{ms//1000:02}'+('.' if vtt else ',')+f'{ms%1000:03}'
    def seconds(t):
        h,m,s=t.replace(',','.').split(':')
        return int(h)*3600+int(m)*60+float(s)
    cues=[]
    for block in re.split(r'\n\s*\n',src.read_text('utf-8-sig').strip()):
        lines=block.splitlines()
        for i,line in enumerate(lines):
            if ' --> ' not in line: continue
            a,b=map(seconds,line.split(' --> '))
            a,b=max(a,start),min(b,end)
            if b-a>.01: cues.append((stamp(a-start),stamp(b-start),'\n'.join(lines[i+1:])))
            break
    if not cues: return ''
    content='WEBVTT\n\n' if vtt else ''
    for i,(a,b,t) in enumerate(cues,1):
        content+=('' if vtt else f'{i}\n')+f'{a} --> {b}\n{t}\n\n'
    dest.write_text(content,'utf8')
    return ' '.join(t for _,_,t in cues)[:150]

def source_span(meta,a,b):
    """Map an edited playback interval back across omitted source pauses."""
    if meta.get('start') is None:return None
    cuts=meta.get('removedPauses',[])
    left,right=a,b
    kept=[]
    for x,y in cuts:
        if x<=left:
            left+=y-x
            right+=y-x
        elif x<right:
            kept.append([round(x-left,3),round(y-left,3)])
            right+=y-x
    if cuts:
        meta['sourceEnd']=round(meta['start']+right,2)
        meta['removedPauses']=kept
    else:meta.pop('sourceEnd',None)
    return round(meta['start']+left,2)


def edit(root,data,ff):
    import av
    with library.lock:
        p=clip(root,data['file'])
        busy.add(p.name)
    created=[]
    try:
        with av.open(str(p)) as stream: duration=stream.duration/1e6
        start,end,zoom,x,y=[float(data[k]) for k in ('start','end','zoom','x','y')]
        if not (0<=start<=end-1 and end<=duration+.15 and 1<=zoom<=2 and 0<=x<=1 and 0<=y<=1): raise ValueError
        end=min(end,duration)
        split=data.get('split')
        ranges=[(start,end)]
        if split is not None:
            if not start+1<=split<=end-1: raise ValueError
            ranges=[(start,split),(split,end)]
        with encode_slot:
            for a,b in ranges:
                dest=p.parent/(time.strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:6]+'.mp4')
                tmp=dest.with_suffix('.part.mp4')
                created.append(dest)
                with library.lock: library.pending_exports.add(dest.name)
                vf=f'crop=trunc(iw/{zoom}/2)*2:trunc(ih/{zoom}/2)*2:(iw-ow)*{x}:(ih-oh)*{y},scale=720:1280,setsar=1'
                ff('-ss',str(a),'-i',p,'-t',str(b-a),'-vf',vf,'-c:v','libx264','-preset','veryfast','-crf','19','-c:a','aac','-movflags','+faststart',tmp)
                import export_check
                export_check.verify(tmp,b-a)
                m=library.read_meta(p)
                for k in ('social','run','master','review','checks','highlight','momentSignature','feedback','skipReason','captionConfidence','reactionBonus','reactionPeaks','speakerTurns'): m.pop(k,None)
                excerpt=retime(p.with_suffix('.srt'),dest.with_suffix('.srt'),a,b)
                english=retime(p.with_suffix('.en.vtt'),dest.with_suffix('.en.vtt'),a,b)
                m.update(start=source_span(m,a,b),duration=round(b-a,2),
                         derivedFrom=p.name,edited=True,english=bool(english),excerpt=excerpt)
                m['captionGap']=captions.longest_gap(dest.with_suffix('.srt'),b-a)
                m['social']=suggest(m)
                dest.with_suffix('.json').write_text(json.dumps(m),'utf8')
            with library.lock:
                for dest in created: dest.with_suffix('.part.mp4').replace(dest)
                library.summary(p.parent)
        return [d.name for d in created]
    except Exception:
        for dest in created:
            for ext in ['.part.mp4','.srt','.en.vtt','.json','.mp4']:
                dest.with_suffix(ext).unlink(missing_ok=True)
        raise
    finally:
        with library.lock:
            busy.discard(p.name)
            for dest in created: library.pending_exports.discard(dest.name)
            library.invalidate()

def caption_data(root,data,ff):
    with library.lock:
        p=clip(root,data['file'])
        m=library.read_meta(p)
        wordfile=p.with_suffix('.words.json')
        master=p.with_suffix('.master.mp4')
        if wordfile.is_symlink() or master.is_symlink():raise PermissionError
        words=json.loads(wordfile.read_text('utf8')) if wordfile.exists() else []
        creator=m.get('creator',m.get('source'))
        if not creator:raise ValueError
        if 'terms' not in data:
            return dict(words=words,editable=bool(words and master.exists()),days=durable.retention(),terms=durable.prefs(creator))
        terms=data['terms']
        days=data['days']
        if type(days)!=int or not 0<=days<=90 or not isinstance(terms,dict) or len(terms)>100:raise ValueError
        if not all(isinstance(v,str) and 0<len(v)<=60 and v.isprintable() for pair in terms.items() for v in pair):raise ValueError
        if 'words' not in data:
            durable.db.set('terms:'+creator,terms)
            durable.db.set('days',days)
            return {}
        if not words or not master.exists():raise FileNotFoundError
        changes=data['words']
        if not isinstance(changes,list) or not 0<len(changes)<=500:raise ValueError
        if m.get('social',{}).get('status')=='Scheduled':raise PermissionError
        import av
        with av.open(str(p)) as stream:duration=stream.duration/1e6
        last=0
        timed=[]
        for a,b,text in changes:
            if not (last<=a<b<=duration+.15 and isinstance(text,str) and 0<len(text.strip())<=80 and text.isprintable()):raise ValueError
            timed.append((a,min(b,duration),text.strip()))
            last=a
        busy.add(p.name)
    import tempfile
    try:
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp,encode_slot:
            dest=Path(tmp)/p.name
            srt=dest.with_suffix('.srt')
            timed=durable.replace(timed,terms)
            groups=list(captions.groups(timed,0,duration))
            if not groups:raise ValueError
            def ts(seconds):
                n=round(seconds*1000)
                return f'{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}'
            blocks=[]
            for i,g in enumerate(groups):
                a=g[0][0]
                b=min(duration,groups[i+1][0][0] if i+1<len(groups) else duration,max(g[-1][1],a+.65))
                if b>a:blocks.append(f'{i+1}\n{ts(a)} --> {ts(b)}\n'+' '.join(w for _,_,w in g))
            srt.write_text('\n\n'.join(blocks)+'\n','utf8')
            margin=57 if m.get('layout')=='Full frame' else 32
            vf=f"subtitles={srt.relative_to(root.parent).as_posix()}:force_style='FontName=Arial,FontSize=13,Bold=1,Outline=1,MarginV={margin}'"
            ff('-i',master,'-i',p,'-map','0:v','-map','1:a','-vf',vf,'-c:v','libx264','-preset','veryfast','-crf','19','-c:a','copy','-movflags','+faststart',dest)
            import export_check
            export_check.verify(dest,duration)
            dest.with_suffix('.words.json').write_text(json.dumps(timed),'utf8')
            m.pop('highlight',None)
            m.pop('captionConfidence',None)
            m.update(excerpt=' '.join(w for _,_,w in timed[:12]),captionGap=captions.longest_gap(srt,duration))
            if m.get('social',{}).get('status')=='Suggested':m['social']=suggest(m)
            dest.with_suffix('.json').write_text(json.dumps(m),'utf8')
            with library.lock:
                undo=[]
                try:
                    for ext in ('.mp4','.words.json','.srt','.json'):
                        target=p.with_suffix(ext)
                        backup=dest.parent/('old'+ext)
                        if target.exists():target.rename(backup)
                        undo.append((target,backup))
                        dest.with_suffix(ext).replace(target)
                except Exception:
                    for target,backup in reversed(undo):
                        if backup.exists():backup.replace(target)
                    raise
                durable.db.set('terms:'+creator,terms)
                durable.db.set('days',days)
                library.invalidate()
        return {}
    finally:
        with library.lock:busy.discard(p.name)
