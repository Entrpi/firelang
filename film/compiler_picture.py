"""A change in the press. Time, numbers and marks come from the two compiler builds."""
from functools import lru_cache
from math import pi, sin, cos
import json
import cv2 as cv
import numpy as np

from animated import typeset
from stage import W,H,BUILD,OUT,S,ease,u,gain,pt,light,trace,text,caption,nr,soft,camera,dust
from visitor_picture import ash,logo,background,IVORY,ORANGE
from rounds import bead
from eight_model import projection
from eight_cut import landscape,code,FAINT,GOLD,flurry,line
from render import sheet,vignette
from valley3d import air
from compiler_trial import OUTPUT,PATCH,ROOT,digest
from compiler_voice import CAPS,FPS

MOVIE=OUT/'Fire-Compiler.mp4'
SAMPLES=(1.96,4.98,7.42,9.76,11.31,12.94,14.73,16.75,19.19,
         21.08,22.26,23.73,25.10,26.93,29.68,31.57,32.95,34.67,
         36.16,37.6,38.75,39.93,41.54,43.64)
BEFORE=11.92
AFTER=30.87
STAMPS=35.52


@lru_cache(1)
def report():
    data=json.loads(OUTPUT.read_text())
    if data['route']['output']!='route(11) = 10' or data['stamps']['output']!='stamps(25) = 2':
        raise ValueError('Review the route and postage answers')
    return data


def count(name,mode):
    return len(report()[name][mode])


@lru_cache(2)
def decision(name):
    entry=report()[name]
    src=(ROOT/entry['file']).read_bytes()
    if digest(src)!=entry['source_sha256']:
        raise ValueError('Filmed source differs from compiled input for '+name)
    body,=[s[3:] for s in src.decode().splitlines() if s.startswith(':= if ')]
    return body


def plate(name,k):
    return nr(name,k)[:,:,:3].copy()


def prologue(t):
    k=round(8+26*t)
    im=air(nr('valley3d',k),cv.imread(str(BUILD/'valley3d'/f'depth{k:03}.png')),k/FPS)
    im=gain(flurry(im,t),.50)
    im=cv.multiply(im,vignette,scale=1/255)
    logo(im,360,118,.77+.075*ease(0,3.2,t),ease(-.07,.31,t),.48)
    text(im,'A programming language for AI agents',360,214,20.5,'sans',IVORY,ease(.38,.89,t),shadow=True)
    return gain(im,(.4+.6*ease(0,.4,t))*(1-.88*ease(3.35,3.67,t)))


def beam(im,x,y,x2,y2,k,alpha=1):
    if alpha<=.001: return
    end=(x+(x2-x)*k,y+(y2-y)*k)
    layer=np.zeros_like(im)
    light(layer,[(x,y),end],1,1.3,.86,False)
    bead(layer,end,21,1.06)
    cv.addWeighted(im,1,layer,alpha,0,dst=im)


def press(t,second=False):
    start=27.71 if second else 3.68
    sec=t-start
    im=plate('compiler-press',round(sec*FPS)%108)
    dust(im,t,31)
    if not second and t<6.46:
        amount=ease(3.80,6.42,t)
        im=camera(im,1+.76*(1-amount),360,202.5-49*(1-amount))
    left=ease(.38,.89,sec) if second else ease(6.80,7.26,t)
    right=ease(1.6,2.06,sec) if second else ease(8.36,8.91,t)
    text(im,'Rebuilt compiler' if second else 'Compiler',360,47,27,'serif',IVORY,
         ease(.04,.38,sec) if second else ease(5.02,5.59,t))
    text(im,'Same code' if second else 'Your code',115,130,21,'sans',IVORY,left)
    text(im,'New instructions' if second else 'Instructions',606,130,21,'sans',IVORY,right)
    for a,b,h in [(41,225,left),(495,680,right)]:
        line(im,a,173,a+(b-a)*h,173,h*.44)
        v=(sec/1.125+(0 if a==41 else .15))%1
        beam(im,a,173,b,173,v,h*min(1,v*7,(1-v)*7))
    if not second: return gain(im,ease(3.57,3.95,t))
    return im


def instruction_row(im,n,done=1,x=360,y=315,spacing=20,total=17):
    """One mark per static instruction. Empty outlines preserve the original scale."""
    layer=np.zeros_like(im)
    for i in range(total):
        cx=x+spacing*(i-(total-1)*.5)
        half=.31*spacing
        f=ease(i-.15,i+1,done*n) if i<n else 0
        cv.rectangle(im,pt(cx-half,y-8),pt(cx+half,y+8),(43,58,79),2,cv.LINE_AA)
        if not f: continue
        color=(95*f,170*f,253*f)
        cv.rectangle(layer,pt(cx-half,y-8*f),pt(cx+half,y+8*f),color,-1,cv.LINE_AA)
        cv.line(layer,pt(cx-half+.2,y-8*f),pt(cx+half-.2,y-8*f),(147*f,221*f,255*f),2)
    cv.addWeighted(im,1,soft(layer,17),.85,0,dst=im)
    cv.add(im,layer,dst=im)


def mapped(t,new):
    # The second run follows the same bridge at the same departure time.
    a=t-(AFTER if new else BEFORE)
    k=83*u(0,2.63 if new else 5.32,a)
    im=landscape(k)
    road,bridge=[c/S for c in projection(k)]
    edge=np.zeros_like(im)
    cv.polylines(edge,[np.int32(road*S)],False,(243,196,111),5,cv.LINE_AA)
    cv.addWeighted(im,1,edge,.36 if new else .79-.53*ease(1.08,2.08,a),0,dst=im)
    progress=ease(-.31,1.12,a) if new else ease(.73,2.36,a)
    light(im,bridge,progress,2.3,1.03,False)
    pos=trace(bridge,max(.0001,progress))[-1]
    bead(im,pos,41,1.1+.11*sin(8*a))
    flurry(im,t)
    heading='Rebuilt compiler' if new else 'Original compiler'
    text(im,heading,360,31,16,'italic',GOLD,shadow=True)
    phase=ease(.79,1.08,a) if new else ease(2.19,2.48,a)
    label='Same route' if new else 'Road or bridge?'
    text(im,label,360,73,30,'serif',IVORY,1-ease(.01,.45,phase),shadow=True)
    n=count('route','after' if new else 'before')
    text(im,f'{n} instructions',360,74,34,'serif',IVORY,ease(.45,1,phase),shadow=True)
    if not new:
        alpha=1-ease(2.12,2.44,a)
        text(im,'Road   ·   11 min',360,112,16,'sans',IVORY,alpha,shadow=True)
        text(im,'Bridge   ·   10 min',360,301,16,'sans',IVORY,alpha,shadow=True)
    text(im,decision('route'),360,116,14,'mono',IVORY,
         ease(0,.26,a) if new else ease(2.45,2.76,a),shadow=True)
    if a>(.85 if new else 2.39):
        frac=u(.85,1.59,a) if new else u(2.39,3.74,a)
        instruction_row(im,n,frac,y=319)
    return im


@lru_cache(1)
def listing():
    rows=[s[1:] for s in PATCH.read_text().splitlines() if s.startswith('+') and
          not s.startswith(('+++','+--')) and len(s)>3]
    im=np.zeros((H+560,W,3),np.uint8)
    for i,row in enumerate(rows):
        code(im,row,21,15+21*i,13,GOLD if 'selectLeaf' in row else IVORY,.88,0)
    return im


def source(t,mark=logo):
    im=background().copy()
    s=ease(17.18,20.28,t)
    a=round(s*475)
    patch=listing()[a:a+H]
    cv.addWeighted(im,1,soft(patch,1.32),.129,0,dst=im)
    cv.multiply(im,vignette,scale=1/255,dst=im)
    ash(im,t,.89,.38)
    text(im,'The Fire compiler',360,128,35,'serif',IVORY,ease(17.13,17.64,t),shadow=True)
    b=ease(18.28,18.84,t)
    text(im,'Written in',310,208,23,'italic',IVORY,b,shadow=True)
    mark(im,428,202,.37,b,.6)
    code(im,'bootstrap/leaf.fire',360,294,14.5,GOLD,ease(18.78,19.22,t))
    return im


def dial(im,x,y,title,value,factor=1,power=0):
    # Brass inlay, with a hairline engraved minute scale around the edge.
    overlay=np.zeros_like(im)
    for r,c,h in [(61,(32,52,87),3),(56,(83,140,198),2),(48,(40,55,76),2)]:
        cv.circle(overlay,pt(x,y),round(r*S),c,h,cv.LINE_AA)
    for i in range(60):
        a=2*pi*i/60
        r=49 if i%5 else 46
        cv.line(overlay,pt(x+r*cos(a),y+r*sin(a)),pt(x+54*cos(a),y+54*sin(a)),
                (55,116,179),2 if i%5 else 4,cv.LINE_AA)
    if power>0:
        cv.ellipse(overlay,pt(x,y),(round(56*S),)*2,-90,0,360*power,(131,215,255),5,cv.LINE_AA)
        cv.addWeighted(overlay,1,soft(overlay,9),.79*power,0,dst=overlay)
    cv.addWeighted(im,1,overlay,factor,0,dst=im)
    text(im,title,x,y+88,20,'serif',IVORY,factor)
    if value: text(im,value,x,y,34,'serif',GOLD,factor)


def shortcut(t):
    im=background().copy()
    ash(im,t,1,.43)
    new=t>=24.12
    mode='after' if new else 'before'
    text(im,'The agent’s change' if new else 'Original compiler',360,52,21,'italic',GOLD)
    if not new:
        write=ease(21.33,22.30,t)
        read=ease(22.52,23.56,t)
        state=write-read
        dial(im,178,180,'Processor','',1,1-state)
        dial(im,542,180,'Memory','',1,state)
        line(im,240,180,480,180,.65)
        pos=178+364*state
        bead(im,(pos,180),38,.59)
        text(im,'10',pos,180,34,'serif',IVORY)
        desc='Save the answer' if t<22.51 else 'Read it back'
        text(im,desc,360,136,17,'italic',IVORY,ease(20.66,21.09,t))
        asm=report()['route'][mode][12 if t<22.51 else 13]
        code(im,asm,360,313,14,FAINT)
    else:
        a=ease(24.24,24.74,t)
        k=ease(25.12,26.32,t)
        dial(im,172,182,'Road','11',a*(1-.76*k))
        dial(im,548,182,'Bridge','10',a,k)
        text(im,'Choose',360,137,19,'italic',IVORY,a)
        line(im,238,182,482,182,a*.52)
        beam(im,248,182,481,182,k,a)
        code(im,report()['route'][mode][2],360,313,14,FAINT,a)
    return im


def stamp(t):
    a=t-STAMPS
    # Play all frames at native speed until the stamps settle.
    n=round(t*FPS)-round(STAMPS*FPS)
    k=n if n<=37 else 37+46*u(37,120,n)
    i=int(k)
    im=plate('compiler-stamps',i)
    if i<83:
        cv.addWeighted(im,1-(k-i),nr('compiler-stamps',i+1)[:,:,:3],k-i,0,dst=im)
    dust(im,t,23)
    x=554
    text(im,'Postage',x,66,30,'serif',IVORY)
    text(im,'25 grams',x,109,16,'italic',GOLD,ease(0,.39,a)*(1-ease(2.08,2.26,a)))
    code(im,decision('stamps'),x,111,13.2,GOLD,ease(2.26,2.47,a))
    show=ease(2.12,2.54,a)
    text(im,'2 stamps',x,193,34,'serif',IVORY,ease(1.36,1.55,a)*(1-ease(0,.49,show)))
    if show>0:
        old=count('stamps','before')
        n=count('stamps','after')
        new=ease(39.16,39.70,t)
        text(im,str(old),x-75,197,48,'serif',IVORY,ease(.53,1,show))
        text(im,'→',x,197,29,'sans',GOLD,show*ease(38.61,39.17,t))
        text(im,str(n),x+75,197,48,'serif',GOLD,new)
        text(im,'instructions',x,256,18,'italic',FAINT,show)
        instruction_row(im,round(old-(old-n)*new),show,x,302,13)
    return im


def finish(t):
    im=background().copy()
    ash(im,t,1,.77)
    logo(im,360,87,.62+.03*ease(40.5,44.4,t),1,.33)
    text(im,'ARM64 instructions per function',360,169,18,'regular',IVORY)
    for j,(key,name) in enumerate([('route','Route'),('stamps','Postage')]):
        y=224+j*57
        a=ease(40.62+j*.47,41.1+j*.47,t)
        text(im,name,218,y,23,'serif',IVORY,a,align=0)
        code(im,str(count(key,'before')),389,y,24,FAINT,a)
        text(im,'→',442,y,26,'sans',GOLD,a)
        code(im,str(count(key,'after')),493,y,25,GOLD,a)
    checks=report()['cases_per_compiler']
    text(im,f'Both compilers passed all {checks} tests',360,328,15,'sans',IVORY,ease(41.56,41.96,t))
    return gain(im,ease(40.5,40.87,t)*(1-ease(44.21,44.96,t)))


def frame(t):
    if t<3.67: return prologue(t)
    if t<10.74: im=press(t)
    elif t<BEFORE:
        i=round(t*FPS)-258
        im=flurry(plate('running',i),t,-810)
    elif t<17.25: im=mapped(t,False)
    elif t<20.33: im=source(t)
    elif t<27.71: im=shortcut(t)
    elif t<AFTER: im=press(t,True)
    elif t<33.55: im=mapped(t,True)
    elif t<STAMPS:
        k=round(27+(t-33.55)*31)
        im=plate('sorting',k)
    elif t<40.54: im=stamp(t)
    else: im=finish(t)
    caption(im,t,CAPS)
    return im


if __name__=='__main__':
    typeset()
    sheet((frame(round(t*FPS)/FPS) for t in SAMPLES),BUILD/'compiler-proof.jpg',cols=4,w=422)
