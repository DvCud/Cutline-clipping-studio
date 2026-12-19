"""Queue links locally or show a compact live summary. No third-party API."""
import argparse
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

BASE='http://127.0.0.1:8741'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('links',nargs='*')
    parser.add_argument('-n','--limit',type=int)
    args=parser.parse_args()
    if args.limit is not None and args.limit<1: parser.error('Use a positive clip count.')
    try:
        if not args.links:
            with urlopen(BASE+'/state',timeout=5) as response:
                data=json.load(response)
            print(len(data['clips']),'clips in library')
            for key,j in list(data['jobs'].items())[-8:]:
                print(key[:10],j['stage'],j['count'],'saved')
            return
        for link in args.links:
            payload=json.dumps(dict(url=link,limit=args.limit)).encode()
            request=Request(BASE+'/start',payload,headers={'Origin':BASE,'Content-Type':'application/json'})
            with urlopen(request,timeout=5):
                print('Queued',args.limit or 'all','clips')
    except HTTPError as exc:
        parser.error(f'Dashboard returned {exc.code}. Check the link and clip count. Earlier links may already be queued.')
    except URLError:
        parser.error('Start Cutline first. Check dashboard before retrying.')

if __name__=='__main__': main()
