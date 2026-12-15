"""The Visitor. The same eight numbered houses carry the rule and the proof."""
from functools import lru_cache
from math import cos, pi, sin
import json

import cv2 as cv
import numpy as np

from agent_route import DEST
from animated import typeset
from loopset import PINS
from stage import (W,H,S,OUT,BUILD,caption,nr,pt,soft,light,ease,gain,grad,camera,
                   dust,text,lettering,paste,place,u)
from render import sheet,vignette
from visitor_voice import LINES, SECONDS

MOVIE=OUT/'Fire-Visitor.mp4'
TIMES=(.67,2.35,3.72,4.75,5.81,6.95,7.86,8.25,8.92,10.09,10.84,14.12,
       15.55,16.85,18.1,19.31,21.64,23.51,26.46,28.68,31.48,33.81,34.87,36.96)
ORANGE='#ff822e'
IVORY='#ffefd3'
DIM='#ceae86'
PAPER=np.array(PINS,dtype=float)/S
RNG=np.random.default_rng(785)
SPARKS=RNG.random((128,5))


def raw(name,n):
    return nr(name,n)[:,:,:3].copy()


def hook(i):
    t=i/24
    if i<30:
        a=raw('door-knock',i)
        j=.011*max(0,1-abs(i-2)/5)+.007*max(0,1-abs(i-13)/5)
        a=camera(a,1.04+j,359+j*130*sin(i*2.6),210+j*213*cos(i*2.6),-.42)
        dust(a,t,40)
        return gain(a,.91)
    if i<98:
        a=raw('ghost',i-30)
        dust(a,t,28)
        return a
    if i<126:
        # Crane past the radio mast. The green door is the last stop.
        a=nr('valley3d',16+3*(i-98)).copy()
        from valley3d import air
        k=16+3*(i-98)
        z=cv.imread(str(BUILD/'valley3d'/f'depth{k:03}.png'))
        return air(a,z,k/24)
    if i<160:
        a=raw('rounds-map',32+3*(i-126))
        dust(a,t,36)
        return a
    if i<220:
        return raw('visitor',i-160)
    return np.zeros((H,W,3),np.uint8)


@lru_cache(1)
def background():
    y,x=np.mgrid[-1:1:H*1j,-1:1:W*1j]
    field=np.exp(-3.8*(x*x+.42*y*y))
    return np.uint8(3+field[:,:,None]*[7,9,17])


def ash(im,t,phase,glow):
    for a,b,c,d,q in SPARKS:
        v=(b+.25*phase+.12*q*t)%1
        x=.5+(a-.5)*(.35+.96*phase)+.015*sin(t*2+q*5)
        y=1-v
        scale=glow*max(0,4*y*(1-y))**2*(.17+.83*c)*(.7+.3*sin(t*4+q*6))
        if scale<.04: continue
        cv.line(im,(round(x*W),round(y*H)),(round(x*W+q*2),round(y*H-2-4*d)),
                (38*scale,123*scale,255*scale),1+(q>.86),cv.LINE_AA)


@lru_cache(1)
def mark():
    return lettering('fire',128,'logo',ORANGE)


def logo(im,x,y,scale,alpha,fire):
    sprite=mark()
    h,w=sprite.shape[:2]
    if fire>0:
        sparks=np.zeros_like(im)
        place(sparks,sprite,(w/(2*S),h/(2*S)),scale,x,y,0,alpha)
        cv.addWeighted(im,1,soft(sparks,37),.58*fire,0,dst=im)
    place(im,sprite,(w/(2*S),h/(2*S)),scale,x,y,0,alpha)


def brand(t,end=False):
    d=t-(35 if end else 9.55)
    ignite=ease(.22,.60,d) if end else ease(.78,1.05,d)
    im=background().copy()
    pulse=np.exp(-((d-(.42 if end else 1))/.24)**2)
    ash(im,t,ease(0,2.6,d),(.5+.5*pulse)*ignite)
    if end:
        logo(im,360,168,.83+.052*ease(0,2.5,d),ignite,pulse)
        text(im,'Built by agents, for agents.',360,272,23,'italic',IVORY,ease(.49,.91,d))
        return gain(im,ease(0,.29,d)*(1-ease(2.52,2.97,d)))
    intro=ease(0,.28,d)*(1-ease(1.72,2.18,d))
    text(im,'Introducing',360,200-92*ease(.49,1.04,d),24,'italic',IVORY,intro)
    f=ease(1.62,2.39,d)
    logo(im,360,211-75*f,.92-.142*f+.084*pulse,ignite,pulse)
    text(im,'A programming language',360,230,20,'regular',IVORY,ease(1.8,2.41,d))
    text(im,'built by agents, for agents.',360,272,27,'italic',ORANGE,ease(2.72,3.28,d))
    return gain(im,ease(0,.19,d)*(1-ease(5.12,5.45,d)))


@lru_cache(1)
def result():
    original,bad,fixed=json.loads(DEST.read_text())['proposals']
    if bad['counterexample']!='counterexample: i = 7' or fixed['cycle'][-1]!=0:
        raise RuntimeError('New route result needs a new edit')
    return original,bad,fixed


def pin(im,k,pos,lit,size,red=False):
    x,y=pos
    xy=pt(x,y)
    r=round(23+13*size)
    color=(62,78,255) if red else (43,140,255)
    cv.circle(im,xy,r+1,(13,16,20),-1,cv.LINE_AA)
    cv.circle(im,xy,r,color if lit else (109,135,169),-1 if lit else 2,cv.LINE_AA)
    text(im,str(k),x,y,12.75+5*size,'mono','#20140b' if lit and not red else '#fff0d9')


def trace_stops(im,n,size,t):
    count=int(n)
    path=list(PAPER[:min(count+1,8)])
    if count<8:
        path.append(PAPER[count]+(PAPER[(count+1)%8]-PAPER[count])*(n-count))
    else: path.append(PAPER[0])
    if n>.01:
        light(im,path,1,2.1+size,.97)
    # A travelling glint keeps moving while the route waits for the final hop.
    if n>=7:
        progress=(t-.25)*3.08%7
        j=int(progress)
        p=PAPER[j]+(PAPER[j+1]-PAPER[j])*(progress-j)
        cv.circle(im,pt(*p),round(7+size*5),(174,245,255),-1,cv.LINE_AA)
    for k,xy in enumerate(PAPER): pin(im,k,xy,k<=n,size)
    if 19.9<=t<29.98:
        pos=PAPER[7 if t<27.8 else 0]
        phase=(t*1.28)%1
        color=tuple(c*(1-phase)**.6 for c in (70,182,255))
        cv.circle(im,pt(*pos),round(40+29*phase),color,3,cv.LINE_AA)


def reject(im,f,scale):
    a=PAPER[7]
    b=np.array([287,59])
    tip=a+(b-a)*f
    for p in np.arange(0,f,.12):
        cv.line(im,pt(*(a+(b-a)*p)),pt(*(a+(b-a)*min(f,p+.071))),(64,82,255),8,cv.LINE_AA)
    if f>.78: pin(im,8,b,True,scale,True)
    elif f>.1: cv.circle(im,pt(*tip),8,(64,82,255),-1,cv.LINE_AA)


def panel(im,t,alpha):
    original,bad,fixed=result()
    new=t>=24.48
    item=fixed if new else bad
    x=410
    text(im,'YOUR RULE',x,74,12,'mono',DIM,alpha,0)
    text(im,'next(7) = 0',x,110,25,'mono',IVORY,alpha,0)
    cv.line(im,pt(x,143),pt(664,143),tuple(alpha*c for c in (53,70,91)),2)
    text(im,'AGENT EDIT',x,172,12,'mono',DIM,alpha,0)
    # Only the body changes. Keep the type and the user's contract fixed.
    text(im,'def next(i: Stop) : Stop',x,202,14.7,'mono','#fbdab3',alpha,0)
    expr=item['body']
    count=round(len(expr)*u(24.66 if new else 20.3,25.88 if new else 20.9,t))
    code=':= '+expr[:count]
    text(im,code,x,236,22,'mono',ORANGE,alpha,0)
    if count<len(expr):
        xx=x+(lettering(code,22,'mono').shape[1]-27)/S
        cv.line(im,pt(xx,225),pt(xx,248),(73,187,255),3)
    if new:
        op=alpha*ease(27.38,27.73,t)
        text(im,'Proved    7 → 0',x,291,19,'mono','#a0f1d6',op,0)
        size=f"Wasm   {original['wasm_bytes']} → {fixed['wasm_bytes']} bytes"
        text(im,size,x,322,14,'mono',IVORY,op*ease(27.79,28.15,t),0)
    else:
        op=alpha*ease(22.16,22.36,t)*(1-ease(24.15,24.47,t))
        text(im,'Rejected   7 → 8',x,291,19,'mono','#ff7b63',op,0)
        text(im,'There is no stop 8.',x,322,14,'regular',IVORY,op,0)


def demonstration(t):
    i=round((t-15)*24)
    if i<48:
        return gain(raw('loopset',i),ease(0,5,i))
    s=ease(19.41,20.16,t)*(1-ease(29.93,30.48,t))
    last=t>=30.31
    count=7*ease(16.96,18.19,t)+ease(18.36,19.08,t)*(1-ease(19.81,20.31,t))
    count+=ease(27.31,27.91,t)
    if last: count=8*u(30.31,32.56,t)
    board=raw('loopset',47)
    trace_stops(board,count,s,t)
    if 21.84<=t<24.41: reject(board,ease(21.84,22.28,t)*(1-ease(24.14,24.41,t)),s)
    if 17<t<20.1:
        lift=ease(17.25,17.7,t)*(1-ease(19.49,19.97,t))
        text(board,'7  →  0',360,202,29,'mono',IVORY,lift,shadow=True)
    if last:
        f=ease(30.38,30.67,t)
        text(board,'HOUSES VISITED',360,181,12,'mono',IVORY,f,shadow=True)
        text(board,f'{min(8,int(count)+1)} / 8',360,220,27,'mono',IVORY,f,shadow=True)
    if s==0: return board
    im=background().copy()
    size=1-.46*s
    a=cv.resize(board,None,fx=size,fy=size,interpolation=cv.INTER_AREA)
    y=round((H-len(a))/2)
    x=round(12*s)
    im[y:y+a.shape[0],x:x+a.shape[1]]=a
    if s>.92: panel(im,t,ease(.92,1,s))
    return im


def frame(t):
    i=round(t*24)
    if i<220: a=hook(i)
    elif i<229: return np.zeros((H,W,3),np.uint8)
    elif i<360: return brand(t)
    elif i<792: a=demonstration(t)
    elif i<840:
        a=raw('whisper',i-792)
        dust(a,t,25)
    else: return brand(t,True)
    if i<30 or 98<=i<160 or i>=792: cv.multiply(a,vignette,dst=a,scale=1/255)
    if i<30:
        # Keep the shadow under the door visible.
        if t>=LINES[0][0]: text(a,LINES[0][3],360,279,16.7,'sans',IVORY,shadow=True)
    else: caption(a,t,LINES)
    return a


if __name__=='__main__':
    typeset()
    sheet([frame(round(t*24)/24) for t in TIMES],BUILD/'launch.jpg',cols=4,w=456)
