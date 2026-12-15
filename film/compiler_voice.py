"""Fire, the compiler cut. Use the reviewed track by default."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from stage import BUILD
from town_voice import RATE, MODEL, VOICE, take_for

TEXT=[
    "Fire is a programming language for AI agents.",
    "We asked one to improve the compiler itself.",
    "A compiler turns the code you write into instructions your computer runs.",
    "Take Arthur's route. Road or bridge?",
    "Fire used seventeen instructions for that decision.",
    "Now, Fire's compiler is written in Fire, too.",
    "The agent taught it a shortcut for choosing between two values.",
    "We rebuilt the compiler and ran the exact same code.",
    "Same bridge. Four instructions.",
    "Then we tried a different program. How many stamps does this letter need?",
    "Seventeen instructions became five.",
    "One change to the compiler. Two programs got the benefit.",
]
DIRECTION="""Read the transcript in English, word for word. A thoughtful British engineer speaking with a friend. Calm, warm, conversational male voice, close studio microphone. Clearly distinguish the language Fire, the compiler and the agent. Delighted discovery, not a sales pitch. Play 'Road or bridge?' as a real question. A small pause and real emphasis on 'Four instructions.' Give the last two sentences room to land. About 164 words a minute, smooth and connected inside each paragraph. Leave a clean 0.75 second gap between paragraphs for an editor. Say the letters A I. No other voices, sound effects or music."""
PROMPT='## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+'\n\n'.join(TEXT)


PICKUPS=[
    "Should Arthur take the road, or cross the bridge?",
    "The old version saved the answer to memory, then read it straight back.",
    "An agent taught the compiler to pick the answer directly.",
    "One change to Fire. Both programs got smaller machine code.",
]
EXTRA='## Voice direction\n'+DIRECTION+' Speak the words road and bridge distinctly. Brief, thoughtful pause after road.\n\n## Transcript\n'+'\n\n'.join(PICKUPS)


def record():
    if VOICE!='Charon': raise SystemExit('Use TOWN_TTS_VOICE=Charon')
    take_for(PROMPT,generate=True,minimum=21)
    take_for(EXTRA,generate=True,minimum=7)


FPS,SECONDS=24,45
DRY=Path(__file__).resolve().parent/'art'/'compiler-narration.flac'
META=DRY.with_suffix('.json')
TAKES=[
    ('take-319fece0c6a36b5d.wav','c229068fa906c7cd66a1870195ac9efc0820b741cde4aaabe68ee2d05a7837bf'),
    ('take-e9a72d128a80202b.wav','1c0c40604f5d0f9f8eea4f73ee7dd131726ae062759bf99b7dd91b6040f5396e'),
]
# Source take, source start and end, position on the final timeline.
EDITS=[
    (0,0,3.38,.155),
    (0,3.68,6.22,3.74),
    (0,6.43,10.56,6.49),
    (1,0,3.21,10.79),
    (0,13.34,16.22,14.21),
    (0,16.86,19.68,17.38),
    (1,3.50,7.10,20.42),
    (1,7.40,10.70,24.21),
    (0,24.09,26.94,27.82),
    (0,27.39,29.74,31.06),
    (0,29.95,34.04,33.66),
    (0,34.45,36.70,38.00),
    (0,37.16,40.07,40.68),
]
WORDS=TEXT[:3]+PICKUPS[:1]+TEXT[4:6]+PICKUPS[1:3]+TEXT[7:]
LINES=[(at,round(at+b-a,4),'Charon',word)
       for (take,a,b,at),word in zip(EDITS,WORDS,strict=True)]
CAPS=[*LINES[:2],(6.49,8.47,None,'A compiler turns the code you write'),
      (8.47,10.62,None,'into instructions your computer runs.'),
      *LINES[3:6],(20.42,22.45,None,'The old version saved the answer to memory,'),
      (22.45,24.02,None,'then read it straight back.'),*LINES[7:9],
      (31.06,31.90,None,'Same bridge.'),(32.05,33.41,None,'Four instructions.'),
      (33.66,35.52,None,'Then we tried a different program.'),
      (35.78,37.75,None,'How many stamps does this letter need?'),
      LINES[-2],(40.68,42.06,None,'One change to the compiler.'),
      (42.17,43.70,None,'Two programs got the benefit.')]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def edit():
    audio=[]
    for name,checksum in TAKES:
        f=BUILD/'narration'/name
        if digest(f)!=checksum: raise ValueError('Review the new recording before editing')
        x,hz=sf.read(f)
        if hz!=RATE: raise ValueError('Check sample rate')
        audio.append(signal.sosfilt(signal.butter(2,65,btype='highpass',fs=RATE,output='sos'),x))
    out=np.zeros(RATE*SECONDS)
    for take,a,b,at in EDITS:
        x=audio[take][round(a*RATE):round(b*RATE)].copy()
        energy=x[:len(x)//480*480].reshape(-1,480).std(axis=1)
        x=.80*np.tanh(x*.187/(.80*np.percentile(energy,78)))
        x[:50]*=np.linspace(0,1,50)
        x[-144:]*=np.linspace(1,0,144)
        first=round(at*RATE)
        out[first:first+len(x)]=x
    sf.write(DRY,out,RATE,subtype='PCM_24')
    META.write_text(json.dumps(dict(voice='Charon',model=MODEL,takes=TAKES,
        sha256=digest(DRY),edits=EDITS,lines=WORDS),indent=2)+'\n')


def performance():
    meta=json.loads(META.read_text())
    if digest(DRY)!=meta['sha256'] or meta['lines']!=WORDS or meta['edits']!=[list(e) for e in EDITS]:
        raise ValueError('Performance does not match the edit')
    x,hz=sf.read(DRY)
    if hz!=RATE or len(x)!=RATE*SECONDS: raise ValueError('Check timeline')
    return x


if __name__=='__main__':
    p=argparse.ArgumentParser()
    group=p.add_mutually_exclusive_group()
    group.add_argument('--record',action='store_true')
    group.add_argument('--edit',action='store_true')
    args=p.parse_args()
    if args.record: record()
    elif args.edit: edit()
    else: print(len(performance())/RATE,'seconds')
