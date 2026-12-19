import app,unittest,gaming_speech as gaming

class GamingSpeech(unittest.TestCase):
    def test_title(self):
        self.assertTrue(gaming.GAMES.search('ESPORTS | LCQ'))
        self.assertFalse(gaming.GAMES.search('A podcast on creativity'))

    def test_join(self):
        en=[(0,.4,'Round'),(.5,.9,'what'),(1,1.3,'is'),(1.5,1.9,'clutch')]
        hi=[(.5,.9,'kya'),(1,1.3,'hai'),(1.4,2,'clutch')]
        joined=gaming.combine(en,hi)
        self.assertEqual([t for _,_,t in joined],['Round','kya','hai','clutch'])
        self.assertTrue(all(a<=b for a,b,_ in joined))

    def test_english_only(self):
        en=[(0,1,'Headshot!')]
        self.assertEqual(gaming.combine(en,[(0,.1,'bhai')]),en)
        self.assertEqual(gaming.combine(en,[(0,.1,'kya'),(.1,.2,'hai')]),en)

    def test_long_word(self):
        en=[(0,1,'Round')]
        self.assertEqual(gaming.combine(en,[(0,4,'kya'),(4,5,'hai')]),en)
