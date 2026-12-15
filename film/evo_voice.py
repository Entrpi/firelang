"""Picture and dialogue cue sheet. Re-export the approved voice offline."""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import signal
import soundfile as sf

from evo_script import WORDS,PICKUPS,STORY
from stage import BUILD

FPS,SECONDS,RATE=24,75,24000
FILE=Path(__file__).parent/'art'/'evolution.flac'
TAKES=[('take-2ed90ad0b30a6a2e.wav','17dc41841acf197869f41a8467751a5d86cf4788257fdb7fe23ddbd76d7c878a'),
       ('take-66aa22c434f6de8e.wav','6213f98a66349fa60d3a1c64fd6ddeec3b55958f69438184ad3d61f0d009cdc6'),
       ('take-45591f6bed8d8008.wav','6753074bc4451438497f363d45b657c8af0720099da292838d6da33bea7de25d'),
       ('take-be8ee08c1ac33207.wav','9f9b4b8e2106b02e7f561b31cbfb1ad40f0b69af594a047066527eab1fbb15fe')]
# Performance, first and last second in the take, position in the master, transcript.
EDITS=[
    (3,0,2.35,.06,WORDS[0]),
    (3,2.35,4.57,2.41,WORDS[1]),
    (0,4.81,8.27,4.75,WORDS[2]),
    (0,8.32,11.89,8.32,WORDS[3]),
    (1,0,3.72,12.,PICKUPS[0]),
    (1,3.79,7.68,15.79,PICKUPS[1]),
    (0,15.15,17.73,19.76,WORDS[6]),
    (0,17.87,21.45,22.42,WORDS[7]),
    (2,0,2.59,26.09,STORY[0]),
    (2,3.11,7.23,28.77,STORY[1]),
    (1,8.08,10.86,33.05,PICKUPS[2]),
    (2,10.21,14.74,36.01,STORY[3]),
    (2,15.03,18.57,40.74,STORY[4]),
    (2,19.11,20.66,44.49,STORY[5]),
    (2,21.24,25.67,46.46,STORY[6]),
    (2,28.22,30.85,51.31,STORY[8]),
    (2,31.49,34.82,54.17,STORY[9]),
    (2,35.15,38.08,57.78,STORY[10]),
    (2,41.21,43.37,61.31,STORY[12]),
    (2,43.89,46.34,63.84,STORY[13]),
    (2,47.0,49.53,66.86,STORY[14]),
    (2,49.9,54.08,69.73,STORY[15])
]
LINES=[(at,round(at+b-a,3),'Charon',line) for _,a,b,at,line in EDITS]
SPLITS={2:(6.17,'This is Fire.'),3:(9.61,'You write the rules.'),
        4:(13.78,'The compiler turns that code'),5:(17.69,'And the compiler itself?'),
        7:(24.28,'We gave it two tiny programs.'),9:(31.65,'An agent changed one rule in the compiler,'),
        11:(38.02,'Every child had to pass the same'),12:(42.01,'Of the ones that passed,'),
        14:(48.84,'Its children inherited that trick.'),16:(55.59,'In the very same session,'),
        17:(59.26,'At seven in the evening,'),19:(65.1,'Same two lights.'),
        21:(71.13,'You set the rules.')}
CAPS=[]
for j,(a,b,role,s) in enumerate(LINES):
    if j not in SPLITS:
        CAPS.append((a,b,role,s))
    else:
        at,part=SPLITS[j]
        assert s.startswith(part+' ')
        CAPS.extend([(a,at,role,part),(at,b,role,s[len(part)+1:])])


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def edit():
    audio=[]
    for name,sha in TAKES:
        f=BUILD/'narration'/name
        if digest(f)!=sha: raise ValueError('Review recording before applying cuts')
        x,hz=sf.read(f)
        assert hz==RATE
        audio.append(signal.sosfilt(signal.butter(2,64,fs=RATE,btype='highpass',output='sos'),x))
    y=np.zeros(SECONDS*RATE)
    for i,a,b,at,_ in EDITS:
        x=audio[i][round(a*RATE):round(b*RATE)].copy()
        rms=x[:len(x)//480*480].reshape(-1,480).std(axis=1)
        x=.8*np.tanh(x*.174/(.8*np.percentile(rms,80)))
        x[:48]*=np.linspace(0,1,48)
        x[-120:]*=np.linspace(1,0,120)
        t=round(at*RATE)
        y[t:t+len(x)]=x
    sf.write(FILE,y,RATE,subtype='PCM_24')
    FILE.with_suffix('.json').write_text(json.dumps(dict(sha256=digest(FILE),edits=EDITS),indent=2)+'\n')


def performance():
    meta=json.loads(FILE.with_suffix('.json').read_text())
    if meta['edits']!=[list(e) for e in EDITS] or meta['sha256']!=digest(FILE):
        raise ValueError('Voice no longer matches cue sheet')
    x,hz=sf.read(FILE)
    assert hz==RATE and len(x)==RATE*SECONDS
    return x


if __name__=='__main__':
    edit()
