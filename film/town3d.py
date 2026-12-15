"""Composite the miniature sets at the delivery cadence."""
from pathlib import Path
import argparse

import cv2 as cv
import numpy as np

from animated import typeset,titles
from door3d import threshold
from eleven import LINES,MOVIE,SECONDS
from render import encode,preview,sheet,vignette,FPS
from rounds3d import journey
from stage import BUILD,caption,dust,ease,gain,grad,nr
from town_voice import MIX
from valley3d import village

FINAL=MOVIE.with_name(MOVIE.stem+'-3D.mp4')
TIMES=(2.54,8.86,9.67,11.96,14.93,16.93,18.59,22.21,23.78,
       25.82,26.83,30.41,33.26,33.5,33.69,34.38,35.18,36.25,
       38.32,39.84,43.46,44.11,45.25,51.39)


def grade(a,cool):
    # Warm enamel and skin under practical lamps, cooler shadows at the edges.
    coeff=np.float32([[1.026,.039,.046],[.026,.898,.042],[.025,.022,.868]])
    return grad(a,cv.transform(a,coeff),cool)


def act(n):
    t=n/FPS
    if n<120: return village(t)
    if n<218:
        frame=nr('regulator',n-120)[:,:,:3].copy()
        dust(frame,t,47)
        return grade(frame,.78)
    if n<297:
        frame=nr('arthur',n-218)[:,:,:3]
        mono=cv.cvtColor(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),cv.COLOR_GRAY2BGR)
        im=grade(grad(frame,mono,.83),1)
        dust(im,t,91)
        return gain(im,.82-.59*ease(12.015,12.36,t))
    if n<803: return journey(t)
    if n<846:
        frame=grade(nr('postmaster',n-803)[:,:,:3],1)
        dust(frame,t,52)
        return frame
    if n<1088:
        frame=grade(threshold(t),.69)
        dust(frame,t,28 if n<1025 else 13)
        return frame
    return titles(t)


def picture(t):
    n=round(t*FPS)
    im=act(n)
    if n<1088:
        cv.multiply(im,vignette,dst=im,scale=1/255)
        caption(im,t,LINES)
    return im


def master():
    typeset()
    def draw(t):
        if round(t*FPS)%(5*FPS)==0: print(f'{t:.0f} / {SECONDS}s',flush=True)
        return picture(t)
    encode(FINAL,MIX,SECONDS,draw,LINES+[(43.48,45.91,None,'[Three knocks]')])
    preview(FINAL,SECONDS,FINAL.with_suffix('.jpg'),TIMES)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',action='store_true')
    args=p.parse_args()
    if args.proof:
        typeset()
        sheet((picture(round(t*24)/24) for t in TIMES),BUILD/'edit.jpg',cols=4,w=448)
    else: master()
