"""Local creator preferences and explainable caption-based highlight estimates."""
import re
from collections import Counter
from functools import lru_cache
from urllib.parse import urlsplit

DEFAULT = dict(layout='auto', language='auto', seconds=36, focus='balanced', learn=True)
OPTIONS = dict(layout=('auto','speaker','full','tl','tr','bl','br'),
               language=('auto','hi','en','prime'), seconds=(24,36,42),
               focus=('balanced','reaction','question','story','gaming','humor','insight','debate'), learn=(True,False))
VOTES = {'keep':1, 'skip':-1, 'favorite':2}


def scope(url, creator):
    host = (urlsplit(url).hostname or '').lower()
    platform = next((p for p in ('youtube.com','kick.com','twitch.tv')
                     if host == p or host.endswith('.'+p)), host)
    if platform == 'youtu.be':
        platform = 'youtube.com'
    return creator if creator.startswith(platform+'/') else platform + '/' + creator


def key(meta):
    return meta.get('profileKey') or 'source/'+meta['source']


def estimate(text, seconds, gap=0, partial=False):
    words = text.lower().split()
    if not words or not seconds:
        return dict(score=None, traits=[], reasons=['No captions to assess'])
    opening = ' '.join(words[:12])
    traits, reasons = [], []
    points = 30
    def add(trait, reason, amount):
        nonlocal points
        traits.append(trait)
        reasons.append(reason)
        points += amount
    if '?' in opening or re.search(r'\b(why|how|what|kya|kaise|kyun|kyu)\b',opening):
        add('question','Opening question',12)
    if '!' in text or re.search(r'\b(wow|omg|clutch|insane|arey|arre|bapre|crazy|no way)\b',text,re.I):
        add('reaction','Reaction',12)
    if re.search(r'\b(but|then|because|finally|lekin|phir|fir|kyunki|isliye)\b',text,re.I):
        add('story','Story turn',10)
    traits.append('short' if seconds < 30 else 'longer')
    if partial:
        reasons.append('Opening excerpt only')
        points = None
    else:
        if len(words)/seconds >= 1.2:
            add('speech','Steady speech',15)
        if gap is not None and gap < 5:
            add('coverage','No long caption gaps',10)
        if text.rstrip().endswith(('.','!','?','।')) and not text.rstrip().endswith('...'):
            add('ending','Punctuated ending',11)
        if re.search(r'\b(won|win|jeet|finally|result|solved|ho gaya|khatam)\b',' '.join(words[-15:])):
            add('payoff','Outcome mentioned',10)
        if len(words)>10 and len(set(words))/len(words)<.26:
            points -= 20
            reasons.append('Repeated words')
    return dict(score=points,traits=traits,reasons=reasons or ['Limited speech cues'])


@lru_cache(maxsize=2048)
def _from_srt(path, modified, seconds, gap):
    content = path.read_text('utf-8-sig')
    text = ' '.join(line for block in re.split(r'\n\s*\n',content)
                    for line in block.strip().splitlines()[2:])
    return estimate(text,seconds,gap)


def enrich(path, meta):
    if 'highlight' in meta:
        return
    srt = path.with_suffix('.srt')
    try:
        if not srt.is_symlink() and srt.is_file() and srt.stat().st_size < 256000:
            meta['highlight'] = _from_srt(srt,srt.stat().st_mtime_ns,
                                          meta.get('duration'),meta.get('captionGap'))
            return
    except (OSError,UnicodeError):
        pass
    meta['highlight'] = describe(meta)


def describe(meta):
    return meta.get('highlight') or estimate(meta.get('excerpt') or '',meta.get('duration'),partial=True)


def for_job(db, catalog, identity, source):
    # Legacy exports have no platform. Only reuse them for this exact source.
    legacy = 'source/'+source
    if not any(key(m)==legacy for m in catalog.values()):
        return profile(db,catalog,identity)
    fallback = legacy if db and not db.get('creator:'+identity,{}) else identity
    return profile(db,catalog,identity,legacy,fallback)


# Technical skips should not teach the ranker to avoid the subject.
SKIP_TARGETS={'captions':(), 'speaker':(), 'layout':(),
              'ending':('ending','payoff'), 'slow':('speech','coverage'),
              'long':('short',)}


def profile(db, catalog, identity, legacy=None, settings_key=None):
    prefs = {**DEFAULT, **db.get('creator:'+(settings_key or identity),{})} if db else DEFAULT.copy()
    votes, weights = Counter(), Counter()
    for meta in catalog.values():
        vote = meta.get('feedback')
        if vote not in VOTES or key(meta) not in (identity,legacy):
            continue
        votes[vote] += 1
        reason=meta.get('skipReason')
        if vote=='skip' and reason in SKIP_TARGETS:
            weights.update('prefer_'+t for t in SKIP_TARGETS[reason])
            continue
        for trait in describe(meta)['traits']:
            weights[trait] += VOTES[vote]
    # Shrink sparse evidence and bound the effect of repeated similar votes.
    learned = {k:round(v/(3+abs(v)),3) for k,v in weights.items() if v}
    return dict(**prefs, votes=dict(votes), weights=learned if prefs['learn'] else {})


def bonus(prefs, lines, seconds, assessment=None):
    if not prefs or not lines:
        return 0
    gap = max((y[0]-x[1] for x,y in zip(lines,lines[1:])),default=0)
    import moment_quality
    h = assessment or moment_quality.assess(lines,seconds)
    traits = h['traits']
    learned = sum(prefs.get('weights',{}).get(t,0) *
                  (1 if t in ('reaction','question','story','payoff','gaming','humor','insight','debate') else .15)
                  for t in traits)
    learned+=sum(prefs.get('weights',{}).get('prefer_'+t,0)*.75
                 for t in ('short','ending','coverage','speech') if t in traits)
    focus = .85 if prefs.get('focus') in traits else 0
    return focus + max(-.8,min(.8,learned*.48)) + ((h['score'] or 0)-55)/110


def update(root, data, feedback):
    import durable, library, studio
    with library.lock:
        p = studio.clip(root,data['file'])
        meta = library.read_meta(p)
        meta.setdefault('source',p.parent.name.rsplit('[',1)[1][:-1])
        identity = key(meta)
        if feedback:
            vote = data['vote']
            reason=data.get('reason','')
            if reason and (vote!='skip' or reason not in SKIP_TARGETS):raise ValueError
            if reason:meta['skipReason']=reason
            else:meta.pop('skipReason',None)
            if vote == '':
                meta.pop('feedback',None)
            elif vote in VOTES:
                meta['feedback'] = vote
            else:
                raise ValueError
            studio.write(p,meta)
            return dict(vote=vote)
        if 'settings' in data:
            settings = data['settings']
            if not isinstance(settings,dict) or settings.keys()!=DEFAULT.keys():
                raise ValueError
            for k,v in settings.items():
                if type(v) is not type(DEFAULT[k]) or v not in OPTIONS[k]:
                    raise ValueError
            durable.db.set('creator:'+identity,settings)
        catalog = library.snapshot(root)['clips']
        return dict(identity=identity, legacy=not meta.get('profileKey'),**profile(durable.db,catalog,identity))
