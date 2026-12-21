"""Optional local Hinglish recognizer and short two-speaker separation."""
from pathlib import Path
from functools import lru_cache
import threading
import numpy as np
import captions,dialogue,workflow

ROOT=Path(__file__).resolve().parent/'.models'
ASR=ROOT/'faster-whisper-hinglish-prime'
SEP=ROOT/'sepformer-wsj02mix-int8-onnx'/'sepformer_int8.onnx'
separation_lock=threading.Lock()


def available():
    return all((ASR/n).is_file() for n in ('model.bin','config.json','tokenizer.json','preprocessor_config.json'))


def decode(engine,audio,confidence,languages):
    if languages is not None:languages.append('hi')
    segments,_=engine.transcribe(audio,language='hi',beam_size=1,temperature=0,
        vad_filter=False,word_timestamps=True,condition_on_previous_text=False,
        no_repeat_ngram_size=4,repetition_penalty=1.05)
    words=[]
    for segment in segments:
        if segment.no_speech_prob>.7 and segment.avg_logprob<-.8:continue
        for w in segment.words or []:
            a,b=max(0,w.start),min(len(audio)/16000,w.end)
            if b<=a or not w.word.strip():continue
            words.append((a,b,w.word.strip()))
            if confidence is not None:confidence.append((a,float(w.probability)))
    return captions.clean(words)


@lru_cache(maxsize=1)
def separator():
    import onnxruntime as ort
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=3
    return ort.InferenceSession(str(SEP),opts,providers=['CPUExecutionProvider'])


def split(audio):
    # SepFormer takes a pair of 8 kHz streams in one output tensor.
    down=np.asarray(audio[:len(audio)//2*2],dtype=np.float32).reshape(-1,2).mean(1)
    with separation_lock:
        separated=separator().run(['streams'],{'mix':down[None,:]})[0][0]
    if separated.shape!=(len(down),2) or not np.isfinite(separated).all():raise ValueError
    return [np.interp(np.arange(len(audio))*.5,np.arange(len(s)),s).astype('float32')
            for s in separated.T]


def overlap_regions(uncertain):
    # Adjacent embedding windows often describe the same voice clash.
    spans=[]
    for a,b in sorted(uncertain):
        if b<=a:continue
        if spans and a<=spans[-1][1] and b-spans[-1][0]<=4:
            spans[-1]=(spans[-1][0],max(b,spans[-1][1]))
        else:spans.append((a,min(b,a+4)))
    return sorted(spans,key=lambda span:span[0]-span[1])[:2]


def isolate(audio,reference,uncertain,resolved=None):
    """Resolve at most two ambiguous turns. Keep the veto on any weak match."""
    if reference is None or not uncertain or not SEP.exists():return audio
    result=audio.copy()
    for x,y in overlap_regions(uncertain):
        start=max(0,round((x-.65)*16000))
        end=min(len(audio),round((y+.65)*16000))
        if end-start<19200:continue
        sample=audio[start:end]
        try:
            with workflow.step('separate_voices','model'):
                tracks=split(sample)
                with dialogue.lock:
                    scores=[max((float(reference@v) for _,v in dialogue.windows(track,[(0,len(track)/16000)])),default=0)
                            for track in tracks]
                if max(scores)<.55 or abs(scores[0]-scores[1])<.18:continue
                track=tracks[int(np.argmax(scores))]
                gain=min(3,np.linalg.norm(sample)/max(1e-6,np.linalg.norm(track)))
                left=max(0,round(x*16000)-start)
                right=min(len(track),round(y*16000)-start)
                if right<=left:continue
                weight=np.minimum(1,np.minimum(np.arange(right-left),np.arange(right-left)[::-1])/160)
                result[start+left:start+right]=np.clip(sample[left:right]*(1-weight)+track[left:right]*gain*weight,-1,1)
                if resolved is not None and max(scores)>=.65 and abs(scores[0]-scores[1])>=.25:
                    resolved.append((x+.04,y-.04))
        except Exception as exc:
            workflow.event('separation_unavailable',reason=type(exc).__name__)
            break
    return result
