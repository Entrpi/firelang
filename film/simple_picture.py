"""Two Lights. Keep the source fixed, vary the translator, then return to the bridge."""
from functools import lru_cache
from math import sin,pi
import numpy as np
import cv2 as cv

from stage import S,W,H,pt,ease,soft,caption,dust,nr,gain,text,camera,BUILD
from evo_cut import IVORY,GOLD,MINT,typeset,live,gen,black,moth,frame as opening,plate,logo,glint
from eight_cut import line
from compiler_picture import beam
from late_cut import flurry
from valley3d import air
from render import sheet
from simple_sound import FIRST,WORK,CAPS
from simple_bridge import END,START,FPS,NAME

BEFORE=live()['summary']['before']
AFTER=live()['summary']['after']
SCORES=[item['total'] for item in gen(1)['candidates']]
WIN=SCORES.index(min(SCORES))
SAMPLE=[.12,1.92,5.86,7.66,9.29,10.99,12.51,13.85,15.6,16.97,18.16,19.98,
        21.62,22.9,24.15,25.69,27.85,28.76,29.85,30.99,32.98,34.58,35.05,
        36.24,37.29,38.55,40.33,42.4]


def tick(im,x,y,k,r=12):
    if k<=0: return
    a=np.float32([(x-r,y),(x-.28*r,y+.63*r),(x+1.17*r,y-r*.8)])
    length=2*k
    n=int(length)
    path=list(a[:n+1])
    if n<2: path.append(a[n]+(a[n+1]-a[n])*(length-n))
    cv.polylines(im,[np.int32(np.array(path)*S)],False,(188,242,143),max(4,round(r*.57)),cv.LINE_AA)


@lru_cache(1)
def dim_center():
    y,x=np.ogrid[0:H,0:W]
    d=((x/W-.5)/.228)**6+((y/H-.41)/.38)**6
    return np.repeat((1-.83*np.exp(-d))[:,:,None],3,axis=2).astype('f')


def town(t):
    if t<10.32:
        k=round(t*FPS)-199+20
        im=air(nr('valley3d',k),cv.imread(str(BUILD/'valley3d'/f'depth{k:03}.png')),k/FPS)
        return flurry(im,t,-87)
    n=round((t-10.32)*FPS)+36
    im=plate('evo-lanterns',n)
    cv.multiply(im,dim_center(),dst=im,dtype=cv.CV_8U)
    text(im,'7:00 PM',360,135,34,'serif',IVORY,ease(10.31,10.62,t),shadow=True)
    text(im,'Two lights on',360,193,20,'sans',GOLD,ease(11.12,11.51,t),shadow=True)
    return im


def steps(im,n,x,y,spacing,h,alpha=1,progress=1):
    for i in range(n):
        f=ease(i-.12,i+1.,progress*(n+.9))
        if f*alpha<=0: continue
        cx=x+spacing*(i-(n-1)/2)
        w=spacing*.34
        color=tuple(int(c*alpha) for c in (77,168,255))
        cv.rectangle(im,pt(cx-w,y-h*f),pt(cx+w,y+h*f),color,-1,cv.LINE_AA)
        cv.line(im,pt(cx-w,y-h*f),pt(cx+w,y-h*f),tuple(int(c*alpha) for c in (156,224,255)),2,cv.LINE_AA)


def translate(t):
    a=t-13.05
    im=plate('evo-press',round(a*FPS)%108)
    dust(im,t,29)
    text(im,'The compiler',360,37,26,'serif',IVORY,ease(.04,.32,a))
    left=ease(.48,.95,a)
    right=ease(1.92,2.32,a)
    for x,y,k in [(35,232,left),(489,680,right)]:
        y2=x+(y-x)*k
        line(im,x,172,y2,172,.55*k,2)
        q=(a/1.125+(0 if x==35 else .15))%1
        beam(im,x,172,y2,172,q,k*min(1,q*7,(1-q)*7))
    text(im,'Our code',128,126,22,'sans',IVORY,left)
    text(im,'Computer steps',591,104,19,'sans',IVORY,right)
    steps(im,BEFORE,591,142,10,7,1,ease(2.18,3.73,a))
    return im


@lru_cache(1)
def aperture():
    y,x=np.ogrid[-1:1:793j,-1:1:926j]
    return np.float32(np.clip((1-np.maximum(np.abs(x),np.abs(y)))/.19,0,1))


def machine(im,i,x,y,width,a=1):
    if a<.01: return
    img=nr('evo-press',i%108)[97:890,497:1423,:3]
    wh=(round(width*S),round(width*S*793/926))
    pic=cv.resize(img,wh,interpolation=cv.INTER_AREA)
    m=cv.resize(aperture(),wh)*a
    px,py=pt(x,y)
    px-=wh[0]//2
    py-=wh[1]//2
    dst=im[py:py+wh[1],px:px+wh[0]]
    cv.blendLinear(pic,dst,m,1-m,dst=dst)


def change(t):
    im=black(t)
    a=t-17.41
    n=round(t*FPS)
    flying=ease(18.76,19.65,t)
    land=ease(20.23,21.44,t)
    split=ease(21.76,22.46,t)
    y=180+54*flying-57*split
    text(im,'Our experiment',360,49,25,'serif',IVORY,1-ease(18.77,19.13,t))
    text(im,'An AI changes the translator',360,46,24,'serif',IVORY,ease(19.13,19.48,t)*(1-split))
    machine(im,n,360,y,339-66*flying-75*split)
    moth(im,n+6,151+209*flying,111+94*land,194-103*land,flying*(1-ease(.6,1,land)))
    if land: glint(im,360,177,98,sin(land*pi)*.84)
    return im


def rounds(t):
    im=black(t)
    n=round(t*FPS)
    a=t-22.46
    b=ease(27.59,28.37,t)
    c=ease(29.16,30.06,t)
    # These widths encode the first round of the separate selection trial.
    if t<24.53: title='Three versions'
    elif t<26.64: title='Did they get it right?'
    elif t<28.66: title='Fewest steps'
    else: title='Next round'
    text(im,title,360,42,26,'serif',IVORY)
    for i,score in enumerate(SCORES):
        side=i-WIN
        k=ease(.04,.84,a)
        x=360+222*side*k
        alpha=(k if side else 1)*(1-b if side else 1)
        h=ease(24.76+i*.31,25.05+i*.31,t)
        machine(im,n+6*side,x,168,197+(0 if side else 45*b*(1-c)),alpha)
        tick(im,x,250,h*(1-b))
        steps(im,score,x,296,5.55,6,1-b,ease(26.59,27.48,t))
        if i==WIN:
            p=ease(27.32,27.65,t)*(1-ease(29.1,29.47,t))
            text(im,'Winner',360,327-51*ease(28.24,28.65,t),23,'sans',GOLD,p)
        elif c>0:
            machine(im,n+9*side,360+222*side*c,168,197,c)
    return gain(im,1-.9*ease(30.05,30.25,t))


def bridge(t,n):
    im=plate(NAME,n-START)
    cv.multiply(im,dim_center(),dst=im,dtype=cv.CV_8U)
    # There were two real outputs, 17 and 5. Never invent intermediate measurements.
    if t<35.54:
        p=ease(30.32,30.79,t)
        text(im,'Same code',360,74,23,'sans',IVORY,p,shadow=True)
        f=ease(34,34.61,t)
        for j in range(BEFORE):
            cx=360+15.1*(j-8)
            gone=ease(33.9+(8-abs(j-8))*.075,34.12+(8-abs(j-8))*.075,t)
            keep=abs(j-8)<=2
            if keep: cx+=(j-8)*9*f
            h=(1 if keep else (1-gone))
            steps(im,1,cx,239 if keep else 239+23*gone,15.1+6*f if keep else 15.1,10*h,p*h)
        number=AFTER if f>.5 else BEFORE
        a=p*(1-sin(f*pi)**4)
        text(im,str(number),360,155,69,'serif',GOLD if f>.5 else IVORY,a,shadow=True)
        text(im,'instructions',360,291,19,'regular',IVORY,p,shadow=True)
    else:
        text(im,'7:00 PM',360,138,34,'serif',IVORY,ease(35.54,35.85,t),shadow=True)
        text(im,'Two lights on',360,193,20,'sans',GOLD,ease(37.66,37.97,t),shadow=True)
        tick(im,360,262,ease(39.48,39.97,t),17)
    return gain(im,1-.95*ease(40.76,41.03,t))


def frame(n):
    t=n/FPS
    if t<FIRST: return opening(t)
    if t<13.05: im=town(t)
    elif t<17.41: im=translate(t)
    elif t<22.46: im=change(t)
    elif n<START: im=rounds(t)
    elif n<END: im=bridge(t,n)
    else:
        im=black(t)
        logo(im,360,145,.94,ease(41,41.39,t))
        text(im,'firelang.si',360,251,21,'mono',GOLD,ease(41.22,41.77,t))
        im=gain(im,1-ease(43.47,43.99,t))
    caption(im,t,CAPS)
    return im


if __name__=='__main__':
    typeset()
    sheet((frame(round(t*FPS)) for t in SAMPLE),WORK/'proof.jpg',cols=4,w=358)
