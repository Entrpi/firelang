"""Same Code. The same rule travels through two generations of Fire."""
from functools import lru_cache
import json
from math import sin,pi
import numpy as np
import cv2 as cv

from stage import W,H,pt,ease,u,caption,dust,nr,gain,text,BUILD,OUT
from evo_cut import IVORY,GOLD,MINT,typeset,live,gen,black,moth,frame as opening,plate,logo,glint
from eight_cut import line
from compiler_picture import beam
from late_cut import flurry
from valley3d import air
from render import sheet
from simple_picture import machine,tick,steps
from timeline_sound import (TOWN,LIGHTS,TRANSLATE,AGENT,SEARCH,REBUILD,RACE,BRIDGE_IN,
                            FINALE,FPS,WORK,CAPS,SECONDS)

MOVIE=OUT/'Fire-Same-Code.mp4'
REPORT=json.loads(MOVIE.with_suffix('.json').read_text())
BEFORE,AFTER=[REPORT['results'][i] for i in ('before','after')]
A,B=[v['median_ms'] for v in (BEFORE,AFTER)]
DELTA=round(100*(1-B/A))
COMPILES=[e for e in live()['events'] if e['event']=='compile']
LATER=(COMPILES[-1]['ms']-COMPILES[0]['ms'])/1000
SAMPLE=[.31,2.24,5.88,8.84,9.91,10.96,12.43,13.78,14.3,15.43,16.89,18.27,
        19.39,20.31,21.36,22.84,23.67,25.63,26.98,27.97,28.98,29.93,30.67,31.51,
        32.18,32.81,33.91,34.73,35.49,36.22,36.95,37.85,38.91,39.82,40.77,42.96]


def future(n,t):
    k=n-TOWN
    im=air(nr('valley3d',k),cv.imread(str(BUILD/'valley3d'/f'depth{k:03}.png')),k/FPS)
    im=flurry(im,t,-87)
    # A small comet draws a day across the sky. The camera never stops.
    fade=1-ease(12.65,13.23,t)
    h=ease(8.51,9.21,t)*fade
    j=ease(10.39,10.98,t)*fade
    text(im,'Today',161,83,35,'serif',IVORY,h,shadow=True)
    text(im,'Tomorrow',554,83,35,'serif',GOLD,j,shadow=True)
    q=ease(9.34,10.88,t)
    if q>0 and fade>0:
        p=np.linspace(0,q,70)
        x=235+208*p
        y=83-28*np.sin(pi*p)
        for i in range(1,len(x)):
            c=(75,172,255)
            lum=fade*(.68+.32*i/len(x))
            cv.line(im,pt(x[i-1],y[i-1]),pt(x[i],y[i]),[a*lum for a in c],2,cv.LINE_AA)
        glint(im,x[-1],y[-1],24,(.88+.25*sin(pi*q))*fade)
    return im


@lru_cache(1)
def between_lamps():
    y,x=np.ogrid[0:H,0:W]
    d=((x/W-.5)/.149)**8+((y/H-.425)/.32)**6
    return np.repeat((1-.84*np.exp(-d))[:,:,None],3,axis=2).astype('f')


def lamps(n,t):
    im=plate('evo-lanterns',n-LIGHTS)
    cv.multiply(im,between_lamps(),dst=im,dtype=cv.CV_8U)
    text(im,'7:00 PM',360,140,34,'serif',IVORY,ease(14,14.47,t),shadow=True)
    text(im,'Two lights on',360,195,20,'sans',GOLD,ease(14.64,15.04,t),shadow=True)
    return im


def compiler(n,t,again):
    a=(n-(REBUILD if again else TRANSLATE))/FPS
    im=plate('evo-press',round(a*FPS)%108)
    dust(im,t,29)
    title=f'{LATER:.1f} seconds later' if again else 'The compiler'
    text(im,title,360,38,27,'serif',GOLD if again else IVORY,ease(-.05,.26,a))
    left=ease(.01,.35,a) if again else ease(.32,.71,a)
    right=ease(.86,1.26,a) if again else ease(1.7,2.11,a)
    for x,y,k in [(31,230,left),(489,687,right)]:
        x2=x+(y-x)*k
        line(im,x,175,x2,175,.55*k,2)
        q=(a/1.125+(0 if x==31 else .12))%1
        beam(im,x,175,x2,175,q,k*min(1,q*7,(1-q)*7))
    text(im,'Same code' if again else 'Your code',128,84,21,'sans',IVORY,left)
    rule=REPORT['source'].split(':= ')[1].splitlines()[0]
    first,last=rule.split(' then ')
    for y,s in [(121,first),(146,'then '+last)]:
        text(im,s,128,y,16,'mono',GOLD,left)
    num=(AFTER if again else BEFORE)['instructions']
    text(im,f'{num} instructions',589,101,19,'sans',IVORY,right)
    build=ease(1.44,2.14,a) if again else ease(2.01,3.59,a)
    if build>0: steps(im,num,589,141,10,8,1,build)
    return im


def proposal(n,t):
    im=black(t)
    fly=ease(21.47,22.44,t)
    land=ease(22.74,23.96,t)
    split=ease(24.21,SEARCH/FPS,t)
    y=176+55*fly-74*split
    text(im,'Our experiment',360,44,26,'serif',IVORY,1-ease(21.81,22.13,t))
    text(im,'An AI suggests a change',360,44,25,'serif',IVORY,ease(22.13,22.45,t)*(1-split))
    machine(im,n,360,y,334-62*fly-75*split)
    moth(im,n+6,139+221*fly,108+91*land,197-105*land,fly*(1-ease(.58,1,land)))
    if land: glint(im,360,174,93,sin(land*pi)*.84)
    return im


@lru_cache(2)
def selection(index):
    record=gen(index)
    scores=[c['total'] for c in record['candidates']]
    winner=scores.index(min(scores))
    assert record['candidates'][winner]['mask']==record['winner']['mask']
    return scores,winner


def generations(n,t):
    im=black(t)
    # One switch changes at a time. All bars refer to the two training examples.
    # The held-out lamp rule stays off screen until it is recompiled.
    if t<26.36: title='Three versions of Fire'
    elif t<28.12: title='All passed 352 tests'
    elif t<30.21: title='Fewest steps'
    else: title='Next round'
    text(im,title,360,38,25,'serif',IVORY)
    next_round=t>=30.48
    scores,winner=selection(2 if next_round else 1)
    fan=ease(30.48,31.17,t) if next_round else ease(24.98,25.75,t)
    best=ease(31.81,32.29,t) if next_round else ease(29.19,29.85,t)
    choose=ease(31.64,31.95,t) if next_round else ease(28.91,29.37,t)
    zoom=best if next_round else best*(1-ease(30.08,30.48,t))
    for i in ((0,2,1) if best==0 else [j for j in range(3) if j!=winner]+[winner]):
        score=scores[i]
        side=i-1
        k=fan if side else 1
        alpha=k*(1-best if i!=winner else 1)
        x=360+220*side*fan*(1-best if i==winner else 1)
        machine(im,n+6*side,x,157,197+(0 if i!=winner else 43*zoom),alpha)
        checked=(31.09 if next_round else 26.49)+i*(.12 if next_round else .32)
        tick(im,x,239,ease(checked,checked+.22,t)*(1-best),10)
        if next_round:
            progress=ease(31.27,31.71,t)
        else:
            progress=ease(27.85,28.88,t)
        if progress>0: steps(im,score,x,276,5.43,6,1-best,progress)
        if not next_round and i==winner:
            text(im,'Winner',360,316-46*best,21,'sans',GOLD,choose*(1-ease(30.11,30.45,t)))
    return gain(im,1-.85*ease(32.12,32.29,t))


@lru_cache(1)
def shade():
    y,x=np.ogrid[0:H,0:W]
    d=((x/W-.5)/.236)**6+((y/H-.43)/.46)**6
    return np.repeat((1-.9*np.exp(-d))[:,:,None],3,axis=2).astype('f')


def timer(im,t,y,label,value,color,alpha):
    # Let the two timers run together in slow motion, each stopping at its median.
    elapsed=A*u(35.4,36.83,t)
    length=253*min(elapsed,value)/A
    text(im,label,232,y,16.5,'sans',IVORY,alpha,align=0,shadow=True)
    text(im,f'{value:.1f} ms',487,y,19,'sans',color,alpha,align=1,shadow=True)
    if length>0:
        c=tuple(int(color[i:i+2],16)*alpha for i in (5,3,1))
        cv.rectangle(im,pt(233,y+19),pt(233+length,y+26),c,-1,cv.LINE_AA)
        if value>elapsed: glint(im,233+length,y+22,16,.8)


def payoff(n,t):
    im=plate('simple-bridge',n-RACE+BRIDGE_IN)
    fade=1-ease(39.29,39.74,t)
    mask=shade() if fade>=1 else between_lamps()
    if 0<fade<1: mask=cv.addWeighted(shade(),fade,between_lamps(),1-fade,0)
    cv.multiply(im,mask,dst=im,dtype=cv.CV_8U)
    if fade>0:
        q=ease(34.9,35.25,t)*fade
        text(im,'120 million lighting checks',360,55,20,'sans',IVORY,q,shadow=True)
        timer(im,t,108,'Original Fire',A,'#ffd294',q)
        timer(im,t,179,'Evolved Fire',B,MINT,q)
        result=ease(37.08,37.59,t)*fade
        text(im,f'{DELTA}% less time',360,262+10*(1-result),31,'sans',MINT,result,shadow=True)
        text(im,'M4 Pro   ·   Median of 16 runs',360,306,14,'regular',IVORY,q,shadow=True)
    else:
        text(im,'7:00 PM',360,135,33,'serif',IVORY,ease(39.74,40.02,t),shadow=True)
        text(im,'Same two lights',360,189,21,'sans',GOLD,ease(40.19,40.43,t),shadow=True)
    return gain(im,1-.98*ease(41.31,41.62,t))


def frame(n):
    t=n/FPS
    if n<TOWN: return opening(t)
    if n<LIGHTS: im=future(n,t)
    elif n<TRANSLATE: im=lamps(n,t)
    elif n<AGENT: im=compiler(n,t,False)
    elif n<SEARCH: im=proposal(n,t)
    elif n<REBUILD: im=generations(n,t)
    elif n<RACE: im=compiler(n,t,True)
    elif n<FINALE: im=payoff(n,t)
    else:
        im=black(t)
        logo(im,360,145,.94,ease(41.58,41.99,t))
        text(im,'firelang.si',360,251,21,'mono',GOLD,ease(41.91,42.46,t))
        im=gain(im,1-ease(44.34,44.98,t))
    caption(im,t,CAPS)
    return im


if __name__=='__main__':
    WORK.mkdir(exist_ok=True,parents=True)
    typeset()
    sheet((frame(round(t*FPS)) for t in SAMPLE),WORK/'preview.jpg',cols=4,w=380)
