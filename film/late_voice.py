"""Eleven Minutes Late. Two solo performances. The written warning stays silent."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal
from town_voice import MODEL, RATE, VOICE, take_for

STORY=[
    "My father became a postman because the letter that could have saved my sister arrived eleven minutes late.",
    "In this town, the dead get to write one letter.",
    "To themselves.",
    "Before it happens.",
    "For thirty-seven years, he's been finding shorter ways through town.",
    "Every second matters to somebody.",
    "This morning, I was his first stop.",
    "I recognised my handwriting.",
]
FATHER="Sweetheart? It's cold out here."
CLOSE=[
    "What if you could give an agent a problem to solve, and rules it had to follow?",
    "Introducing Fire.",
    "A programming language built by agents, for agents.",
]
NARRATION=STORY+CLOSE
TAKES={
    'Gacrux': ("""One English woman, late middle age, speaking close to a studio microphone. Low and warm, slightly grainy, natural British accent. She is a postman's daughter telling a private family story. Quietly haunted. Simple, direct and intimate, no theatrics. Speak briskly and fluently at 177 words a minute, short pauses within lines. Underplay 'my sister'. Quiet pride at 'thirty-seven years'. A little shiver of fear on 'my handwriting'. For the last three paragraphs become calm, warm, and curious. Fire is one word, a product name. Separate each paragraph with one second of clean silence for editing. Speak only the words in the transcript, exactly as written. No other voices, no effects, no music.""",NARRATION),
    'Algenib': ("""Solo recording of a gentle elderly British man in his seventies. A warm, worn, slightly breathless grandfatherly voice with a soft rasp. He is calling to his grown daughter from just outside her front door. Ask the first word with such tenderness that she would want to let him in. A short pause. Speak the remaining words softly and simply, chilled through and tired. Intimate and completely human. Clean studio sound, no music, no room echo, no sound effects. Say only these five words once.""",[FATHER]),
}


def raw(voice,generate=False):
    if VOICE!=voice: raise ValueError('Set TOWN_TTS_VOICE to '+voice)
    direction,lines=TAKES[voice]
    prompt='## Voice direction\n'+direction+'\n\n## Transcript\n'+'\n\n'.join(lines)
    return take_for(prompt,generate=generate,minimum=1 if voice=='Algenib' else 15)

# Frame numbers for the door impacts and the cut away from the daughter.
FPS,SECONDS=24,40
HITS=(638,649,664)
CUT=740
FILE=Path(__file__).resolve().parent/'art'/'eleven-late.flac'
REVIEW=FILE.with_suffix('.json')
SOURCES={
    'Gacrux':('take-d8c646932555a2a0.wav','b69e143eda8953b927085b72ea6d2efb7319105397886c66caa649c37b5baeaa'),
    'Algenib':('take-32b977b2a222941e.wav','3aa8ada876233eb9cea79ae00f36ae3345865732b8e329af1b42e616938566bd'),
}
MARKS=[
    # In and out on each recording, then on the finished timeline.
    (0,4.98,.18,5.29),
    (5.43,8.19,5.52,8.36),
    (8.32,9.26,8.60,9.57),
    (9.52,10.79,9.86,11.24),
    (11.19,15.23,11.67,15.80),
    (15.38,17.32,16.22,18.31),
    (17.92,20.10,19.16,21.44),
    (20.61,22.24,22.65,24.35),
    (0,3.38,28.09,30.84),
    (22.67,26.19,31.19,34.79),
    (26.81,28.32,34.94,36.48),
    (28.66,31.49,36.57,39.58),
]
LINES=[(a,b,'Algenib' if i==8 else 'Gacrux',line)
       for i,((_,_,a,b),line) in enumerate(zip(MARKS,STORY+[FATHER]+CLOSE,strict=True))]
KNOCK=(HITS[0]/FPS,28.02,None,'[Three knocks]')
# Shorter phrases leave the audience room to see the action behind them.
CAPS=[
    (.18,1.73,None,'My father became a postman'),
    (1.73,3.61,None,'because the letter that could have saved my sister'),
    (3.61,5.29,None,'arrived eleven minutes late.'),
    *LINES[1:8],
    (28.09,29.13,None,'Sweetheart?'),
    (29.26,30.84,None,"It's cold out here."),
    (31.19,33.55,None,'What if you could give an agent a problem to solve,'),
    (33.55,34.79,None,'and rules it had to follow?'),
    *LINES[-2:],
]
SUBS=sorted(CAPS+[KNOCK])


def edit():
    from stage import BUILD
    sessions={}
    for name,(file,digest) in SOURCES.items():
        src=BUILD/'narration'/file
        if hashlib.sha256(src.read_bytes()).hexdigest()!=digest:
            raise ValueError('Source changed. Check the recording cues.')
        sessions[name],rate=sf.read(src)
        if rate!=RATE: raise ValueError('Expected 24 kHz')
    dry=np.zeros(SECONDS*RATE)
    cues=[]
    for i,((a,b,speaker,line),(lo,hi,_,_)) in enumerate(zip(LINES,MARKS,strict=True)):
        x=sessions[speaker][round(lo*RATE):round(hi*RATE)]
        if speaker=='Algenib':
            # Trim only the quiet middle of the hesitation.
            x=np.r_[x[:round(.95*RATE)],x[round(1.64*RATE):]]
        x=signal.sosfilt(signal.butter(2,62,fs=RATE,btype='highpass',output='sos'),x)
        power=np.std(x[:len(x)//480*480].reshape(-1,480),axis=1)
        target=[.181,.174,.156,.148,.186,.159,.158,.145,.176,.177,.196,.179][i]
        x=.8*np.tanh(target*x/(.8*np.percentile(power,79)))
        x[:48]*=np.linspace(0,1,48)
        x[-370:]*=np.linspace(1,0,370)
        start=round(a*RATE)
        if start+len(x)>round(b*RATE): raise ValueError(f'Check timing for {line}')
        dry[start:start+len(x)]=x
        cues.append(dict(speaker=speaker,text=line,start=a,end=round(a+len(x)/RATE,4),
                         source=[lo,hi]))
    sf.write(FILE,dry,RATE,subtype='PCM_24')
    REVIEW.write_text(json.dumps(dict(model=MODEL,takes=SOURCES,cues=cues,
        sha256=hashlib.sha256(FILE.read_bytes()).hexdigest()),indent=2)+'\n')
    print(FILE)


def performance():
    record=json.loads(REVIEW.read_text())
    if hashlib.sha256(FILE.read_bytes()).hexdigest()!=record['sha256']:
        raise ValueError('Voice track does not match the edit')
    for cue,(a,b,speaker,line) in zip(record['cues'],LINES,strict=True):
        if (cue['speaker'],cue['text'],cue['start'])!=(speaker,line,a) or cue['end']>b:
            raise ValueError('Check dialogue against reviewed cues')
    x,hz=sf.read(FILE)
    if len(x)!=SECONDS*RATE or hz!=RATE: raise ValueError('Unexpected voice track duration')
    return x


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group()
    group.add_argument('--record',choices=list(TAKES))
    group.add_argument('--edit',action='store_true')
    args=p.parse_args()
    if args.record: raw(args.record,generate=True)
    elif args.edit: edit()
    else: print(len(performance())/RATE,'seconds')
