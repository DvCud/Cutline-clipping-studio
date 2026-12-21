"""Durable queue and private local per-creator preferences."""
import contextlib, hashlib, json, re, shutil, sqlite3, threading, time
from pathlib import Path
from urllib.parse import urlsplit,parse_qs

lock=threading.RLock()
db=None
reserve=1024**3
capacity=threading.BoundedSemaphore(2)
encoder=threading.BoundedSemaphore(1)

def space(path):
    if shutil.disk_usage(path).free<reserve:
        raise OSError('Free at least 1 GiB')

def identity(url):
    u=urlsplit(url)
    host=u.hostname.lower().removeprefix('www.')
    path=u.path.strip('/')
    if host in ('youtube.com','m.youtube.com','youtu.be'):
        vid=parse_qs(u.query).get('v',[''])[0]
        if host=='youtu.be' or path.startswith(('shorts/','live/')): vid=path.split('/')[-1]
        if vid: return 'youtube:'+vid
    return host+'/'+path.removesuffix('/live').lower()

def key(j):
    return (identity(j['url']),j.get('layout','auto'),j.get('limit'),j.get('subtitles',True))

class Queue:
    def __init__(self,path):
        path.parent.mkdir(exist_ok=True,parents=True)
        self.path=path
        with self.connect() as c:
            c.execute('pragma journal_mode=WAL')
            c.execute('create table if not exists jobs(id text primary key, data text)')
            c.execute('create table if not exists exports(job text, slot text, name text, primary key(job,slot))')
            c.execute('create table if not exists settings(id text primary key,data text)')
            c.execute('create table if not exists sections(job text, start integer, data text, primary key(job,start))')

    @contextlib.contextmanager
    def connect(self):
        with contextlib.closing(sqlite3.connect(self.path,timeout=10)) as c, c:
            yield c

    def save(self,j):
        if not j.get('run_id'):return
        data={k:j[k] for k in ('run_id','url','title','layout','limit','subtitles','multiVoice','source','count','watch','kind','creator','baseCount','live','renderSeconds','liveOffset','nextPiece','started','stop','broadcast','lastCut','signatures','rerun') if k in j}
        with self.connect() as c:c.execute('insert or replace into jobs values(?,?)',(j['run_id'],json.dumps(data)))

    def recover(self):
        with self.connect() as c:
            return [dict(json.loads(row[0]),stage='Recovering',recovering=True) for row in c.execute('select data from jobs order by rowid')]

    def finish(self,j):
        with self.connect() as c:
            for table,col in [('jobs','id'),('exports','job'),('sections','job')]:
                c.execute('delete from '+table+' where '+col+'=?',(j['run_id'],))

    def section(self,j,start,batch=None):
        with self.connect() as c:
            if batch is None:
                row=c.execute('select data from sections where job=? and start=?',(j['run_id'],start)).fetchone()
                return json.loads(row[0]) if row else None
            c.execute('insert or replace into sections values(?,?,?)',(j['run_id'],start,json.dumps(batch)))

    def slot(self,j,slot,name):
        with self.connect() as c:
            c.execute('insert or ignore into exports values(?,?,?)',(j['run_id'],slot,name))
            return c.execute('select name from exports where job=? and slot=?',(j['run_id'],slot)).fetchone()[0]

    def get(self,key,default):
        with self.connect() as c:
            row=c.execute('select data from settings where id=?',(key,)).fetchone()
            return json.loads(row[0]) if row else default

    def set(self,key,value):
        with self.connect() as c:c.execute('insert or replace into settings values(?,?)',(key,json.dumps(value)))

def active(j):
    return db is not None and bool(j.get('run_id'))

def save(j):
    if active(j):db.save(j)

def prefs(creator):
    return db.get('terms:'+creator,{}) if db and creator else {}

def replace(words,terms):
    if not terms:return words
    def fix(text):
        for term,value in terms.items():
            text=re.sub(r'(?<!\w)'+re.escape(term)+r'(?!\w)',lambda _:value,text,flags=re.I)
        return text
    # Prefer longest matching creator phrases, preserving their combined timing.
    multi=sorted(((term.split(),v) for term,v in terms.items() if len(term.split())>1),key=lambda p:-len(p[0]))
    result=[]
    i=0
    while i<len(words):
        s,e,t=words[i]
        for term,value in multi:
            group=words[i:i+len(term)]
            if [w.strip('.,!?').casefold() for _,_,w in group]==[w.casefold() for w in term]:
                t=value+re.search(r'[.,!?]*$',group[-1][2])[0]
                e=group[-1][1]
                i+=len(term)-1
                break
        else:t=fix(t)
        result.append((s,e,t))
        i+=1
    return result

def retention():
    return db.get('days',7) if db else 0

def cleanup(root):
    import library,studio
    age=retention()*86400
    with library.lock:
        for path in root.glob('*/*.master.mp4'):
            name=path.name.replace('.master.mp4','.mp4')
            if (library.NAME.fullmatch(name) and library.FOLDER.fullmatch(path.parent.name)
                and path.resolve()==path and name not in studio.busy and name not in library.pending_exports and path.stat().st_mtime<time.time()-age):
                path.unlink(missing_ok=True)

def signature(words):
    return sorted({hashlib.sha256(t.lower().strip('.,!?').encode()).hexdigest()[:12]
                   for _,_,t in words if len(t)>=4})

def duplicate(words,prior):
    terms=set(signature(words))
    return len(terms)>=6 and any(len(terms&set(old))/len(terms|set(old))>.82 for old in prior)
def join_tail(folder,prev,piece,seconds,ff,prefix=""):
    # Stream-copy the previous GOPs and new section without another video encode.
    tail=folder/(prefix+'tail.mkv')
    merged=folder/(prefix+'joined.mkv')
    import av
    try:
        ff('-sseof',str(-seconds),'-i',prev,'-c','copy','-avoid_negative_ts','make_zero',tail)
        with av.open(str(tail)) as v:lead=v.duration/1000000
        if not 0<lead<=seconds+5:return piece,0
        manifest=folder/(prefix+'parts.txt')
        manifest.write_text("file '"+tail.name+"'\nfile '"+piece.name+"'\n",'ascii')
        ff('-f','concat','-safe','1','-i',manifest,'-c','copy',merged)
        return merged,lead
    except (OSError,RuntimeError,ValueError,TypeError):return piece,0
