"""Local channel watchlist. Only public channel URLs and progress go to disk."""
import hashlib
import json
import re
import threading
import time
import uuid
import framing
from urllib.parse import urlsplit, unquote


def channel(value):
    if not isinstance(value, str) or len(value)>400:
        raise ValueError
    value=value.strip()
    u=urlsplit(value if '://' in value else 'https://'+value)
    if u.scheme!='https' or u.netloc.lower()!=u.hostname:
        raise ValueError
    host=u.hostname.removeprefix('www.')
    path=unquote(u.path.strip('/'))
    if host in ('youtube.com','m.youtube.com'):
        path=path.removesuffix('/live')
        if not re.fullmatch(r'(@[\w.-]+|channel/UC[\w-]{22}|(?:user|c)/[\w.-]+)',path):
            raise ValueError
        if path.startswith('@'): path=path.lower()
        return 'YouTube','https://www.youtube.com/'+path+'/live'
    path=path.lower()
    if path in ('videos','clips','directory','categories','search','settings','downloads','watch','browse'):
        raise ValueError
    if host=='kick.com' and re.fullmatch('[a-z0-9_-]{1,64}',path):
        return 'Kick','https://kick.com/'+path
    if host=='twitch.tv' and re.fullmatch('[a-z0-9_]{1,25}',path):
        return 'Twitch','https://www.twitch.tv/'+path
    raise ValueError


class Silent:
    def debug(self,*args): pass
    warning=error=debug


def probe(url):
    import yt_dlp
    opts=dict(logger=Silent(),quiet=True,noplaylist=True,playlistend=1,
              socket_timeout=12,retries=1,extractor_retries=1,js_runtimes={'node':{}},
              format='b[height<=1080]/bv[height<=1080]+ba/b')
    try:
        with yt_dlp.YoutubeDL(opts) as dl:
            return dl.extract_info(url,download=False)
    except yt_dlp.utils.DownloadError as exc:
        if re.search(r'not (?:currently )?live|offline|no live streams|will begin in|premieres in',str(exc),re.I):
            return None
        raise


class Watchlist:
    def __init__(self,path,jobs,launch):
        self.path,self.jobs,self.launch=path,jobs,launch
        self.rows=json.loads(path.read_text('utf8')) if path.exists() else {}
        self.lock=threading.RLock()
        self.active={}
        self.checking=set()
        self.due={}
        self.status={}

    def save(self):
        tmp=self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.rows),'utf8')
        tmp.replace(self.path)

    def snapshot(self):
        with self.lock:
            result=[]
            for key,row in self.rows.items():
                status,checked=self.status.get(key,('Waiting to check',None))
                if not row['enabled']: status='Paused'
                elif key in self.active: status='Live · clipping'
                elif key in self.checking: status='Checking…'
                result.append(dict(row,id=key,status=status,checked=checked))
            return result

    def edit(self,data):
        if not isinstance(data,dict): raise ValueError
        with self.lock:
            previous=self.rows.copy()
            action=data.get('action')
            layout=data.get('layout','auto')
            if layout not in framing.MODES: raise ValueError
            subtitles=data.get('subtitles',True)
            if type(subtitles) is not bool:raise ValueError
            if action=='add':
                platform,url=channel(data.get('url'))
                limit=data.get('limit')
                if limit is not None and (type(limit)!=int or not 1<=limit<=9007199254740991):
                    raise ValueError
                if any(r['url']==url for r in self.rows.values()): raise FileExistsError
                key=uuid.uuid4().hex
                self.rows[key]=dict(platform=platform,url=url,limit=limit,enabled=True,count=0,layout=layout,subtitles=subtitles)
            else:
                key=data['id']
                if key not in self.rows or action not in ('pause','resume','remove','layout','subtitles'): raise ValueError
                if action=='subtitles':
                    self.rows[key]=dict(self.rows[key],subtitles=subtitles)
                elif action=='layout':
                    self.rows[key]=dict(self.rows[key],layout=layout)
                elif action=='remove':
                    del self.rows[key]
                    self.status.pop(key,None)
                else:
                    self.rows[key]=dict(self.rows[key],enabled=action=='resume')
            try:
                self.save()
            except OSError:
                self.rows=previous
                raise
            if action=='layout' and key in self.active:
                self.active[key]['layout']=layout
            if action=='subtitles' and key in self.active:
                self.active[key]['subtitles']=subtitles
            if action not in ('add','layout','subtitles'):
                self.due.pop(key,None)
                if key in self.active and action!='resume':
                    self.active[key]['stop']=True

    def progress(self,j,stop=False):
        with self.lock:
            row=self.rows.get(j['watch'])
            if row and row.get('source')==j['source']:
                row['count']=j['count']
                if stop: row['skip']=True
                self.save()

    def finish(self,j):
        key=j['watch']
        with self.lock:
            self.active.pop(key,None)
            if key in self.rows:
                self.status[key]=('Checking again soon',time.time())
                self.due[key]=time.monotonic()+15

    def dispatch(self,key,row,info):
        if not info or not (info.get('live_status')=='is_live' or
                             (info.get('is_live') and not info.get('live_status'))):
            return 'Offline'
        if not info.get('id'): raise ValueError
        source=hashlib.sha256(f"{row['platform']}:{info['id']}".encode()).hexdigest()[:16]
        if source!=row.get('source'):
            row.update(source=source,count=0,skip=False)
            self.save()
        if row.get('skip'): return 'Stopped for this broadcast'
        if row['limit'] and row['count']>=row['limit']: return 'Clip limit reached'
        if any(not j.get('done') and (j.get('source')==source or j['url']==row['url'])
               for j in self.jobs.copy().values()):
            return 'Already recording'
        j=dict(url=row['url'],title=row['platform'],stage='Connecting to stream',live=True,subtitles=row.get('subtitles',True),layout=row.get('layout','auto'),
               limit=row['limit'],count=row['count'],watch=key,source=source,run_id=uuid.uuid4().hex)
        self.active[key]=self.jobs[j['run_id']]=j
        try:
            self.launch(j,info)
        except Exception:
            self.active.pop(key)
            self.jobs.pop(j['run_id'])
            raise
        return 'Live'

    def check(self,key,row):
        status='Could not check · retrying'
        try:
            info=probe(row['url'])
            with self.lock:
                if self.rows.get(key) is row and row['enabled'] and key not in self.active:
                    status=self.dispatch(key,row,info)
        except Exception as exc:
            print('Channel check:',type(exc).__name__,flush=True)
        finally:
            with self.lock:
                self.checking.discard(key)
                if self.rows.get(key) is row:
                    self.status[key]=(status,time.time())
                    self.due[key]=time.monotonic()+60

    def run(self):
        while True:
            with self.lock:
                for key,row in self.rows.items():
                    if len(self.checking)>=4: break
                    if (row['enabled'] and key not in self.active and key not in self.checking
                            and time.monotonic()>=self.due.get(key,0)):
                        self.checking.add(key)
                        threading.Thread(target=self.check,args=(key,row),daemon=True).start()
            time.sleep(1)
