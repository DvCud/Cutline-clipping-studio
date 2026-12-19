"""Local, append-only diagnostics. No source URLs, transcripts or credentials."""
from contextvars import ContextVar
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from threading import Lock
from time import monotonic
import json
import sys

ROOT=Path(__file__).resolve().parent/'workflow-logs'
current=ContextVar('cutline_job',default=None)
lock=Lock()

def event(step,kind='fixed',*,job=None,**details):
    job=current.get() if job is None else job
    if not job or not job.get('run_id'): return
    now=datetime.now(timezone.utc)
    row=dict(utc=now.isoformat(timespec='milliseconds'),run=job['run_id'],step=step,
             kind=kind,source=job.get('source'),saved=job['count'],**details)
    try:
        with lock:
            ROOT.mkdir(exist_ok=True)
            with (ROOT/f'{now:%Y-%m}.jsonl').open('a',encoding='utf8') as f:
                f.write(json.dumps(row,separators=(',',':'))+'\n')
    except OSError:
        job['log_warning']='Workflow log unavailable'
        print('Cutline could not write workflow history.',file=sys.stderr)

@contextmanager
def run(job):
    token=current.set(job)
    start=monotonic()
    event('started',limit=job.get('limit'))
    try:
        yield
    finally:
        event('ended',seconds=round(monotonic()-start,3),status=job.get('stage'),
              scanned=round(job.get('scanned',0),2),warning=bool(job.get('note')))
        current.reset(token)

@contextmanager
def step(name,kind='fixed'):
    if current.get() is None:
        yield
        return
    start=monotonic()
    event(name,kind,state='start')
    try:
        yield
    except Exception as exc:
        event(name,kind,state='error',error=type(exc).__name__,seconds=round(monotonic()-start,3))
        raise
    else:
        event(name,kind,state='ok',seconds=round(monotonic()-start,3))

def trace(name,kind='fixed'):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            with step(name,kind):
                return fn(*args,**kwargs)
        return wrapped
    return decorate

def report(prefix=''):
    # Read only the tail for routine status. Older runs can be queried by ID.
    for p in sorted(ROOT.glob('*.jsonl'),reverse=True):
        with p.open('rb') as f:
            if not prefix: f.seek(max(0,p.stat().st_size-65536))
            rows=[]
            for line in f:
                try: row=json.loads(line)
                except (ValueError,UnicodeError): continue
                if row['run'].startswith(prefix): rows.append(row)
            if rows:
                selected=prefix or rows[-1]['run']
                for row in [r for r in rows if r['run'].startswith(selected)][-12:]:
                    print(row['utc'],row['run'][:10],row['kind'],row['step'],
                          row.get('status',row.get('state','')),row.get('error',''),
                          row.get('file',''),str(row.get('seconds','-'))+'s',row['saved'],'saved')
                return
    print('No matching dashboard history yet.')

if __name__=='__main__':
    report(sys.argv[1] if len(sys.argv)>1 else '')
