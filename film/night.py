"""The night shift. All plotted routes come from the native executable's archive."""
from functools import lru_cache
from math import sin,cos,pi
import json
import cv2 as cv
import numpy as np
from stage import (W,H,S,OUT,HERE,MID,AMBER,CREAM,pt,u,ease,step,gain,soft,grad,camera,
                   plate,nr,paste,place,text,light,dust,lettering,trace)

run=json.loads((OUT/'routes.json').read_text())
rows,peaks,winner=run['rows'],run['peaks'],run['best']
peak=peaks[0]
parent=rows[peak+1]['parent']
xy=(np.array(run['xy'])-[66,38])*4.05+[360,202.5+9.315]
proof=json.loads((OUT/'proof.json').read_text())
sizes=[a['bytes'] for a in proof['attempts'] if 'bytes' in a]
source=(HERE/'postman.fire').read_text().splitlines()


def route(n):
    return xy[rows[n]['route']+[0]]


def cost(n):
    return f"{rows[n]['cost']:,}"


def board(t):
    return nr('atlas',round(35*ease(29.92,32.81,t)))[:,:,:3].copy()


def pin(im,x,y,t):
    r=14*(1-t)+4
    cv.circle(im,pt(x,y),round(S*r),(83,188,255),2,cv.LINE_AA)
    cv.circle(im,pt(x,y),6,(155,243,255),-1,cv.LINE_AA)


@lru_cache(5)
def painted(n):
    base=gain(board(33),.7)
    light(base,route(n),1,1.22,.93,False)
    for x,y in xy: cv.circle(base,pt(x,y),4,(171,223,255),-1,cv.LINE_AA)
    return base


def label(im,n,heading='ROUTE',alpha=1):
    text(im,heading,565,97,11,'type',AMBER,alpha)
    text(im,cost(n),565,157,57,'serif',CREAM,alpha)
    text(im,'distance units',565,200,14,'italic',CREAM,alpha)
    cv.line(im,pt(484,241),pt(646,241),(42,72,99),2,cv.LINE_AA)
    text(im,'100 / 100',565,276,18,'type',AMBER,alpha)
    text(im,'houses visited',565,303,14,'italic',CREAM,alpha)


def evolve(t):
    if t<32.9:
        im=board(t)
        approach=ease(29.92,32.73,t)
        im=camera(im,2.48-1.48*approach,294+66*approach,230-27.5*approach)
        dust(im,t,60)
        return im
    if t<35:
        im=gain(board(t),.7)
        f=u(32.9,34.7,t)
        light(im,route(0),f,1.22,1)
        for x,y in xy[:round(100*f)]: cv.circle(im,pt(x,y),5,(171,223,255),-1,cv.LINE_AA)
        return camera(im,1.18-.18*ease(32.9,34.76,t),360,202.5)
    # The map moves over so its cost is readable while mutations are replayed.
    shrink=ease(35,35.74,t)
    anim=u(35.78,39.7,step(t))
    n=round(peak*(1-(1-anim)**1.28))
    im=np.full((H,W,3),(9,10,13),np.uint8)
    view=painted(n).copy()
    if n:
        light(view,route(n-1),1,1.0,.12,False)
    pin(view,*xy[0],(t*2)%1)
    size=1-.35*shrink
    img=cv.resize(view,None,fx=size,fy=size,interpolation=cv.INTER_AREA)
    x,y=pt(2*shrink,202.5*(1-size))
    im[y:y+img.shape[0],x:x+img.shape[1]]=img
    if shrink>.86:
        label(im,n,f'ROUTE  {n:03}',ease(35.6,35.96,t))
    return im


# A geometric metaphor for a local minimum in distance, not a cost chart.
def hills(t):
    f=ease(46.48,50.96,t)
    im=plate('hills').copy()
    x=np.arange(-12,234,2)
    path=np.stack([x,191+.00228*(233-x)**2+.45*np.sin(x/6)],axis=1)
    light(im,path,ease(44.15,47.32,t),1.56)
    if t>=47.32: pin(im,233,191,(t-.32)%1)
    im=camera(im,2.17-1.16*f,198+162*f,222-19.5*f)
    dust(im,t,42)
    return im


@lru_cache(12)
def card(n):
    # Contact prints of past delivery rounds.
    im=np.full((H,W,4),(161,205,232,255),np.uint8)
    im[26:-26,26:-26,:3]=painted(n)[26:-26,26:-26]
    cv.rectangle(im,pt(218,298),pt(502,386),(18,19,22,255),-1)
    text(im,f'No. {n:03}   /   {cost(n)}',360,344,21,'type')
    return im


def archive(t):
    if t<55.46:
        im=gain(soft(plate('map'),7),.37)
        slide=ease(51.78,53.48,t)
        push=ease(54.63,55.46,t)
        focus=ease(53.32,54.2,t)
        for i,n in enumerate([12,48,87,149,peak,102,parent]):
            x,y=[(17,27),(281,16),(575,36),(63,361),(615,368),(346,389),(360,194)][i]
            if n!=parent:
                x+=95*(1-slide)
                place(im,card(n),MID,.366,x,y,7*sin(i*5),.89-.57*focus)
            else:
                y+=399*(1-slide)
                place(im,card(n),MID,.48+.096*focus+.54*push,x,y+9*push,15-17*slide+2*push)
        dust(im,t,42)
        return im
    f=u(55.46,57.61,step(t))
    if t<57.61:
        n=peak+1+round((peaks[1]-peak-1)*f)
    else:
        # Show only genuine all-time records as the other branches finish.
        end=1+round((len(peaks)-2)*u(57.61,58.64,step(t)))
        n=min(peaks[1:end+1],key=lambda k: rows[k]['cost'])
    im=np.full((H,W,3),(9,10,13),np.uint8)
    z=ease(55.46,56.05,t)
    size=.99-.34*z
    img=cv.resize(painted(n),None,fx=size,fy=size,interpolation=cv.INTER_AREA)
    x,y=pt(2*z,202.5*(1-size))
    im[y:y+img.shape[0],x:x+img.shape[1]]=img
    if t>55.94:
        label(im,n,'NEW BEST' if n==winner else 'DISTANCE',ease(55.94,56.29,t))
        text(im,'First plateau: '+cost(peak),226,327,15,'italic',CREAM,ease(56,56.6,t))
    return im


@lru_cache(1)
def codewall():
    # Actual search source replaces the streets, with no simulated terminal.
    bg=np.zeros((H,W,3),np.uint8)
    lines=[l for l in source if l and not l.startswith('--')]
    for r in range(23):
        text(bg,lines[r+28],35,11+17.5*r,12,'mono','#ecd6b4',.62,0)
    return bg


def fold(t):
    # Each roof turns into a glyph from the source, then a single envelope.
    f=ease(59.1,61.07,t)
    g=ease(61.1,62.61,t)
    im=grad(gain(board(33),.7),codewall(),f)
    im=gain(im,1-g)
    dest=route(winner)
    path=np.array([(0,0),(1,0),(1,.65),(0,.65),(0,0),(.5,.38),(1,0),(1,.65),(.62,.30),(.5,.38),(.38,.30),(0,.65),(0,0)])
    envelope=np.array([trace(path,k/100)[-1] for k in range(101)])
    envelope=(envelope-[.5,.325])*114+MID
    wave=dest.copy()
    wave[:,0]=np.linspace(50,670,len(wave))
    wave[:,1]=209+40*np.sin(np.linspace(0,4*pi,len(wave)))
    path=dest*(1-f)+wave*f
    path=path*(1-g)+envelope*g
    light(im,path,1,1.4,1,False)
    for i,(x,y) in enumerate(path[:-1]):
        if f<1:
            c=source[11+i%13].strip()
            if c: text(im,c[i%len(c)],x,y,11,'type',AMBER,f)
    return im


@lru_cache(1)
def mark():
    layer=lettering('fire',125,'logo',AMBER)
    return layer


def reveal(t):
    f=ease(62.6,63.79,t)
    sc=1-.23*ease(64.3,67,t)
    y=197-68*ease(64.3,67,t)
    im=np.full((H,W,3),(6,6,7),np.uint8)
    if f<1:
        small=fold(62.61)
        small=cv.warpAffine(small,cv.getRotationMatrix2D(pt(*MID),8*f,1-.92*f),(W,H))
        im=grad(small,im,f)
    logo=mark()
    h,w=logo.shape[:2]
    place(im,logo,(w/(2*S),h/(2*S)),sc*(.8+.2*f),360,y,0,f)
    if t<64.8:
        glint=np.zeros_like(im)
        cv.circle(glint,pt(360,202),23,(74,186,255),-1)
        im=cv.addWeighted(im,1,soft(glint,38),3.8*(1-abs(2*f-1)),0)
    # A tiny proof-gated example, intentionally distinct from the route metric.
    text(im,'Native code.   WebAssembly.   Compile-time proofs.',360,208,18,'serif',CREAM,ease(65.51,66.66,t))
    if t>68.48:
        op=ease(68.48,69.29,t)
        text(im,'type Stop := u64 where self < 8',360,261,13,'mono',AMBER,op)
        text(im,'def next(i: Stop) : Stop := (i + 1) % 8',360,284,13,'mono',CREAM,ease(69.22,70.01,t))
        for k,b in enumerate(sizes):
            txt=f'{b} B' if k==0 else f'→  {b} B'
            text(im,txt,341+k*67,326,12,'type',CREAM if k<2 else AMBER,ease(70.67+.72*k,71.06+.72*k,t))
        text(im,'WASM',276,326,12,'type',AMBER,ease(70.67,71.03,t))
    return im
