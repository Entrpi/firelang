"""Eleven Minutes Early. Composite the 3D performances and deliver a separate master."""
from functools import lru_cache
import os
from pathlib import Path
import sys
import cv2 as cv
import numpy as np
from PIL import ImageFont

import stage
from stage import (BUILD, HERE, H, W, S, ease, u, gain, grad, soft, nr, text, plate,
                   paste, camera, dust, caption)
from render import encode, preview, sheet, vignette, FPS
from eleven import LINES, MOVIE, SECONDS
from horror import rewind
from door import threshold
from rounds import journey
from toll import AUDIO, score
from valley import village

DEST = MOVIE.with_name(MOVIE.stem+'-Animated.mp4')
TIMES = (2.82,8.91,9.69,11.42,12.04,16.32,18.62,22.38,23.82,
         25.87,27.14,30.37,33.23,33.55,33.78,34.58,35.17,37.83,
         40.02,43.47,44.68,45.90,48.3,51.36)
FONTS = Path(os.environ.get('NANOFONT_TTF',HERE.parents[1]/'nanofont/fonts/ttf'))
FACE = {'type':'NanosansMono-Medium','mono':'NanosansMono-Medium','sans':'Nanosans-SemiBold',
        'italic':'Nanosans-Italic','regular':'Nanosans-Regular'}
original_font = stage.font


@lru_cache(120)
def lettering_face(family,size):
    if family not in FACE: return original_font(family,size)
    return ImageFont.truetype(str(FONTS/(FACE[family]+'.ttf')),round(size*S))


def typeset():
    stage.font = lettering_face
    stage.lettering.cache_clear()


@lru_cache(2)
def office(arthur):
    """Borrow only the set at the edges of each original portrait."""
    a=plate('reply' if arthur else 'postmaster')
    # Each half continues as a separate recessed wall behind the doll.
    left,right=(408,1502) if arthur else (535,1385)
    y0,y1=(28,964) if arthur else (50,875)
    backdrop=np.hstack([cv.resize(src,(W//2,H),interpolation=cv.INTER_CUBIC)
                       for src in (a[y0:y1,:left],a[y0:y1,right:])])
    return gain(soft(backdrop,12 if arthur else 8),.49 if arthur else .72)


def counter(t,arthur):
    # Snap only the armature to twos. The rostrum and floating dust run at 24.
    frame=round(t*FPS)
    pose=(frame-(218 if arthur else 803))//2
    figure=nr('arthur' if arthur else 'postmaster',pose)
    wall=office(arthur).copy()
    paste(wall,figure)
    if arthur:
        f=u(9.08,12.37,t)
        im=camera(wall,1.44-.312*f,338+22*ease(9.08,11.98,t),187+10*f)
        grey=cv.cvtColor(cv.cvtColor(im,cv.COLOR_BGR2GRAY),cv.COLOR_GRAY2BGR)
        im=grad(im,grey,.825)
        dust(im,t,89)
        return gain(im,.84-.65*ease(12.04,12.37,t))
    f=ease(33.43,35.23,t)
    im=camera(wall,1.13+.145*f,355+20*ease(34.88,35.23,t),198-7*f)
    dust(im,t,46)
    return im


def titles(t):
    im=np.zeros((H,W,3),np.uint8)
    if t>=46.9:
        text(im,'fire',360,158,108,'logo','#ff8b38',ease(46.9,48.12,t))
        text(im,'Write the rules. Let the route evolve.',360,244,21,'italic',
             '#ffebc9',ease(47.87,48.9,t))
        text(im,'A programming language with an experimental evolutionary compiler.',
             360,284,13.75,'regular','#edd8bf',ease(49,49.86,t))
        im=gain(im,1-ease(53.96,54.89,t))
    return im


def scene(t):
    if t<4.99: return village(t)
    if t<9.08: return rewind(t)
    if t<12.37: return counter(t,True)
    if t<33.43: return journey(t)
    if t<35.23: return counter(t,False)
    if t<45.30: return threshold(t)
    return titles(t)


def picture(t):
    im=scene(t)
    if 9.08<=t<18.03 or 33.43<=t<45.3:
        im=cv.transform(im,np.float32([[.76,.24,.15],[.09,.75,.06],[.06,.06,.71]]))
    cv.multiply(im,vignette,dst=im,scale=1/255)
    caption(im,t,LINES)
    return im


def master():
    score()
    def render(t):
        if round(t*FPS)%(FPS*5)==0: print(f'{t:.0f} / {SECONDS} s',flush=True)
        return picture(t)
    cues=LINES+[(43.48,45.91,None,'[Three knocks]')]
    encode(DEST,AUDIO,SECONDS,render,cues)
    preview(DEST,SECONDS,DEST.with_suffix('.jpg'),TIMES)


if __name__=='__main__':
    typeset()
    if '--proof' in sys.argv:
        sheet((picture(round(t*FPS)/FPS) for t in TIMES),BUILD/'composite.jpg',cols=4,w=448)
    else:
        master()
