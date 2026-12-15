"""Narration for the launch cut. Only --takes contacts the speech service."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from town_voice import MODEL, VOICE, RATE, take_for, pace

HOOK = [
    "Our postman died thirty-seven years ago.",
    "Every night, he finds a shorter way to my door.",
    "Introducing Fire.",
]
BRIDGE = [
    "A programming language built by agents, for agents.",
    "You set the rule.",
    "After the last house, go back to the first.",
    "An agent tries a shortcut.",
    "Fire catches the mistake.",
    "The agent tries again.",
    "This time, Fire proves the rule still holds.",
]
CODA = ["Every house, exactly once.", "Even yours."]
WORDS = HOOK+BRIDGE+CODA
# The original session supplies the whispered opening and the matching close.
SESSION = HOOK+[
    "A programming language with an experimental evolutionary compiler.",
    "Our program tested over a thousand routes.",
    "One rule.",
]+CODA
DIRECTION = """A film trailer in two acts. One English woman throughout, older postmistress, low warm slightly grainy register, natural British accent, alone in a recording booth. Intimate studio quality, crisp consonants. Read only the transcript. Treat each paragraph as its own clean dialogue take separated by at least one full second of silence. No music, effects or other voices.

Start in a close, frightened, breathy half-whisper, as if someone is listening at the door. Speak the first two lines quickly, privately, with deadly seriousness. A breath catches on 'my door'. Then a clean pause.

On 'Introducing Fire' change instantly to calm and confident, in the same woman's voice. Let 'Fire' land clearly, as the name of a product. Continue at a brisk, conversational pace, articulating the words 'experimental evolutionary compiler' precisely. Dry wit with an edge of unease. 'One rule' is firm. Take a breath after 'every house'. For the last two words, 'Even yours', come very close and drop back to a chilling, conspiratorial whisper. Stop. No extra words."""
PROMPT = '## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+'\n\n'.join(SESSION)

READ = """An intimate studio recording. The same older English village postmistress throughout. Natural British accent, slightly grainy lower register. Warm, dry intelligence, restrained and direct. Calm, confident reveal after a horror cold open. The product name Fire is one clear word. On the opening sentence, give the first 'agents' and the second 'agents' equal weight, a beat between them. Keep moving at a brisk conversational pace, about 150 words per minute. On 'after the last house' she is giving precise directions. Let yourself enjoy the line 'Fire catches the mistake'. The last line lands with quiet certainty, slowing down a little. Give each paragraph one second of clean silence on both sides for the film edit. Speak only the transcript, exactly as written. One woman, no music or sound effects."""
SECOND = '## Voice direction\n'+READ+'\n\n## Transcript\n'+'\n\n'.join(BRIDGE)

SECONDS = 38
CODA_TIME = 33
STEM = Path(__file__).resolve().parent/'art'/'visitor-gacrux.flac'
REVIEW = STEM.with_suffix('.json')
SOURCES = ['de495e727236a15c9ac4fd7b4b7ce45fe31beccd8d987f58bc679cb1051bea19',
           '328e68589cf52d1f0acfa2ab4900b40145c7e062432d3b80fc3d4b4c5dc5693c']
# Session, source in/out, destination in/out, playback rate. Only the clean
# dialogue at the end of the second recording belongs in the film.
MARKS = [
    (0, .085, 4.04,    .26, 4.06, 1.055),
    (0, 4.79, 8.03,   4.22, 7.54, 1.00),
    (0, 8.85,10.32,   9.60,11.17,  .96),
    (1,57.55,61.45,  11.32,15.15, 1.04),
    (1,61.79,62.96,  15.32,16.57, 1.00),
    (1,63.41,66.25,  16.76,19.73, 1.00),
    (1,66.70,68.51,  20.02,21.92, 1.00),
    (1,68.84,71.09,  22.11,24.41, 1.00),
    (1,71.71,73.07,  24.64,26.33,  .93),
    (1,73.42,77.04,  26.70,30.30, 1.025),
    (0,20.32,22.71,  30.49,32.97, 1.00),
    (0,23.25,24.49,  33.37,34.78,  .96),
]
LINES = [(a,b,VOICE,line) for (_,_,_,a,b,_),line in zip(MARKS,WORDS,strict=True)]
SRT = sorted(LINES+[(7.57,9.37,None,'[A hinge creaks, then a sharp shriek]'),
                    (34.99,35.84,None,'[A knock, very close]')])


def edit():
    takes=[take_for(p) for p in (PROMPT,SECOND)]
    if [hashlib.sha256(t.read_bytes()).hexdigest() for t in takes]!=SOURCES:
        raise SystemExit('Review source marks for this new performance first.')
    raw=[sf.read(t) for t in takes]
    if any(sr!=RATE for x,sr in raw): raise ValueError('Expected 24 kHz dry recordings')
    sr=RATE
    v=np.zeros(SECONDS*sr)
    hp=signal.butter(2,62,fs=sr,output='sos',btype='highpass')
    cues=[]
    for k,(session,lo,hi,a,b,rate) in enumerate(MARKS):
        x=signal.sosfilt(hp,raw[session][0][round(lo*sr):round(hi*sr)])
        if rate!=1: x=pace(x,rate)
        rms=np.sqrt(np.mean(x[:len(x)//480*480].reshape(-1,480)**2,axis=1))
        target={0:.151,1:.157,2:.19,11:.142}.get(k,.177)
        x=.77*np.tanh(x*target/(.77*np.percentile(rms,78)))
        x[:110]*=np.linspace(0,1,110)
        x[-650:]*=np.linspace(1,0,650)
        start=round(sr*a)
        if start+len(x)>round(sr*b): raise ValueError(WORDS[k])
        v[start:start+len(x)]=x
        cues.append(dict(take=session,in_point=lo,out_point=hi,start=a,end=round(a+len(x)/sr,4),
                         speed=rate,words=WORDS[k]))
    sf.write(STEM,v,sr,subtype='PCM_24')
    review=dict(model=MODEL,voice=VOICE,sources=SOURCES,cues=cues,
                marks=MARKS,sha256=hashlib.sha256(STEM.read_bytes()).hexdigest())
    REVIEW.write_text(json.dumps(review,indent=2)+'\n')
    print(STEM)


def dry():
    data=json.loads(REVIEW.read_text())
    if ([item['words'] for item in data['cues']]!=WORDS or
        [tuple(mark) for mark in data['marks']]!=MARKS or
        hashlib.sha256(STEM.read_bytes()).hexdigest()!=data['sha256']):
        raise ValueError('Recording and timed transcript disagree')
    x,sr=sf.read(STEM)
    if sr!=RATE or x.shape!=(sr*SECONDS,): raise ValueError('Unexpected stem format')
    return x


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group()
    g.add_argument('--takes',action='store_true')
    g.add_argument('--edit',action='store_true')
    args=p.parse_args()
    if args.takes:
        for prompt in (PROMPT,SECOND): take_for(prompt,generate=True,minimum=9)
    elif args.edit: edit()
    else: print(len(dry())/RATE,'seconds',STEM)
