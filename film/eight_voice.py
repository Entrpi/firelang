"""The author of the route speaks for the first time after the knock."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import signal
import soundfile as sf
from town_voice import take_for, VOICE, MODEL, RATE
from late_voice import performance as story, LINES as ORIGINAL, CAPS as CAPTIONS, KNOCK, FPS
from stage import BUILD

AGENT='Charon'
SCRIPT=[
    "I wrote his route. I'm an AI agent.",
    "Another agent wrote the rule in Fire.",
    "Get there before eight.",
    "Fire sent me the exact trip my code got wrong.",
    "Eleven minutes by road. Eight sharp. Too late.",
    "I deleted one character.",
    "Now he takes the bridge. Seven fifty-nine.",
    "Fire proved he'd beat eight for every possible road time.",
    "The tool that sent me my mistake? Another agent built it.",
]
DIRECTION="""Single young British male voice. Dry, intimate studio recording. You are a young engineer confessing a mistake that could have cost someone their life. Quietly compelling, very natural, precise, human, with a soft London accent. Do not use a robotic or commercial voice. Read briskly at 172 words per minute. Pause a little at 'eight sharp'. Real dread when you say 'too late'. A little release at 'seven fifty-nine'. A tiny smile of recognition on 'another agent built it'. Keep the momentum through the end. Pronounce AI as the letters A I. Fire is the name of a programming language. Speak only the dialogue, with one second of clean silence between each paragraph for editing. No other voices, no sound effects or music."""
PROMPT='## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+'\n\n'.join(SCRIPT)


def record():
    if VOICE!=AGENT: raise SystemExit('Set TOWN_TTS_VOICE='+AGENT)
    return take_for(PROMPT,generate=True,minimum=16)


SECONDS=60
FILE=Path(__file__).resolve().parent/'art'/'eight-agent.flac'
INDEX=FILE.with_suffix('.json')
TAKE='take-08934c600922afdd.wav'
DIGEST='f3ea9e23fce4637a5099ef1c1c7d299b280a3c7a7cc542d11ad22f978e7cd852'
# Preserve the pause inside "eight sharp" and leave room for the two arrivals.
CUTS=[
    (0,2.63,31.225),(3.235,5.01,33.965),(5.80,6.94,35.92),
    (7.79,10.37,37.255),(11.12,12.61,40.01),(13.00,13.97,41.55),(14.635,15.28,42.7),
    (16.65,18.28,43.62),(19.52,20.61,45.5),(21.40,22.395,47.16),
    (23.52,26.66,48.35),(27.48,29.154,51.61),(29.83,30.976,53.67),
]
END=[(a+20,b+20,v,s) for a,b,v,s in ORIGINAL[-2:]]
CUES=[
    (31.225,33.85,AGENT,SCRIPT[0]),(33.965,35.74,AGENT,SCRIPT[1]),
    (35.92,37.06,AGENT,SCRIPT[2]),(37.255,39.835,AGENT,SCRIPT[3]),
    (40.01,43.345,AGENT,SCRIPT[4]),(43.62,45.25,AGENT,SCRIPT[5]),
    (45.5,48.155,AGENT,SCRIPT[6]),(48.35,51.49,AGENT,SCRIPT[7]),
    (51.61,54.816,AGENT,SCRIPT[8])
]
LINES=ORIGINAL[:9]+CUES+END
CAPS=[c for c in CAPTIONS if c[0]<31]+[
    (31.225,32.36,AGENT,'I wrote his route.'),
    (32.48,33.85,AGENT,"I'm an AI agent."),
    *CUES[1:4],
    (40.01,41.51,AGENT,'Eleven minutes by road.'),
    (41.55,42.54,AGENT,'Eight sharp.'),
    (42.70,43.37,AGENT,'Too late.'),
    CUES[5],
    (45.5,46.84,AGENT,'Now he takes the bridge.'),
    (47.16,48.19,AGENT,'Seven fifty-nine.'),
    CUES[7],
    (51.61,53.4,AGENT,'The tool that sent me my mistake?'),
    (53.67,54.82,AGENT,'Another agent built it.'),
    *END
]
SUBS=sorted(CAPS+[KNOCK])


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def edit():
    take=BUILD/'narration'/TAKE
    if digest(take)!=DIGEST: raise ValueError('Review new recording before editing')
    x,hz=sf.read(take)
    if hz!=RATE: raise ValueError('Expected 24 kHz mono')
    vocal=np.zeros(24*RATE)
    x=signal.sosfilt(signal.butter(2,65,btype='highpass',fs=hz,output='sos'),x)
    energy=x[:len(x)//480*480].reshape(-1,480).std(axis=1)
    x=.81*np.tanh(x*.18/(.81*np.percentile(energy[energy>.009],73)))
    for (a,b,t),level in zip(CUTS,[.82,.81,.89,1.03,1.01,1,.99,1.19,1.31,1.35,.92,1.02,1.03],strict=True):
        start=round((t-31)*RATE)
        piece=x[round(a*RATE):round(b*RATE)]*level
        piece[:72]*=np.linspace(0,1,72)
        piece[-290:]*=np.linspace(1,0,290)
        vocal[start:start+len(piece)]=piece
    sf.write(FILE,vocal,RATE,subtype='PCM_24')
    meta=dict(voice=AGENT,model=MODEL,source=TAKE,source_sha256=DIGEST,
              script=SCRIPT,marks=CUTS,sha256=digest(FILE))
    INDEX.write_text(json.dumps(meta,indent=2)+'\n')


def performance():
    meta=json.loads(INDEX.read_text())
    if (digest(FILE)!=meta['sha256'] or meta['script']!=SCRIPT or
            meta['marks']!=[list(c) for c in CUTS]):
        raise ValueError('Review the new voice edit')
    human=story()
    agent,hz=sf.read(FILE)
    if hz!=RATE or len(agent)!=24*RATE: raise ValueError('Check agent length')
    x=np.zeros(RATE*SECONDS)
    x[:31*RATE]=human[:31*RATE]
    x[31*RATE:55*RATE]=agent
    x[round(54.94*RATE):]=human[round(34.94*RATE):]
    return x


if __name__=='__main__':
    p=argparse.ArgumentParser()
    modes=p.add_mutually_exclusive_group()
    modes.add_argument('--record',action='store_true')
    modes.add_argument('--edit',action='store_true')
    args=p.parse_args()
    if args.record: record()
    elif args.edit: edit()
    else: print(len(performance())/RATE,'seconds')
