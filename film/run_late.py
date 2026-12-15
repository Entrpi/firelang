"""Build and check the 40-second Fire short Eleven Minutes Late, offline."""
import argparse
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
WORK=Path(os.environ.get('LATE_WORK',ROOT/'.fire-build/late')).resolve()
os.environ['FILM_WORK']=str(WORK)
from run_animated import programs, run, OUT
from late_voice import SECONDS, SUBS, FPS, performance
from late_check import verify

MOVIE=OUT/'Eleven-Minutes-Late.mp4'
JOBS=(('valley3d',),('late_bike',),('late_sort',),('timepiece',),('late_run',),
      ('rounds3d','--scene','map'),('late_stoop',),('late_letter',),('late_home',))


def build(reuse):
    performance()
    OUT.mkdir(parents=True,exist_ok=True)
    WORK.mkdir(parents=True,exist_ok=True)
    # The shared shot and editing library reads these on import.
    if not (OUT/'routes.json').exists():
        run(sys.executable,'-B','film/sim.py',WORK/'native')
    if not (OUT/'proof.json').exists():
        run(sys.executable,'-B','film/route.py')
    if not reuse:
        programs()
        for name,*opts in JOBS:
            print('Rendering',name,flush=True)
            run(sys.executable,'-B','film/'+name+'.py',*opts)
    from late_score import Stage,MIX
    from late_cut import typeset,frame,TIMES
    from render import encode,preview
    typeset()
    Stage().render()

    def picture(t):
        if round(t*FPS)%(4*FPS)==0:
            print('Compositing',round(t*FPS),'of',SECONDS*FPS,flush=True)
        return frame(t)
    encode(MOVIE,MIX,SECONDS,picture,SUBS)
    preview(MOVIE,SECONDS,MOVIE.with_suffix('.jpg'),TIMES)


def motion():
    import cv2 as cv
    import numpy as np
    # Compare within shots so a change of angle cannot pass for motion.
    pairs=[(3,19),(37,102),(140,264),(277,305),(311,351),(360,405),(410,454),
           (458,512),(517,544),(549,580),(585,626),(635,688),(694,735),
           (761,823),(856,926)]
    picks={n for pair in pairs for n in pair}
    im={}
    cap=cv.VideoCapture(str(MOVIE),cv.CAP_FFMPEG)
    try:
        for n in range(SECONDS*FPS):
            ok,a=cap.read()
            if not ok or a.shape!=(1080,1920,3): raise ValueError(f'Decode failed on frame {n}')
            if n in picks:
                im[n]=cv.resize(a[:891],(480,223),interpolation=cv.INTER_AREA)
        if cap.read()[0] or a.max()>6: raise ValueError('Check last frame')
    finally:
        cap.release()
    for i,j in pairs:
        delta=cv.absdiff(im[i],im[j]).max(axis=-1)
        if np.count_nonzero(delta>20)<delta.size*.003:
            raise ValueError(f'Check movement at frames {i} to {j}')
    print('Checked motion in',len(pairs),'shots')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--reuse-frames',action='store_true',help='Edit again using local renders')
    mode.add_argument('--check-only',action='store_true',help='Verify the existing master')
    args=p.parse_args()
    if not args.check_only: build(args.reuse_frames)
    verify(MOVIE)
    motion()
    print(MOVIE)
