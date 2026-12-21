import unittest
from unittest.mock import patch
import app, moment_quality as mq, personalization,signals


def timed(text):
    return [(i,i+.8,w) for i,w in enumerate(text.split())]


class Moments(unittest.TestCase):
    def test_setup(self):
        words=timed('Earlier. Why did that happen? Because the timing changed.')
        self.assertEqual(mq.include_setup(words,5),1)
        self.assertEqual(mq.include_setup(timed('A very long irrelevant sentence goes on and on forever? Yes.'),10),10)

    def test_narrative(self):
        strong=mq.assess(timed('How did this happen? Because we finally won the clutch!'),10,.7,.9,90)
        weak=mq.assess(timed('and we really had to go out there because'),10)
        self.assertGreater(strong['score'],weak['score'])
        self.assertIn('payoff',strong['traits'])
        self.assertIn('gaming',strong['traits'])
        self.assertNotIn('ending',weak['traits'])
        self.assertEqual(sum(mq.WEIGHTS.values()),100)
        self.assertIsNone(weak['parts']['Audience'])
        self.assertIsNone(mq.assess([],10)['score'])

    def test_duplicate(self):
        phrase='a question about the last game and how we changed our strategy to win the next round'
        sig=mq.fingerprint(phrase)
        self.assertTrue(mq.duplicate(mq.fingerprint(phrase.upper()+'!'),[sig]))
        self.assertFalse(mq.duplicate(mq.fingerprint(' '.join(reversed(phrase.split()))),[sig]))
        self.assertFalse(mq.duplicate([], [sig]))

    def test_categories_and_feedback(self):
        for kind,text in [('humor','what a joke'),('debate','I disagree'),('insight','the secret is'),('gaming','a squad wipe')]:
            words=timed(text)
            self.assertEqual(mq.category(words),kind)
            self.assertGreater(personalization.bonus(dict(focus=kind),words,5),
                               personalization.bonus(dict(focus='balanced'),words,5))

    def test_audience(self):
        with patch.object(signals.active,'counts',None,create=True):
            self.assertIsNone(signals.audience(1,10,[]))
            self.assertEqual(signals.audience(1,10,[dict(start_time=5,end_time=6,value=.9)]),.9)

    def test_scope(self):
        sig=mq.fingerprint(' '.join('word'+str(i) for i in range(25)))
        rows={str(i):dict(source=source,profileKey=key,momentSignature=sig) for i,(source,key) in
              enumerate([('old','kick.com/demo'),('new','kick.com/demo'),('other','twitch.tv/demo')])}
        job=dict(source='new')
        with patch.object(app.library,'snapshot',return_value={'clips':rows}):
            app.apply_preferences('https://kick.com/demo',dict(channel_id='demo'),job)
        self.assertEqual(job['_prior'],[sig])
