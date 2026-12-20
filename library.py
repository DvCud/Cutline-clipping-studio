"""Disk library for Cutline exports. Keep browser media URLs independent of folder names."""
import personalization
import hashlib
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

NAME = re.compile(r'\d{8}-\d{6}-[a-f0-9]{6}\.mp4')
FOLDER = re.compile(r'\d{4}-\d\d-\d\d .+ \[[a-f0-9]{6,32}\]')

def source_id(info, fallback):
    platform=info.get('extractor_key') or info.get('extractor')
    key=info.get('id')
    if not platform or not key:
        return fallback
    # Channel URLs can cover multiple different broadcasts.
    if info.get('is_live') and 'youtube' not in platform.lower():
        if not info.get('release_timestamp'):
            return fallback
        key=f"{key}-{info['release_timestamp']}"
    return hashlib.sha256(f'{platform}:{key}'.encode()).hexdigest()[:16]

def folder_for(root,source,title,when):
    if not re.fullmatch('[a-f0-9]{6,32}',source):
        source=hashlib.sha256(source.encode()).hexdigest()[:16]
    for p in root.iterdir():
        if p.name.endswith(f'[{source}]') and FOLDER.fullmatch(p.name) and p.is_dir():
            return p
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', title)
    name=' '.join(name.split())[:72].strip(' .') or 'Stream'
    folder=root/f'{when:%Y-%m-%d %H-%M-%S} - {name} [{source}]'
    folder.mkdir(exist_ok=True)
    return folder

def read_meta(p):
    try:
        return json.loads(p.with_suffix('.json').read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):
        return {}

def files(root):
    for folder in root.iterdir():
        if FOLDER.fullmatch(folder.name) and folder.is_dir() and not folder.is_symlink():
            for p in folder.glob('*.mp4'):
                if NAME.fullmatch(p.name):
                    yield p

def lookup(root,name):
    if (root/name).is_file():
        return root/name
    return next((p for p in root.glob('*/'+name) if FOLDER.fullmatch(p.parent.name)
                 and not p.parent.is_symlink()),root/name)

def clock(seconds):
    h,rest=divmod(int(seconds),3600)
    return f'{h:02}:{rest//60:02}:{rest%60:02}'

lock=threading.RLock()
pending_exports=set()
_cache=None
_expires=0
_root=None

def invalidate():
    global _expires
    with lock: _expires=0

def snapshot(root,revision=None):
    """Notify dashboard clients only on changes. Recheck external edits periodically."""
    global _cache,_expires,_root
    with lock:
        if root!=_root or _cache is None or time.monotonic()>=_expires:
            clips={}
            for p in sorted(files(root),key=lambda p:p.name,reverse=True):
                if p.name in pending_exports: continue
                meta=read_meta(p)
                meta.setdefault('source',p.parent.name.rsplit('[',1)[1][:-1])
                meta.setdefault('title','Earlier clip')
                meta['folder']=p.parent.name
                personalization.enrich(p,meta)
                clips[p.name]=meta
            payload=dict(clips=clips,trash=deleted(root))
            payload['revision']=hashlib.sha256(json.dumps(payload).encode()).hexdigest()[:24]
            _cache,_root,_expires=payload,root,time.monotonic()+10
        if revision==_cache['revision']: return dict(revision=revision)
        return _cache

def deleted(root):
    trash=root/'Trash'
    if not trash.is_dir() or trash.resolve()!=root.resolve()/'Trash': return {}
    return {p.name:p.parent.name for p in sorted(files(trash),reverse=True)}

def purge_clip(root,name):
    """Remove one Trash bundle. Never follow links or search the live library."""
    if not isinstance(name,str) or not NAME.fullmatch(name): raise ValueError
    with lock:
        trash=root.resolve()/'Trash'
        if trash.resolve()!=trash or name in pending_exports: raise PermissionError
        matches=[p for p in files(trash) if p.name==name]
        if not matches: raise FileNotFoundError
        if len(matches)!=1: raise FileExistsError
        clip=matches[0]
        if clip.parent.resolve()!=clip.parent: raise PermissionError
        parts=[clip.with_suffix(ext) for ext in ('.srt','.en.vtt','.words.json','.master.mp4','.json','.mp4')]
        for part in parts:
            if part.is_symlink() or (part.exists() and not part.is_file()): raise PermissionError
        # Stage all files first so a locked video cannot cost the user its subtitles.
        import tempfile
        stage=Path(tempfile.mkdtemp(dir=clip.parent))
        try:
            for part in parts:
                if part.exists(): part.rename(stage/part.name)
            for part in parts: (stage/part.name).unlink(missing_ok=True)
        finally:
            invalidate()
            for part in parts:
                if (stage/part.name).exists(): (stage/part.name).rename(part)
            stage.rmdir()
        try: clip.parent.rmdir()
        except OSError: pass  # Other clips or unrelated files remain.

def move_clip(root,name,restore=False,matches=None,dirty=None):
    if not NAME.fullmatch(name): raise ValueError
    with lock:
        if name in pending_exports: raise PermissionError
        root=root.resolve()
        trash=root/'Trash'
        if trash.resolve()!=trash: raise PermissionError
        src,dst=(trash,root) if restore else (root,trash)
        if not src.is_dir(): raise FileNotFoundError
        if matches is None:matches=[p for p in files(src) if p.name==name]
        if not matches: raise FileNotFoundError
        if len(matches)!=1: raise FileExistsError
        p=matches[0]
        target=dst/p.parent.name
        if p.parent.resolve()!=p.parent or target.resolve()!=target: raise PermissionError
        target.mkdir(parents=True,exist_ok=True)
        parts=[p.with_suffix(ext) for ext in ('.mp4','.json','.srt','.en.vtt','.master.mp4','.words.json')]
        for part in parts:
            out=target/part.name
            if out.exists() or out.is_symlink(): raise FileExistsError
            if part.is_symlink() or (part.exists() and not part.is_file()): raise PermissionError
        moved=[]
        try:
            for part in parts:
                if part.exists():
                    part.rename(target/part.name)
                    moved.append(part)
            if dirty is None:summary(target if restore else p.parent)
            else:dirty.add(target if restore else p.parent)
        except Exception:
            for part in reversed(moved): (target/part.name).rename(part)
            raise

def summary(folder):
    with lock:
        invalidate()
        _summary(folder)

def _summary(folder):
    rows=[]
    for p in folder.glob('*.mp4'):
        if not NAME.fullmatch(p.name): continue
        m=read_meta(p)
        start=m.get('start')
        duration=m.get('duration')
        span='Offset unknown' if start is None else clock(start)+' - '+clock(m.get('sourceEnd',start+(duration or 0)))
        saved=datetime.strptime(p.name[:15],'%Y%m%d-%H%M%S')
        rows.append((start or 0,f"{span}  |  {duration or '?'}s  |  {saved:%Y-%m-%d %H:%M:%S}  |  {p.name}"))
    text=[folder.name,f'Total clips: {len(rows)}','',
          'Source time (live: from capture start)  |  Duration  |  Export started (local)  |  File']
    text.extend(line for _,line in sorted(rows))
    dest=folder/'Clip index.txt'
    temp=dest.with_suffix('.tmp')
    temp.write_text('\n'.join(text)+'\n',encoding='utf-8-sig')
    temp.replace(dest)

def migrate(root):
    for p in list(root.glob('*.mp4')):
        if not NAME.fullmatch(p.name): continue
        m=read_meta(p)
        when=datetime.strptime(p.name[:15],'%Y%m%d-%H%M%S')
        source=m.get('source') or p.stem[-6:]
        folder=folder_for(root,source,m.get('title','Earlier clip'),when)
        parts=[p.with_suffix(ext) for ext in ('.srt','.en.vtt','.words.json','.master.mp4','.json','.mp4')]
        if any((folder/f.name).exists() for f in parts): continue
        for f in parts:
            if f.exists(): f.rename(folder/f.name)
        summary(folder)

def batch(root,names,restore,busy):
    if not isinstance(names,list) or not 1<=len(names)<=300 or any(not isinstance(n,str) or not NAME.fullmatch(n) for n in names):
        raise ValueError
    with lock:
        src=root.resolve()/ 'Trash' if restore else root.resolve()
        if src.resolve()!=src:raise PermissionError
        matches={n:[] for n in names}
        if src.exists():
            for p in files(src):
                if p.name in matches:matches[p.name].append(p)
        moved,failed,dirty=[],{},set()
        for name,paths in matches.items():
            try:
                if name in busy:raise PermissionError
                if not restore and len(paths)==1 and read_meta(paths[0]).get('social',{}).get('status')=='Scheduled':
                    failed[name]='Cancel its schedule first'
                    continue
                move_clip(root,name,restore,paths,dirty)
                moved.append(name)
            except FileNotFoundError:failed[name]='Missing clip'
            except FileExistsError:failed[name]='Conflicting filename'
            except OSError:failed[name]='Busy or locked'
        stale=False
        for folder in dirty:
            try:summary(folder)
            except OSError:stale=True
        invalidate()
        return dict(moved=moved,failed=failed,indexPending=stale)
