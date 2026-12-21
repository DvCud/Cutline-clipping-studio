import os
import sys
import captions, highlights, workflow
from pathlib import Path

ROOT=Path(__file__).resolve().parent
_handles=[]

def load_model(cpu=False,hinglish=False):
    from faster_whisper import WhisperModel
    import ctranslate2
    if not cpu and ctranslate2.get_cuda_device_count():
        if sys.platform=='win32':
            for folder in (ROOT/'.runtime'/'nvidia').glob('*/bin'):
                if not _handles:
                    os.environ['PATH']=str(folder)+os.pathsep+os.environ['PATH']
                    _handles.append(os.add_dll_directory(str(folder)))
            import ctypes
            try:
                ctypes.WinDLL('cublas64_12.dll')
            except OSError:
                return load_model(True,hinglish)
        if hinglish:
            import bilingual
            try:
                engine=WhisperModel(str(bilingual.ASR),device='cuda',compute_type='int8_float16',local_files_only=True)
                engine.cutline_hinglish=True
                return engine
            except (RuntimeError,OSError,ValueError):
                workflow.event('hinglish_model_fallback')
        for name in ['large-v3','turbo','small']:
            try:
                engine=WhisperModel(name,device='cuda',compute_type='int8_float16',local_files_only=True)
                engine.cutline_turbo=name=='turbo'
                engine.cutline_full=name=='large-v3'
                return engine
            except (RuntimeError,OSError,ValueError):
                pass
    if hinglish and (cpu or not ctranslate2.get_cuda_device_count()):
        import bilingual
        try:
            engine=WhisperModel(str(bilingual.ASR),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
            engine.cutline_hinglish=True
            return engine
        except (RuntimeError,OSError,ValueError):
            workflow.event('hinglish_model_fallback')
    try:
        return WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
    except (OSError,ValueError):
        return WhisperModel('base',device='cpu',compute_type='int8',cpu_threads=4)

def fragmented_dialogue(language,regions,samples):
    return language=='en' and len(regions)>=6 and samples>=8*16000

def language_windows(audio,hint):
    # Re-detect at natural pauses in long mixed-language conversations.
    size=len(audio)
    pauses=[]
    if hint=='auto' and size>28*16000:
        spans=highlights.regions(audio)
        pauses=[round((end+start)*8000) for (_,end),(start,_) in zip(spans,spans[1:])
                if start-end>=.35]
    pos=0
    while pos<size:
        limit=min(pos+45*16000,size)
        options=[p for p in pauses if pos+14*16000<=p<=min(limit,size-8*16000)]
        end=min(options,key=lambda p:abs(p-pos-22*16000)) if options else limit
        yield pos,audio[pos:end]
        pos=end


def decode(engine,audio,detector=None,*,title='',hint='auto',confidence=None,languages=None):
    if getattr(engine,'cutline_hinglish',False) is True:
        import bilingual
        return bilingual.decode(engine,audio,confidence,languages)
    import re
    from hinglish import has_urdu
    opts=dict(task='transcribe',beam_size=1,temperature=0,vad_filter=True,
              word_timestamps=True,condition_on_previous_text=False,
              no_repeat_ngram_size=5,repetition_penalty=1.1)
    full=getattr(engine,'cutline_full',False) is True
    gpu=full or getattr(engine,'cutline_turbo',False) is True
    if gpu: opts['beam_size']=2
    result=[]
    # Bound retries to one pass per window, even if each short line is Urdu.
    for offset,part in language_windows(audio,hint):
        language=hint if hint in ('hi','en') else None
        if not language and (gpu or type(engine).__module__.startswith('faster_whisper')):
            lang,_,_=(detector or engine).detect_language(audio=part)
            if lang in ('hi','ur'): language='hi'
            elif lang=='en': language='en'
        if languages is not None:languages.append(language)
        params=opts.copy()
        regions=highlights.regions(part) if (full or not gpu and language in ('en','hi')) and len(part)>=16000 else []
        if not gpu:
            if language=='hi':
                params.update(beam_size=3,initial_prompt='Hindi aur English. Haan bhai, aaj game kaise khela?')
            elif language=='en':
                params.update(beam_size=3,vad_filter=False)
        if (full or not gpu) and language=='hi' and regions:
            import gaming_speech
            if gaming_speech.GAMES.search(title or ''):
                extractor=getattr(engine,'feature_extractor',None)
                original={k:getattr(extractor,k) for k in ('n_samples','nb_max_frames') if hasattr(extractor,k)}
                try:
                    with workflow.step('gaming_captions','model'):
                        evidence=[]
                        mixed=gaming_speech.decode(engine,part,regions,evidence)
                finally:
                    for k,v in original.items(): setattr(extractor,k,v)
                text=' '.join(t.lower() for _,_,t in mixed)
                if (mixed and not any(s in text for s in ('main toh abhi stream pe hoon','bhai, ye kya play tha','hinglish esports livestream',
                        'bhai, ye toh bahut achha play','valorant, esports, lcq','sensitivity, dpi, mousepad'))
                        and captions.quality(mixed,regions,len(part)/16000)[0]>.53
                        and any(gaming_speech.key(t) in gaming_speech.HINDI for _,_,t in mixed)):
                    if confidence is not None:confidence.extend((offset/16000+a,p) for a,p in evidence)
                    result.extend((offset/16000+a,offset/16000+b,t) for a,b,t in mixed)
                    continue
        dialogue=fragmented_dialogue(language,regions,len(part))
        if dialogue:
            # Preserve interruptions and quiet replies that VAD may discard.
            params=dict(task='transcribe',beam_size=5,temperature=0,word_timestamps=True,
                        condition_on_previous_text=False,vad_filter=False,chunk_length=24,
                        initial_prompt="Um, uh, huh? Uh-huh. Yeah, like, I mean, I was... I was just saying, you know? Oh, wow! Okay.")
            if re.search(r'\bnigeria[n]?\b',title or '',re.I):
                params['initial_prompt']="Nigerian Pidgin and English conversation. Abeg, wetin dey happen? Na so e be. "+params['initial_prompt']
        if full and language=='hi':
            params.update(chunk_length=18,initial_prompt='Hindi and English. Haan bhai, aap kaise ho?',
                          no_repeat_ngram_size=5,repetition_penalty=1.05)
        segments,_=engine.transcribe(part,language=language,**params)
        probabilities={}
        def unpack(segments):
            segments=list(segments)
            if confidence is not None:
                for s in segments:
                    for w in s.words or []:
                        if isinstance(getattr(w,'probability',None),(float,int)):
                            probabilities[offset/16000+w.start]=float(w.probability)
            return [(offset/16000+w.start,offset/16000+w.end,w.word.strip())
                    for s in segments for w in s.words or [] if w.word.strip()]
        def normalize(items):
            return [(a,b,t.replace('′',"'").replace('’',"'")) for a,b,t in items]
        words=normalize(unpack(segments))
        if dialogue:
            text=' '.join(t.lower() for _,_,t in words)
            if ("um, uh, huh? uh-huh." in text or "i was just saying, you know? oh, wow!" in text
                    or "nigerian pidgin and english conversation" in text or "wetin dey happen? na so e be" in text
                    or not captions.safe_retry([],words,regions,offset/16000)):
                segments,_=engine.transcribe(part,language=language,**opts)
                words=normalize(unpack(segments))
                dialogue=False
        if language!='hi' and any(has_urdu(t) for _,_,t in words):
            retry,_=engine.transcribe(part,language='hi',**opts)
            corrected=unpack(retry)
            if corrected and not any(has_urdu(t) for _,_,t in corrected):
                words=corrected
        if full and len(part)>=16000:
            def quality(items):
                return captions.quality([(a-offset/16000,b-offset/16000,t) for a,b,t in items],regions,len(part)/16000)
            baseline,retry_needed=quality(words)
            # VAD can remove phone replies and overlapping speech before decoding.
            # Use a different acoustic input on fragmented English conversations.
            conversational = language=='en' and len(regions)>=3 and len(part)>=8*16000
            if retry_needed or (conversational and len(regions)>=6 and not dialogue):
                with workflow.step('retry_speech','model'):
                    retry_opts=dict(opts,beam_size=3,chunk_length=12)
                    if conversational:
                        retry_opts.update(vad_filter=False,chunk_length=24,
                            initial_prompt='Hey, what’s up? Yeah, I’m here. Okay, go ahead.')
                    alt,_=engine.transcribe(part,language=language,**retry_opts)
                    alternative=unpack(alt)
                    if conversational:
                        alternative=normalize(alternative)
                    repaired=captions.repair_timing(words,alternative,regions,offset/16000) if dialogue else words
                    if repaired is not words and quality(repaired)[0]>baseline and not quality(repaired)[1]:
                        words=repaired
                        workflow.event('repaired_timing')
                    elif quality(alternative)[0]>baseline and (not conversational or
                            captions.safe_retry(words,alternative,regions,offset/16000)):
                        words=alternative
                        workflow.event('replaced_transcript')
        if confidence is not None:confidence.extend((a,probabilities[a]) for a,_,_ in words if a in probabilities)
        result.extend(words)
    return result
