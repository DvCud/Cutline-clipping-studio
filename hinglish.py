"""Convert Hindi transcript tokens to informal Latin spelling, preserving English."""
import re
import unicodedata

COMMON = dict(pair.split(':') for pair in """
उनका:unka उनकी:unki उनके:unke उसका:uska उसकी:uski लिया:liya दिया:diya समझा:samjha समझे:samjhe
देना:dena लेना:lena करना:karna बताना:batana फालतू:faltu फालतु:faltu भाइ:bhai भैया:bhaiya
रिकोर्ड:record रिकॉर्ड:record रिकार्ड:record नंबर:number नम्बर:number थर्ड:third फर्स्ट:first सेकंड:second फोर्थ:fourth
पोजिशन:position पोज़िशन:position स्पैम:spam बैन:ban मॉड:mod स्ट्रीम:stream क्लिप:clip
का:ka की:ki के:ke था:tha थी:thi थे:the ना:na तो:to जो:jo इस:is उस:us
मेरा:mera मेरी:meri हमारे:hamare हमारा:hamara अपना:apna अपने:apne
आ:aa जा:ja खा:kha देखा:dekha पता:pata बड़ा:bada थोड़ा:thoda
अपन:apan आपन:aapan मिलते:milte निकलता:nikalta जाएंगे:jayenge जाएँगे:jayenge रात:raat सीधा:seedha होगा:hoga वाला:wala वाले:wale जाता:jata
अरे:arey बता:bata बताओ:batao कितना:kitna
मैं:main में:mein मैंने:maine हूं:hoon हूँ:hoon है:hai हैं:hain हाँ:haan हां:haan
नहीं:nahi नही:nahi यहाँ:yahan यहां:yahan वहाँ:wahan वहां:wahan कहाँ:kahan कहां:kahan
क्या:kya क्यों:kyun क्योंकि:kyunki कैसे:kaise कौन:kaun कुछ:kuch बहुत:bahut और:aur
ये:ye वो:woh यह:yeh वह:woh एक:ek ऐसे:aise ऐसा:aisa सही:sahi अभी:abhi भी:bhi
भाई:bhai यार:yaar हो:ho गया:gaya गई:gayi गए:gaye आज:aaj आप:aap आपका:aapka
आपको:aapko हम:hum हमको:humko तुम:tum तुम्हें:tumhe मुझे:mujhe उसको:usko
रहा:raha रहे:rahe रही:rahi कर:kar करना:karna करते:karte किया:kiya चाहिए:chahiye
हुआ:hua हुए:hue हुई:hui चलो:chalo चलिए:chaliye देखते:dekhte देखो:dekho
खेल:khel खेलेंगे:khelenge जीत:jeet जीता:jeeta दोस्त:dost दोस्तों:doston
लोगों:logon साथ:saath बात:baat अच्छा:achha ठीक:theek इतना:itna मतलब:matlab
लेकिन:lekin फिर:phir अब:ab सबसे:sabse पहले:pehle बाद:baad ज़्यादा:zyada ज्यादा:zyada
वोट:vote करा:kara करो:karo को:ko लिए:liye किए:kiye कि:ki पे:pe पर:par बारे:baare किस:kis कब:kab तक:tak
सभी:sabhi सब:sab हमसे:humse उसने:usne उन्होंने:unhone उनको:unko उनके:unke आता:aata आती:aati आते:aate आएंगे:aayenge
पूरा:poora पूरी:poori जितना:jitna जाती:jati जातीं:jatin लगता:lagta लगती:lagti
मिल:mil बाहर:bahar जाके:jaake जाओ:jao पक्का:pakka करोगे:karoge करूँगा:karunga बंद:band बातें:baatein
टिकट:ticket टिकेट:ticket शो:show फिनाले:finale रूम:room टू:to पैकेज:package एफोर्ट:effort एंट्री:entry
स्काउट:Scout बिज़ी:busy बिजी:busy गूगल:Google कैमरा:camera प्लान:plan फोन:phone डन:done
इंटरनेट:internet रिपोर्ट:report न्यूज़:news क्लिप:clip फॉलो:follow सपोर्ट:support सर:sir सरप्राइज:surprise
कोई:koi आपकी:aapki आपके:aapke अपनी:apni जाएगी:jaayegi आए:aaye आना:aana बोल:bol बोलो:bolo बोला:bola दीजिए:dijiye
या:ya सबको:sabko दिया:diya पूछा:poocha सफर:safar लायक:laayak डाला:daala
शो:show सीजन:season सीज़न:season एपिसोड:episode स्टेज:stage राउंड:round फिनाले:finale होस्ट:host
विनर:winner ग्रैंड:grand बिग:Big बॉस:Boss टॉप:top प्रॉब्लम:problem प्राब्लम:problem रिलैक्स:relax रिलाक्स:relax
बेबी:baby फाइव:five फोर:four वीक:week वीकेंड:weekend टाइमिंग:timing सुपर:super म्यूजिक:music
आवाज़:awaaz आवाज:awaaz राज़:raaz पहचान:pehchaan आपसे:aapse मुझको:mujhko पहली:pehli पहले:pehle
नमस्ते:namaste इंडिया:India इंग्लिश:English हिंदी:Hindi हिन्दी:Hindi
वीडियो:video विडियो:video गेम:game गेमिंग:gaming मैच:match टीम:team स्ट्रीम:stream
लाइव:live प्लेयर:player प्लेयर्स:players ओपी:OP चैट:chat चैनल:channel
सब्सक्राइब:subscribe लाइक:like शेयर:share यूट्यूब:YouTube पॉडकास्ट:podcast
किल:kill फाइट:fight गाइज:guys गाइज़:guys गाइस:guys टाइम:time ओके:okay
थैंक:thank यू:you हेलो:hello वेलकम:welcome बेस्ट:best फाइनल:final
""".split())
CONS=dict(zip('कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ',
              'k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l'.split()))
VOWELS=dict(zip('अआइईउऊऋएऐओऔऑऍ','a aa i ee u oo ri e ai o au o e'.split()))
MARKS=dict(zip('ािीुूृेैोौॉॅ','aa i i u oo ri e ai o au o e'.split()))
NUKTA={'क':'q','ख':'kh','ग':'gh','ज':'z','ड':'r','ढ':'rh','फ':'f'}
DEV=re.compile(r'[\u0900-\u0963\u0970-\u097f]+')
DIGITS=str.maketrans('०१२३४५६७८९।॥','0123456789..')

def spell(match):
    word=match.group()
    if word in COMMON:
        return COMMON[word]
    chars=unicodedata.normalize('NFD',word)
    out=[]
    i=0
    while i<len(chars):
        c=chars[i]
        i+=1
        if c in CONS:
            sound=CONS[c]
            if chars[i:i+1]=='़':
                sound=NUKTA.get(c,sound)
                i+=1
            out.append(sound)
            if chars[i:i+1] in MARKS:
                out.append(MARKS[chars[i]])
                i+=1
            elif chars[i:i+1]=='्':
                i+=1
            elif i<len(chars):
                out.append('a')
        elif c in 'ंँ':
            out.append('m' if chars[i:i+1] in list('पफबभम') else 'n')
        else:
            out.append(VOWELS.get(c,MARKS.get(c,{'ः':'h','ॐ':'om'}.get(c,''))))
    return ''.join(out)

# Whisper sometimes labels conversational Hindi as Urdu, even on a Hindi retry.
URDU = re.compile(r'[\u0620-\u063f\u0641-\u064a\u066e-\u066f\u0671-\u06d3\u06d5\u06fa-\u06fc]+')
URDU_WORDS = dict(item.split(':') for item in """
اگر:agar میں:main آیا:aaya آئی:aayi آئے:aaye تو:to اور:aur کیا:kya ہے:hai ہیں:hain
ہوں:hoon تم:tum ہم:hum آپ:aap یہ:yeh وہ:woh نہیں:nahi ہاں:haan کیوں:kyun
بھائی:bhai یار:yaar آج:aaj کل:kal بہت:bahut اچھا:achha تھا:tha تھی:thi تھے:the
کا:ka کی:ki کے:ke کو:ko سے:se بھی:bhi پر:par ہی:hi جب:jab پھر:phir ابھی:abhi
اب:ab ایک:ek کوئی:koi ہو:ho رہا:raha رہی:rahi رہے:rahe کر:kar گیا:gaya
کرنا:karna مجھے:mujhe اس:is نے:ne آ:aa جا:ja اللہ:Allah وقت:waqt
شروع:shuru گیم:game میچ:match ٹیم:team لائیو:live ویڈیو:video لوگ:log کیسے:kaise
""".split())
LETTERS = str.maketrans(dict(item.split(':') for item in """
ا:a آ:aa ب:b پ:p ت:t ٹ:t ث:s ج:j چ:ch ح:h خ:kh د:d ڈ:d ذ:z ر:r ڑ:r ز:z ژ:zh
س:s ش:sh ص:s ض:z ط:t ظ:z ع:a غ:gh ف:f ق:q ک:k گ:g ل:l م:m ن:n ں:n و:o
ہ:h ھ:h ی:i ے:e ئ:i ؤ:o ء:a ة:h أ:a إ:i
""".split()))
NORMAL = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹،؟۔؛كيى', '01234567890123456789,?.;کیی')

def normalize(text):
    text=unicodedata.normalize('NFKC',text).translate(NORMAL)
    return re.sub(r'[\u0640\u064b-\u065f\u0670\u06d6-\u06ed\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]', '',text)

def has_urdu(text):
    return bool(URDU.search(normalize(text)))

def romanize(text):
    text=normalize(text).translate(DIGITS)
    text=DEV.sub(spell,text)
    text=URDU.sub(lambda m: URDU_WORDS.get(m[0],m[0].translate(LETTERS)),text)
    # Keep punctuation and accented Latin letters, but never render another script.
    return ''.join(c for c in text if c.isascii() or 'LATIN' in unicodedata.name(c,'')
                   or c in '…–—“”‘’').strip()
