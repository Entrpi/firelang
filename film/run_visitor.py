"""Run the two code proposals and make The Visitor, the Fire launch short."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import cv2 as cv
import numpy as np
import soundfile as sf

ROOT=Path(__file__).resolve().parents[1]
WORK=Path(os.environ.get('TOWN3D_WORK',ROOT/'.fire-build/town3d')).resolve()
os.environ['FILM_WORK']=str(WORK)
from agent_route import verify, DEST, EXAMPLE
from run_animated import programs, run, OUT
from visitor_score import score,MIX,SR,HOME,EYE
from visitor_voice import LINES,SRT,SECONDS
from voices import subtitles

MOVIE=OUT/'Fire-Visitor.mp4'


def scenes():
    programs()
    for name,options in [('door3d',['door-knock']),('ghost',[]),('valley3d',[]),
                         ('rounds3d',['--scene','map']),('letterbox',[]),
                         ('loopset',[]),('last_word',[])]:
        print('Rendering',name,flush=True)
        run(sys.executable,'-B','film/'+name+'.py',*options)


def assemble(reuse):
    WORK.mkdir(exist_ok=True,parents=True)
    score()
    verify()
    # The shared shot library also reads the two archives for the longer film.
    if not (OUT/'routes.json').exists():
        run(sys.executable,'-B','film/sim.py',WORK/'native')
    if not (OUT/'proof.json').exists():
        run(sys.executable,'-B','film/route.py')
    if not reuse: scenes()
    from visitor_picture import typeset,frame,TIMES
    from render import encode,preview
    typeset()
    def picture(t):
        if round(t*24)%96==0: print(f'Compositing {t:.0f} of {SECONDS} seconds',flush=True)
        return frame(t)
    encode(MOVIE,MIX,SECONDS,picture,SRT)
    preview(MOVIE,SECONDS,MOVIE.with_suffix('.jpg'),TIMES)


def check():
    from hashlib import sha256
    record=json.loads(DEST.read_text())
    if record['sha256']!=sha256(EXAMPLE.read_bytes()).hexdigest():
        raise RuntimeError('The example has changed. Rerun the compiler checks.')
    with tempfile.TemporaryDirectory() as temp:
        sub=Path(temp)/'words.srt'
        subtitles(sub,SRT)
        if sub.read_bytes()!=MOVIE.with_suffix('.srt').read_bytes():
            raise RuntimeError('Unexpected caption text or timing')
        mix=Path(temp)/'mix.wav'
        score(mix)
        reference,hz=sf.read(mix,dtype='float32')
    streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams',
                                                '-of','json',MOVIE]))['streams']
    audio,=[s for s in streams if s['codec_type']=='audio']
    if (audio['channels'],int(audio['sample_rate']),float(audio['duration']))!=(2,SR,SECONDS):
        raise RuntimeError('Unexpected audio format')
    samples=subprocess.check_output(['ffmpeg','-v','error','-i',MOVIE,'-vn','-f','f32le','-'])
    track=np.frombuffer(samples,'<f4').reshape(-1,2)[:len(reference)]
    scores=[]
    for a,b,_,line in LINES:
        region=slice(round(a*hz),round(b*hz))
        corr=np.corrcoef(track[region].ravel(),reference[region].ravel())[0,1]
        if not corr>.98: raise RuntimeError('Check the mix at '+line)
        scores.append(corr)
    for hit in [EYE,HOME]:
        k=round((hit-.075)*hz)
        attack=np.flatnonzero(abs(track[k:k+6800]).max(axis=1)>.12)
        if not len(attack) or abs((k+attack[0])/hz-hit)>.005:
            raise RuntimeError(f'Sound hit not aligned at {hit}')
    if abs(track[round(9.22*hz):round(9.50*hz)]).max()>.001:
        raise RuntimeError('Check silence before Fire')
    print(len(scores),'spoken cues. Minimum correlation',round(min(scores),5))
    cap=cv.VideoCapture(str(MOVIE),cv.CAP_FFMPEG)
    pairs=[(75,84),(190,199),(199,217),(252,327),(362,405),(443,461),
           (510,548),(553,624),(624,684),(738,776),(795,813),(813,836)]
    needed=set(k for pair in pairs for k in pair)
    images={}
    try:
        if cap.get(cv.CAP_PROP_FPS)!=24: raise RuntimeError('Check frame rate')
        for i in range(24*SECONDS):
            ok,im=cap.read()
            if not ok or im.shape!=(1080,1920,3): raise RuntimeError(f'Bad frame {i}')
            if i in needed: images[i]=cv.resize(im,(480,270),interpolation=cv.INTER_AREA)
            if (220<=i<=228 or i==24*SECONDS-1) and im.max()>6:
                raise RuntimeError(f'Expected black at {i}')
        if cap.read()[0]: raise RuntimeError('Extra frames')
        for a,b in pairs:
            if (a,b)==(443,461):
                # During the wrap only the short track from 7 to 0 lights up.
                # Test that edge itself and require a rise in the red channel.
                edge=np.s_[72:103,140:248,2]
                if images[b][edge].mean()-images[a][edge].mean()<14:
                    raise RuntimeError('The track from 7 to 0 failed to light up')
            elif cv.absdiff(images[a],images[b]).mean()<1:
                raise RuntimeError(f'Check for frozen frames at {a}–{b}')
    finally:
        cap.release()
    print('Verified',24*SECONDS,'frames, sound hits and blackout.',MOVIE)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--reuse-frames',action='store_true')
    modes.add_argument('--check-only',action='store_true')
    args=parser.parse_args()
    if not args.check_only: assemble(args.reuse_frames)
    check()
