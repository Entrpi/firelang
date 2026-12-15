"""Folk-horror cut. Reuse the actual Fire route archive and miniature town."""
import sys
from math import sin, cos, exp, pi
import cv2 as cv
import numpy as np
import soundfile as sf
from eleven import DRY, KNOCKS, LINES, MOVIE, SECONDS
from night import evolve, archive, fold, hills
from puppets import map_insert, talk
from render import FPS, encode, preview, sheet, vignette
from stage import (BUILD, W, H, S, MID, CREAM, nr, text, camera, plate, dust,
                   place, ease, u, grad, gain, caption, soft, deform)
from toll import AUDIO, score

speech,sr=sf.read(DRY)
level=np.sqrt(np.mean(speech.reshape(-1,sr//FPS)**2,axis=1))
# Cloud banks at different depths drift across the valley. Work at quarter resolution.
rng=np.random.default_rng(37)
cloud=sum(cv.resize(rng.normal(size=(n,4*n)).astype('f'),(W//4,H//4),interpolation=cv.INTER_CUBIC)/n**.45 for n in (3,6,16,29))
alt=np.linspace(0,1,H//4)[:,None]
blank=np.zeros((H,W,3),np.uint8)


def village(t):
    m=ease(0,5,t)
    im=camera(plate('town'),1.04+.31*m,360,205+30*m)
    fog=np.roll(cloud,round(12*t),axis=1)+.8
    veil=np.clip(fog*np.exp(-((alt-.65)/.19)**2)*22,0,85).astype('uint8')
    layer=cv.merge([veil,gain(veil,.78),gain(veil,.55)])
    im=cv.add(im,cv.resize(layer,(W,H)))
    return gain(im,ease(0,.6,t)*(1-ease(4.39,4.98,t)))


def rewind(t):
    z=t-4.99
    frame=nr('rewind',max(0,min(47,round(z*12)))).copy()
    for n in range(1,13):
        a=n*pi/6
        text(frame,str(n),360+101*sin(a),202.5-101*cos(a),16,'bold','#211209')
    text(frame,'G. P. O.',360,152,8,'bold','#442010')
    text(frame,'1879',360,166,6,'serif','#442010')
    im=gain(soft(camera(plate('lane'),1.6,360-8*z,210),42),.22)
    place(im,frame,MID,.92+.27*ease(0,4,z),360,196,5-1.7*z)
    dust(im,t,65)
    return im


def threshold(t):
    im=plate('threshold').copy()
    if t<39:
        f=ease(35.23,38.7,t)
        dust(im,t,72)
        return camera(im,1.01+.85*f,360,203+81*f,-1*f)
    # Two shadows interrupt the line under the door; the latch shudders.
    jump=sum(1.5*exp(-19*(t-k))*cos((t-k)*63) for k in KNOCKS if k<=t)
    walk=ease(42.5,43.48,t)
    y,x=np.mgrid[:135,:240].astype('f')*3
    edge=np.maximum(y-278,0)
    a=np.exp(-((x-292+259*(1-walk)+.36*edge)/35)**4)
    b=np.exp(-((x-418+259*(1-ease(42.78,43.87,t))-.24*edge)/41)**4)
    shade=np.clip((a+b)*np.clip((y-270)/7,0,1)*.93,0,.93)
    v=cv.resize(np.uint8(255*(1-shade)),(W,H))
    im=cv.multiply(im,cv.merge([v,v,v]),scale=1/255)
    im=deform(im,[(554,55,36,34,0,3*jump),(357,53,110,21,jump,2*jump)])
    f=ease(42.62,45.31,t)
    return camera(im,1.11+.61*f,365+21*f+jump,185-55*f+jump,.25*jump)


def scene(t):
    if t<4.99: return village(t)
    if t<9.08: return rewind(t)
    if t<12.37:
        f=u(9.08,12.37,t)
        face=camera(plate('reply'),1.45-.28*f,360,160+22*f)
        grey=cv.cvtColor(cv.cvtColor(face,cv.COLOR_BGR2GRAY),cv.COLOR_GRAY2BGR)
        im=grad(face,grey,.76)
        dust(im,t,88)
        return gain(im,.76-.5*ease(11.6,12.37,t))
    if t<18.03: return map_insert(26.71+3.2*ease(13.7,18.03,t))
    if t<24.02: return evolve(29.92+10.3*u(18.03,24.02,t))
    if t<25.98: return hills(46.99+4.58*u(24.02,25.98,t))
    if t<30.99: return archive(51.78+7.3*u(25.98,30.64,t))
    if t<33.43: return fold(59.1+3.51*u(30.99,33.33,t))
    if t<35.23:
        im=talk(17.75+t-33.43,level=min(1,level[int(t*FPS)]*4.9))
        return camera(im,1.19,360,183)
    if t<38.56 or 42.68<=t<45.30: return threshold(t)
    if t<42.68:
        f=ease(38.56,42.68,t)
        im=camera(plate('warning'),1.01+.19*f,360-9*f,202-7*f,-2*f)
        return gain(im,1+.025*sin(t*19)+.021*sin(t*12))
    im=blank.copy()
    if t<46.9: return im
    logo=ease(46.9,48.12,t)
    text(im,'fire',360,158,108,'logo','#ff8b38',logo)
    text(im,'Write the rules. Let the route evolve.',360,247,22,'italic',CREAM,ease(47.87,48.9,t))
    text(im,'A programming language with an experimental evolutionary compiler.',360,292,14,'sans','#e6ccb6',ease(49,49.86,t))
    return gain(im,1-ease(53.96,54.89,t))


def picture(t):
    im=scene(t)
    # Leave practical lamplight and Fire's route warm against blue-black shadows.
    if 9.08<=t<18.03 or 33.43<=t<45.3:
        im=cv.transform(im,np.float32([[.76,.24,.15],[.09,.75,.06],[.06,.06,.71]]))
    cv.multiply(im,vignette,dst=im,scale=1/255)
    caption(im,t,LINES)
    return im


if __name__=='__main__':
    times=(2.5,8.55,10.45,16.83,19,23.38,25.42,27.79,30.51,32.13,34.13,36.57,40.87,44.72,51)
    if '--proof' in sys.argv:
        sheet((picture(t) for t in times),BUILD/'eleven-proof.jpg',w=448)
    else:
        score()
        cues=LINES+[(43.48,45.91,None,'[Three knocks]')]
        encode(MOVIE,AUDIO,SECONDS,picture,cues)
        preview(MOVIE,SECONDS,MOVIE.with_suffix('.jpg'),times)
