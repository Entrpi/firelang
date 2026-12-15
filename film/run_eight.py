"""Render the agent cut of Eleven Minutes Late. Run both Fire checks before each edit."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
WORK=Path(os.environ.get('LATE_WORK',ROOT/'.fire-build/late')).resolve()
os.environ['FILM_WORK']=str(WORK)
from run_late import JOBS, OUT, programs, run
from eight_replay import record, replay, OUTPUT
import eight_voice as voice
from late_check import verify

MOVIE=OUT/'Eleven-Minutes-Late-Agents.mp4'


def build(reuse):
    WORK.mkdir(parents=True,exist_ok=True)
    voice.performance()
    record()
    if not (OUT/'routes.json').exists():
        run(sys.executable,'-B','film/sim.py',WORK/'native')
    if not (OUT/'proof.json').exists():
        run(sys.executable,'-B','film/route.py')
    if not reuse:
        programs()
        for name,*opts in (*JOBS,('eight_model',)):
            print('Rendering',name,flush=True)
            run(sys.executable,'-B','film/'+name+'.py',*opts)
    from eight_score import score,MIX
    from eight_cut import typeset,frame,TIMES
    from render import encode,preview
    typeset()
    score()
    def picture(t):
        i=round(t*voice.FPS)
        if i%120==0: print('Compositing',i,'of',voice.FPS*voice.SECONDS,flush=True)
        return frame(t)
    encode(MOVIE,MIX,voice.SECONDS,picture,voice.SUBS)
    preview(MOVIE,voice.SECONDS,MOVIE.with_suffix('.jpg'),TIMES)
    excerpt(MIX)


def excerpt(mix):
    dest=MOVIE.with_name('Fire-Agent-Ending.mp4')
    tmp=dest.with_suffix('.tmp.mp4')
    run('ffmpeg','-v','error','-y','-ss','31','-i',MOVIE,'-ss','31','-i',mix,
        '-map','0:v:0','-map','1:a:0','-c:v','libx264','-crf','15','-preset','fast',
        '-threads','6','-movflags','+faststart','-c:a','aac','-b:a','192k',
        '-metadata','title=Fire — Arthur’s route',tmp)
    tmp.replace(dest)


def check():
    import cv2 as cv
    import numpy as np
    if replay()!=json.loads(OUTPUT.read_text()):
        raise ValueError('Compiler output differs from the filmed example')
    verify(MOVIE,voice)
    cap=cv.VideoCapture(str(MOVIE),cv.CAP_FFMPEG)
    pairs=[(3,19),(37,102),(140,264),(277,305),(311,351),(360,405),(410,454),
           (458,512),(517,544),(549,580),(585,626),(635,688),(694,735),
           (754,799),(824,920),(955,1020),(1057,1086),(1091,1150),
           (1245,1294),(1324,1402)]
    selected={n for pair in pairs for n in pair}
    images={}
    try:
        for i in range(voice.FPS*voice.SECONDS):
            ok,a=cap.read()
            if not ok or a.shape!=(1080,1920,3): raise ValueError(f'Decode failed on frame {i}')
            if i in selected:
                images[i]=cv.resize(a[:891],(480,223),interpolation=cv.INTER_AREA)
        if cap.read()[0] or a.max()>6: raise ValueError('Check fade out')
    finally:
        cap.release()
    for i,j in pairs:
        delta=cv.absdiff(images[i],images[j]).max(axis=-1)
        if np.count_nonzero(delta>20)<delta.size*.003:
            raise ValueError(f'Check movement at frames {i} to {j}')
    # Measure the luminance of the traced route above the bridge and over it.
    from eight_model import projection
    for i,k,choice in [(1020,26,0),(1150,55,1)]:
        values=[]
        for way in projection(k):
            x,y=np.rint(way[len(way)//2]/4).astype(int)
            values.append(int(images[i][y-5:y+6,x-4:x+5,2].max()))
        if values[choice]<200 or values[choice]<values[1-choice]+30:
            raise ValueError(f'Check route at frame {i}: {values}')
    print('Decoded the full film. Checked',len(pairs),'motion pairs and both routes.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--reuse-frames',action='store_true')
    mode.add_argument('--check-only',action='store_true')
    args=p.parse_args()
    if not args.check_only: build(args.reuse_frames)
    check()
    print(MOVIE)
