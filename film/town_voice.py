"""Record one performance, cache it by the script and direction, and lay it to picture."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
from urllib import request, error

import numpy as np
import soundfile as sf
from scipy import signal

from eleven import LINES, SECONDS
from stage import BUILD

MODEL=os.getenv('TOWN_TTS_MODEL','gemini-3.8-flash-tts')
VOICE=os.getenv('TOWN_TTS_VOICE','Gacrux')
RATE=24000
OUT=BUILD/'narration'
DRY=OUT/'postmaster.flac'
DIRECTION="""One woman, close-miked studio narration. An older postmistress from a small English village, low, warm, a little grain in her voice, crisp consonants, a natural understated British accent. Matter of fact, conversational, with a very quiet edge of dread. She knows every hand in the village. She is correcting a small error in a ledger. She has lived with a ghost so long that it almost seems ordinary. She does not put on a scary voice.
Read the transcript exactly, and only the transcript. Each line is a complete separate recording beat with at least 0.55 seconds of clean silence between lines, even between the two parts of the sentence about the climb. Start straight away. Aim for a brisk natural 155 words per minute inside each line. No sound effects, music, other voices or room noise.
Let the word 'dead' pass without emphasis. On 'That was the rule' let the voice fall. The one word that catches in her throat is 'mine'. By the last line she is almost whispering, close, very clear and very afraid. Stop after the last word."""
SCRIPT='\n\n'.join(line[3] for line in LINES)


def api_key():
    for name in ('GEMINI_API_KEY','GOOGLE_API_KEY'):
        if os.getenv(name): return os.environ[name].strip()
    env=os.getenv('GEMINI_ENV_FILE')
    if env:
        for line in Path(env).expanduser().read_text().splitlines():
            m=re.match(r'^\s*(?:export\s+)?(?:GEMINI_API_KEY|GOOGLE_API_KEY)\s*=\s*([^#]+)',line)
            if m: return m[1].strip().strip('"\'')
    raise SystemExit('Supply GEMINI_API_KEY or point GEMINI_ENV_FILE to your local configuration.')


CLOSE='''Same woman, alone in a quiet room. Slow way down for the final lines, dropping into a lower register. Hear the weight of each word. Count two seconds of silence between paragraphs and end with one second of silence. 'That was the rule' takes just over a second with a falling cadence and a held vowel on 'rule'. A beat of hesitation before 'mine'. Draw out the final, frightened confession. Pronounce every word clearly, quietly, with a little trembling breath. No effects.'''


def record(close=False, generate=False):
    prompt='## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+SCRIPT
    if close:
        prompt='## Voice direction\n'+DIRECTION.split('Aim for')[0]+CLOSE+'\n\n## Transcript\n'+'\n\n'.join(line[3] for line in LINES[-3:])
    return take_for(prompt, generate, minimum=3 if close else 15)


def take_for(prompt, generate=False, minimum=3):
    OUT.mkdir(exist_ok=True,parents=True)
    digest=hashlib.sha256((MODEL+'|'+VOICE+'|'+prompt).encode()).hexdigest()[:16]
    take=OUT/f'take-{digest}.wav'
    if not take.exists():
        if not generate:
            raise SystemExit(f'Missing reviewed take {take.name}. Only --takes can request a new recording.')
        if not re.fullmatch('[a-z0-9.-]+',MODEL): raise ValueError('Invalid model')
        key=api_key()
        body={'contents':[dict(role='user',parts=[dict(text=prompt)])],
              'generationConfig':dict(responseModalities=['AUDIO'],
                      speechConfig=dict(voiceConfig=dict(prebuiltVoiceConfig=dict(voiceName=VOICE))))}
        url=f'https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:streamGenerateContent'
        req=request.Request(url,data=json.dumps(body).encode(),headers={
            'x-goog-api-key':key,'Content-Type':'application/json'})
        try:
            with request.urlopen(req,timeout=165) as r: chunks=json.load(r)
        except error.HTTPError as e:
            data=json.load(e).get('error',{})
            raise SystemExit(f"Speech API {e.code} "+data.get('message','').replace(key,'[key]')[:220])
        pcm=bytearray()
        for chunk in chunks:
            for item in chunk.get('candidates',[]):
                for part in item.get('content',{}).get('parts',[]):
                    if 'inlineData' in part:
                        audio=part['inlineData']
                        mime=audio['mimeType']
                        pcm.extend(base64.b64decode(audio['data']))
        if not pcm: raise ValueError('Empty take')
        if pcm[:4]==b'RIFF':
            x,rate=sf.read(io.BytesIO(pcm))
        else:
            hz=re.search(r'rate=(\d+)',mime)
            rate=int(hz[1]) if hz else RATE
            x=np.frombuffer(pcm,'<i2')/32768
        if rate!=RATE or len(x)<minimum*RATE: raise ValueError(f'Check take length and sample rate {rate} Hz')
        tmp=take.with_suffix('.tmp.wav')
        sf.write(tmp,x,rate)
        tmp.replace(take)
    print(MODEL, VOICE, take.name, round(sf.info(take).duration,3),'seconds')
    return take



# Source in/out points on the two reviewed takes. The take IDs alone identify
# prompts, so also check the actual file hashes before using these marks.
TAKES=[
    [(0,4.18),(4.88,8.13),(8.81,10.7),(11.17,12.25),(12.94,16.04),
     (16.45,17.95),(18.26,19.45),(20.47,21.76),(22.55,25.03),
     (26.17,27.80),(28.55,30.16)],
    [(0,1.19),(2.37,6.43),(7.845,9.09)]
]
APPROVED=Path(__file__).resolve().parent/'art'/'eleven-gacrux.flac'
MIX=OUT/'town.wav'
INDEX=OUT/'edit.json'


def pace(x,factor):
    raw=['-f','f32le','-ac','1','-ar',str(RATE)]
    buf=subprocess.check_output(['ffmpeg','-v','error',*raw,'-i','-','-af',
        f'atempo={factor:.5f}',*raw,'-'],input=x.astype('f').tobytes())
    return np.frombuffer(buf,'<f4').astype(float)


def edit():
    takes=[record(False),record(True)]
    stems=[sf.read(t)[0] for t in takes]
    hashes=[hashlib.sha256(t.read_bytes()).hexdigest() for t in takes]
    data=dict(model=MODEL,voice=VOICE,sources=hashes,lines=[])
    review=APPROVED.with_suffix('.json')
    if not review.exists() or json.loads(review.read_text())['sources']!=hashes:
        raise SystemExit('Check the new line boundaries before using the approved edit.')
    voice=np.zeros(SECONDS*RATE)
    f=signal.butter(2,67,fs=RATE,btype='highpass',output='sos')
    for i,(a,b,_,text) in enumerate(LINES):
        k=0 if i<11 else 1
        start,stop=TAKES[k][i if not k else i-11]
        x=stems[k][round(start*RATE):round(stop*RATE)]
        # Preserve vowel and consonant tails. Trim pauses inside a line first.
        if i==4: x=np.r_[x[:round((14.07-start)*RATE)],x[round((14.39-start)*RATE):]]
        if i==12: x=np.r_[x[:round((3.68-start)*RATE)],x[round((4.04-start)*RATE):]]
        x=signal.sosfilt(f,x)
        # Breathing space on the last word. Time scaling preserves the voice pitch.
        factor=max({11:.94,13:.87}.get(i,1),len(x)/((b-a-.055)*RATE))
        if abs(factor-1)>.001: x=pace(x,factor)
        length=round((b-a)*RATE)
        if len(x)>length: raise ValueError(f'Line {i+1} exceeds its edit')
        level=np.percentile(np.sqrt(np.mean(x[:len(x)//480*480].reshape(-1,480)**2,axis=1)),77)
        target=.184 if i<12 else (.167 if i==12 else .151)
        x=.81*np.tanh(x*target/(level*.81))
        x[:80]*=np.linspace(0,1,80)
        x[-250:]*=np.linspace(1,0,250)
        voice[round(a*RATE):round(a*RATE)+len(x)]=x
        data['lines'].append(dict(start=a,end=round(a+len(x)/RATE,4),line=text,
            take=k,trim=[start,stop],speed=round(factor,4)))
        print('%5.2f–%5.2f'%(a,a+len(x)/RATE),text)
    sf.write(DRY,voice,RATE,subtype='PCM_24')
    data['sha256']=hashlib.sha256(DRY.read_bytes()).hexdigest()
    INDEX.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')


def reviewed():
    if not APPROVED.exists() or not APPROVED.with_suffix('.json').exists():
        raise SystemExit('Restore the reviewed eleven-gacrux.flac and .json files in film/art.')
    data=json.loads(APPROVED.with_suffix('.json').read_text())
    if data['sha256']!=hashlib.sha256(APPROVED.read_bytes()).hexdigest():
        raise ValueError('Voice file and reviewed cue list disagree')
    if len(data['lines'])!=len(LINES) or any(
            x['line']!=text or x['start']!=a or not a<x['end']<=b
            for x,(a,b,_,text) in zip(data['lines'],LINES)):
        raise ValueError('Script or timing changed. Review the performance before rendering.')
    return APPROVED


def soundtrack(destination=MIX):
    import toll
    src=reviewed()
    destination.parent.mkdir(exist_ok=True,parents=True)
    toll.score(dry=src,destination=destination)
    return src


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--takes',action='store_true',help='Record new take files only, retaining the approved edit.')
    parser.add_argument('--edit',action='store_true',help='Conform the two timed takes to the picture.')
    args=parser.parse_args()
    if args.takes: record(generate=True); record(close=True,generate=True)
    elif args.edit: edit()
    else: soundtrack()
