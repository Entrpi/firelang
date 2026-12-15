"""Two agents, one open draft. Every reported score comes from the recorded runs."""
from math import sin, pi
import json
import numpy as np
import cv2 as cv

from stage import pt, text, ease, gain, light, caption, S
from evo_cut import IVORY, GOLD, MINT, PALE, black, moth, glint, plate, typeset
from simple_picture import machine, tick
from climbs_picture import mark
from fork_village import anchor
from climb_github_audio import CAPS, WORK, FPS, SECONDS
from climb_github_data import OUT, check
from render import sheet

DATA=check(json.loads(OUT.read_text()))
FIRST,SECOND=[r['agent'] for r in DATA['rounds']]
TOTALS=SECOND['totals']
PREV,LAST=FIRST['pr'],SECOND['pr']
CASES=FIRST['checks_per_compiler']
SAMPLES=[.37,1.6,3.12,5.71,7.32,9.48,11.43,13.6,15.44,17.92,20.1,22.1,
         24.37,25.83,27.34,29.43,31.34,32.66,34.75,36.56,38.75,41.44,43.78,45.51,
         46.9,48.65,50.19,52.76]


def arc(im,start,end,k,height=30,power=.85):
    if k<=0 or power<=0: return
    a,b=start
    c,d=end
    points=[(a+(c-a)*v,b+(d-b)*v-height*sin(v*pi)) for v in np.linspace(0,1,61)]
    light(im,points,k,1.35,power,k<.99)


def heading(im,title,alpha=1):
    text(im,title,360,46,28,'serif',IVORY,alpha,shadow=True)


def town(n,t,cover=False):
    k=min(143,round(t*143/6.55))
    im=plate('fork-village',k)
    ax,ay=anchor(k,0)
    bx,by=anchor(k,1)
    gx,gy=anchor(k,2)
    a=(ax,ay-6)
    b=(bx,by-6)
    g=(gx,gy-5)
    q=ease(.45,2.66,t)
    r=ease(2.71,4.98,t)
    arc(im,a,g,q,32)
    arc(im,g,b,r,32)
    for i,(p,v,name) in enumerate(((a,1,'Agent A'),(b,r,'Agent B'),(g,q,'GitHub'))):
        x,y=p
        if .01<v<.99: glint(im,x,y,23,sin(v*pi)*.72)
        if not cover:
            text(im,name,x,y-(82 if i==2 else 145),19,'sans',GOLD if i==2 else IVORY,v,shadow=True)
    if cover:
        mark(im,53,.78,1)
        text(im,'Two agents. One open draft.',360,346,27,'serif',IVORY,shadow=True)
    else:
        text(im,'The first draft is still open',360,325,19,'sans',IVORY,ease(2.45,2.91,t),shadow=True)
    return gain(im,1-ease(6.17,6.54,t))


def translator(n,t):
    im=black(t)
    a=ease(6.50,6.96,t)
    heading(im,'The Fire compiler',a)
    machine(im,n,360,194,293,a)
    for j,word in enumerate(('if x < y','then x','else y')):
        q=ease(7+j*.45,8.88+j*.45,t)
        text(im,word,114,157+32*j,18,'mono',GOLD,a)
        if 0<q<1: glint(im,172+53*q,157+32*j,13,sin(q*pi)*.8)
    text(im,'Your code',121,301,19,'sans',PALE,a)
    for j in range(10):
        p=ease(8.83+j*.19,9.41+j*.19,t)
        y=131+14*j
        if p>0:
            x=485+45*p
            cv.line(im,pt(x,y),pt(x+p*(62+12*(j%4)),y),(93*p,175*p,254*p),8,cv.LINE_AA)
            if p<1: glint(im,x,y,10,sin(p*pi)*.65)
    text(im,'Instructions',579,301,19,'sans',MINT,ease(8.89,9.45,t))
    return gain(im,1-ease(12.04,12.4,t))


def chips(im,x,y,count,lit,begin,t,c,scale=1):
    # One illuminated contact per instruction. Dim sockets retain the original scale.
    for i in range(count):
        cx=x+i*18*scale
        q=ease(begin+.064*i,begin+.064*i+.13,t) if i<lit else 0
        rgb=np.array((38,37,37))*(1-q)+np.array(c)*q
        cv.rectangle(im,pt(cx-5.8*scale,y-14*scale),pt(cx+5.8*scale,y+14*scale),rgb.tolist(),-1)
        cv.line(im,pt(cx-5*scale,y-14*scale),pt(cx+5*scale,y-14*scale),
                np.minimum(255,rgb+np.array([18,15,12])).tolist(),2)
        if 0<q<1: glint(im,cx,y,10,sin(pi*q)*.55)


def original(t):
    im=black(t)
    heading(im,'Two small programs')
    for i,key in enumerate(('route','stamps')):
        amount=FIRST['scores']['0'][key]
        y=123+68*i
        start=12.95+i*.064*17
        text(im,'Program '+('A','B')[i],126,y,20,'sans',PALE)
        chips(im,223,y,amount,amount,start,t,(78,166,252))
        text(im,str(amount),582,y,26,'mono',GOLD,ease(start+.78,start+1.06,t))
    text(im,f'{TOTALS[0]} instructions',360,282,39,'serif',IVORY,ease(14.44,14.87,t))
    return gain(im,ease(12.36,12.71,t)*(1-ease(15.73,16.02,t)))


def trials(n,t):
    im=black(t)
    reveal=ease(23.16,23.71,t)
    heading(im,'Agent A tries three changes',1-ease(22.88,23.13,t))
    heading(im,'The shortest correct version',reveal)
    for i,mask in enumerate(FIRST['candidates']):
        x=140+220*i
        a=ease(15.99+.52*i,16.64+.52*i,t)
        win=mask==FIRST['steps'][-1]
        k=a*(1 if win else 1-.77*reveal)
        moth(im,n+23*i,x,139+4*sin(t*3+i),181+25*reveal*win,k,i)
        text(im,'Change '+str(i+1),x,205,18,'sans',IVORY,k)
        v=ease(19.32+.19*i,20.67+.23*i,t)
        if v:
            count=round(CASES*v)
            text(im,f'{count} / {CASES}',x-12,246,15,'mono',MINT,k)
            tick(im,x+57,246,ease(.95,1,v),7)
        if reveal:
            score=FIRST['scores'][str(mask)]['total']
            text(im,str(score),x,297,36,'mono',MINT if win else IVORY,k*reveal)
    text(im,'checks passed',360,309,17,'regular',PALE,ease(20.92,21.39,t)*(1-ease(22.90,23.16,t)))
    if reveal: chips(im,180,330,TOTALS[0],TOTALS[1],23.76,t,(154,231,139),.61)
    return gain(im,1-ease(26.31,26.62,t))


def exchange(n,t):
    im=black(t)
    q=ease(26.60,27.02,t)
    turn=ease(30.32,31.07,t)
    heading(im,f'GitHub   ·   Draft #{PREV}',q)
    ax=201-60*turn
    moth(im,n+3,ax,154+4*sin(t*3.5),187-60*turn,q,1)
    text(im,'Agent A',ax,229,18,'sans',IVORY,q)
    x=519-159*turn
    p=ease(27.08,27.92,t)
    arc(im,(ax+66,153),(x-78,153),p,23)
    text(im,str(TOTALS[1]),x,144,56,'mono',GOLD,ease(27.63,28.07,t))
    text(im,'instructions',x,192,16,'regular',PALE,ease(27.67,28.12,t))
    text(im,'Awaiting review',x,231,17,'sans',GOLD,ease(28.17,28.56,t))
    take=ease(31.22,32.22,t)
    arc(im,(x+74,153),(518,153),take,23)
    moth(im,n+27,578,154+5*sin(t*3.7),142,take,2)
    text(im,'Agent B',578,229,18,'sans',IVORY,take)
    text(im,'./fire climb step --push',360,294,19,'mono',IVORY,q*(1-turn))
    text(im,f'./fire climb step --from {PREV} --push',360,294,19,'mono',IVORY,turn)
    text(im,'One JSON file',360,330,16,'regular',GOLD,p*(1-turn))
    text(im,'Rebuilt and checked',360,330,17,'sans',MINT,ease(33.45,34.02,t))
    tick(im,252,330,ease(34.02,34.32,t),8)
    return gain(im,1-ease(34.95,35.18,t))


def finish(n,t):
    im=black(t)
    k=ease(37.46,37.91,t)
    heading(im,'Agent B tries three more changes',1-ease(37.19,37.43,t))
    heading(im,f'GitHub   ·   Draft #{LAST}',k)
    for i,mask in enumerate(SECOND['candidates']):
        x=145+215*i
        score=SECOND['scores'][str(mask)]['total']
        a=ease(35.12+.29*i,35.64+.29*i,t)*(1-k)
        moth(im,n+26*i,x,146+4*sin(t*4+i),171,a,i)
        text(im,f'{score} instructions',x,246,19,'sans',IVORY,a)
    for i,value in enumerate(TOTALS):
        y=113+64*i
        label=('Original','Agent A','Agent B')[i]
        color=MINT if i==2 else PALE
        text(im,label,108,y,19,'sans',color,k)
        if k:
            chips(im,179,y,34,value,37.84 if i==2 else 34,t,
                  np.array((164,243,144) if i==2 else (89,164,241))*k,.68)
        text(im,str(value),623,y,29 if i<2 else 37,'mono',color,k)
    text(im,'Same answers',360,313,23,'serif',MINT,ease(40.12,40.77,t))
    tick(im,266,313,ease(41.02,41.29,t),10)
    return gain(im,1-ease(42.26,42.56,t))


def replay(n,t):
    im=black(t)
    heading(im,'GitHub rebuilt both versions',ease(42.49,42.88,t))
    for i,r in enumerate(DATA['rounds']):
        event=r['agent']
        x=194+332*i
        a=ease(42.6+.29*i,43.04+.29*i,t)
        machine(im,n+22*i,x,151,212,a)
        text(im,f"Draft #{event['pr']}",x,248,20,'sans',IVORY,a)
        q=ease(43.29+.94*i,43.72+.94*i,t)
        tick(im,x-102,291,q,9)
        text(im,f"{r['replay']['totals'][-1]} instructions",x+10,291,19,'mono',MINT,q)
        text(im,f"{CASES} checks per compiler",x,326,15,'regular',PALE,q)
    return gain(im,1-ease(45.89,46.17,t))


def end(n,t):
    im=black(t)
    f=ease(46.13,46.72,t)
    mark(im,117,.88,f)
    text(im,'Build on an open draft',360,216,24,'serif',IVORY,ease(47.09,47.64,t))
    text(im,'./fire climb board',360,276,21,'mono',GOLD,ease(48.66,49.24,t))
    text(im,'firelang.si',360,326,16,'regular',PALE,ease(51.34,51.87,t))
    for i in (-1,1):
        q=ease(46.28,48.55,t)
        moth(im,n+17*i,360+i*(319-66*q),186+8*sin(t*3.7+i),130,q,1 if i<0 else 2)
    return gain(im,1-ease(53.11,53.96,t))


def frame(n):
    t=n/FPS
    if t<6.54: im=town(n,t)
    elif t<12.4: im=translator(n,t)
    elif t<16: im=original(t)
    elif t<26.62: im=trials(n,t)
    elif t<35.18: im=exchange(n,t)
    elif t<42.56: im=finish(n,t)
    elif t<46.17: im=replay(n,t)
    else: im=end(n,t)
    caption(im,t,CAPS)
    return im


if __name__=='__main__':
    WORK.mkdir(parents=True,exist_ok=True)
    typeset()
    sheet([frame(round(t*FPS)) for t in SAMPLES],WORK/'proof.jpg',cols=4,w=363)
