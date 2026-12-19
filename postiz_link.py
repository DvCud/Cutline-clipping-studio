"""Postiz connection checks never upload files or return credentials to the UI."""
import json
import threading
import requests
from urllib.parse import urlsplit

CLOUD='https://api.postiz.com/public/v1'
lock=threading.Lock()

def channels(url,key):
    u=urlsplit(url)
    if u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','::1')):
        raise ValueError('Use HTTPS or localhost')
    if not key or u.username or u.password or u.query or u.fragment: raise ValueError
    r=requests.get(url+'/integrations',headers={'Authorization':key},timeout=12,allow_redirects=False)
    if r.status_code in (401,403): raise PermissionError
    if r.status_code!=200: raise ConnectionError
    return [dict(id=c['id'],name=c['name'],identifier=c['identifier']) for c in r.json() if not c.get('disabled')]

def settings(provider):
    data={'__type':provider}
    if provider=='youtube': data.update(title='Stream highlight',type='private')
    elif provider.startswith('instagram'): data.update(post_type='post')
    elif provider=='x': data.update(who_can_reply_post='everyone')
    elif provider not in ('facebook','threads','linkedin','linkedin-page','bluesky','mastodon'): raise ValueError
    return data

def setup(path,payload):
    with lock:
        if path.exists():
            c=json.loads(path.read_text('utf-8-sig'))
            rows=channels(c.get('url',CLOUD),c['key'])
            channel=next((r for r in rows if r['id']==c['channel']),None)
            if not channel: raise LookupError
            return dict(connected=channel['name'],automatic=c.get('automatic',True))
        key=payload['key'].strip()
        rows=channels(CLOUD,key)
        if not payload.get('channel'): return dict(channels=rows)
        channel=next((r for r in rows if r['id']==payload['channel']),None)
        if not channel: raise LookupError
        config=dict(url=CLOUD,key=key,channel=channel['id'],automatic=False,settings=settings(channel['identifier']))
        with path.open('x',encoding='utf8') as f: json.dump(config,f)
        return dict(connected=channel['name'],automatic=False)
