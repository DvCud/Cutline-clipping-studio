import app, postiz_link
from getpass import getpass

def connect():
    print('Connect Postiz to automatically upload future clips as drafts.')
    print('Your key is stored locally in postiz.json. Keep that file private.')
    url=input('Press Enter for Postiz Cloud or enter your self-hosted public API URL: ').strip().rstrip('/') or 'https://api.postiz.com/public/v1'
    key=getpass('Postiz API key: ').strip()
    channels=postiz_link.channels(url,key)
    for i,c in enumerate(channels,1):
        print(i,c['name'],c['identifier'])
    if not channels:
        print('Connect a social channel inside Postiz first.')
        return
    index=int(input('Channel number: '))
    if not 1<=index<=len(channels): return
    channel=channels[index-1]
    provider=channel['identifier']
    try: settings=postiz_link.settings(provider)
    except ValueError:
        settings={'__type':provider}
        settings.update(app.json.loads(input('Enter the provider settings as JSON from the Postiz documentation: ')))
    automatic=input("Send new highlights to Postiz as drafts automatically? [y/N] ").strip().lower()=="y"
    app.config.write_text(app.json.dumps(dict(automatic=automatic,url=url,key=key,channel=channel['id'],settings=settings)),encoding='utf8')
    print('Connected. Use the dashboard to manage drafts.')

if __name__=='__main__':
    try: connect()
    except Exception as e: print('Could not connect. Check your key and channel.',type(e).__name__)
