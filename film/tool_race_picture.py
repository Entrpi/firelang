"""The comparison card, two timed strips, and the transition into the GitHub reply."""
from functools import lru_cache
from math import pi,sin
import cv2 as cv
import numpy as np

import stage
from stage import OUT,S,W,H,pt,text,caption,ease,u,gain,dust
from evo_cut import black,IVORY,GOLD,MINT,typeset,logo,moth,glint
from simple_picture import machine
from climbs_picture import mark,reply
from render import sheet
from tool_race_data import REPORT,archived
from tool_race_sound import CAPS,WORK,FPS,SECONDS

MOVIE=OUT/'Fire-02-Climbs-in-Fire.mp4'
TABLE=REPORT.with_suffix('.png')
DATA=archived()
ROWS=DATA['rows']
HERO=DATA['million']
OFFWHITE='#fff3df'
AMBER='#ff9b55'
LIGHT='#dcd4c7'
SUB='#c9beb0'
BAR=208,379
Y=[107+45*i for i in range(5)]
SAMPLES=[.76,2.83,10.13,15.5,23.85,27.01,30.93,35.51,40.21,42.67,44.65,46.94,
         48.1,49.89,50.68,51.96,53.82,55.31,57.24,58.71,59.94,61.84,63.58,64.51,
         65.18,65.98,67.84,69.27]


def hue(s):
    return tuple(int(s[i:i+2],16) for i in (5,3,1))


def words(im,s,x,y,size,family='sans',color=OFFWHITE,alpha=1,align=.5,width=None):
    if width:
        actual=stage.font(family,size).getlength(s)/S
        if actual>width: size*=width/actual
    text(im,s,x,y,size,family,color,alpha,align)


@lru_cache(1)
def surface():
    y,x=np.ogrid[0:H,0:W]
    amber=np.exp(-((x/W-.04)/.35)**2-((y/H+.1)/.52)**2)
    cool=np.exp(-((x/W-.89)/.41)**2-((y/H-.86)/.48)**2)
    grain=np.random.default_rng(147).uniform(-1.21,1.21,(H,W,1))
    return np.uint8([14,13,13]+amber[:,:,None]*[0,7,20]+cool[:,:,None]*[4,3,2]+grain)


def track(im,x,y,end,h,k,color=AMBER,progress=1,shine=0):
    a,b=pt(x,y-h*.5)
    c,d=pt(end,y+h*.5)
    length=c-a
    assert 0<=k<=1 and a<c
    cut=round(k*length*progress)
    # The full hatched track is the reference time. Fill always starts at zero.
    dst=im[b:d,a:c]
    v,w=np.ogrid[0:d-b,0:c-a]
    dst[:]=[29,29,30]
    dst[(w+v)%13<2]=[63,63,65]
    dst[[0,-1],:]=[76,76,75]
    dst[:,[0,-1]]=[76,76,75]
    if cut>0:
        dest=dst[:,:cut]
        vals=np.array(hue(color))
        ramp=.89+.11*w[:,:cut]/cut+.05*np.cos(.17*v)
        dest[:]=np.uint8(np.minimum(255,vals*ramp[:,:,None]))
        dest[:2]=np.minimum(255,vals+36)
        if shine:
            glint(im,(a+cut)/S,y,13,shine*.8)


def rule(im,y):
    cv.line(im,pt(24,y),pt(696,y),(45,44,43),2,cv.LINE_AA)


def board(t,poster=False):
    im=surface().copy()
    if not poster: dust(im,t,14)
    shift=19 if poster else 0
    y=35+shift*.55
    logo(im,72,y,.35)
    wins=5 if poster else sum(t>=50.1+.59*i for i in range(5))
    title='Five tool benchmarks' if poster else f'won {wins} of 5'
    words(im,title,139,y,24,'sans',OFFWHITE,align=0)
    words(im,'M4 Pro   ·   Median of 30 runs',694,y,15,'regular',LIGHT,align=1)
    for label,x,align in [('Task',25,0),('Time taken',293,.5),('Fire',471,1),
                          ('Blood',574,1),('vs Blood',695,1)]:
        words(im,label,x,69+shift,14,'sans',SUB,align=align)
    rule(im,82+shift)
    for i,(row,yy) in enumerate(zip(ROWS,Y,strict=True)):
        y=yy+shift
        start=50.1+.59*i
        switch=poster or t>=start
        a=1 if poster else ease(46.13+.12*i,46.52+.12*i,t)
        q=1 if poster else ease(start-.23,start+.23,t)
        color=MINT if switch else '#ff917c'
        pulse=sin(pi*q)
        if pulse>.01:
            strip=im[pt(0,y-21)[1]:pt(0,y+21)[1],pt(17,0)[0]:pt(703,0)[0]]
            cv.add(strip,(3*pulse,11*pulse,30*pulse,0),dst=strip)
        words(im,row['task'],25,y-7,16,'sans',OFFWHITE,a,0,174)
        words(im,row['tool']+'  /  '+row['other'],25,y+11,11.8,'mono',SUB,a,0)
        before,old=row['before_ms'],row['before_other_ms']
        fire,other=(row['fire_ms'],row['other_ms']) if switch else (before,old)
        full=max(before,old,row['fire_ms'],row['other_ms'])
        if a>.02:
            track(im,BAR[0],y-6,BAR[1],8,((1-q)*before+q*row['fire_ms'])/full,AMBER,a,pulse)
            track(im,BAR[0],y+6,BAR[1],6,((1-q)*old+q*row['other_ms'])/full,'#bbb8b4',a)
        words(im,f'{fire:.2f}',471,y,19,'mono',AMBER,a,1)
        words(im,f'{other:.2f}',574,y,19,'mono',OFFWHITE,a,1)
        words(im,f'{other/fire:.2f}×',695,y,21,'sans',color,a*(1-.65*pulse),1)
        rule(im,y+22)
    words(im,'Milliseconds   ·   Lower wins   ·   Synthetic inputs   ·   Startup included',
          360,333+shift,13.2,'regular',LIGHT)
    if poster:
        words(im,'Orange shows Fire time. Gray shows Blood time. Each pair shares a scale.',
              360,380,13,'regular',SUB)
    return im


def real(n,t):
    im=black(t)
    a=ease(43.36,43.75,t)
    text(im,'What happens on real code?',360,66,30,'serif',IVORY,a)
    machine(im,n,360,190,261,a)
    text(im,'Five tools. Five tests.',360,320,21,'sans',GOLD,ease(44.18,44.63,t))
    return gain(im,1-.94*ease(45.94,46.16,t))


def numbers(t):
    im=black(t)
    a=ease(56.49,56.84,t)
    text(im,'Sum one column of a million rows',360,48,27,'serif',IVORY,a)
    words(im,'Fire’s fawk   ·   M4 Pro   ·   30-run median   ·   Same input',360,87,15,'regular',SUB,a)
    for i,(label,ms,c) in enumerate([('Before',HERO['before_ms'],LIGHT),('Now',HERO['fire_ms'],AMBER)]):
        y=146+65*i
        words(im,label,124,y,22,'sans',c,a,1)
        progress=ease(56.95+i*1.32,58.10+i*.97,t)
        if a>0: track(im,149,y,541,21,ms/HERO['before_ms'],c,progress,sin(progress*pi))
        words(im,f'{ms:.3f} ms',690,y,18,'mono',c,ease(.4,.9,progress),1)
    q=ease(58.82,59.28,t)
    words(im,f"{HERO['gain']:.2f}× as fast",360,284+8*(1-q),38,'sans',MINT,q)
    words(im,'Compared with the previous Fire tool',360,324,15,'regular',LIGHT,q)
    return gain(im,1-.98*ease(60.13,60.36,t))


def program(t):
    im=black(t)
    a=ease(60.32,60.72,t)
    words(im,'The same routine in Fire',360,46,29,'serif',IVORY,a)
    words(im,'rows.txt',168,99,15,'mono',SUB,a)
    for i,s in enumerate(('north  11','south  40')):
        words(im,s,90,137+33*i,18,'mono',LIGHT,a,0)
        words(im,('21','20')[i],221,137+33*i,18,'mono',AMBER,a,0)
    words(im,'Add column 3',483,134,24,'sans',OFFWHITE,a)
    words(im,'1,000,000 rows',483,168,17,'regular',SUB,a)
    p=ease(60.94,62.65,t)
    s=DATA['demo']['source']
    code=s[:round(len(s)*p)]
    w=stage.font('mono',22).getlength(s)/S
    x=360-w/2
    if code: words(im,code,x,235,22,'mono',AMBER,a,0)
    if .001<p<1:
        tip=x+stage.font('mono',22).getlength(code)/S
        cv.line(im,pt(tip+2,223),pt(tip+2,247),hue(AMBER),4)
    run=ease(62.68,63.95,t)
    if run>0:
        cv.line(im,pt(x,262),pt(x+w*run,262),hue(MINT),3,cv.LINE_AA)
        if run<1: glint(im,x+w*run,262,12,sin(pi*run))
    result=ease(63.95,64.35,t)
    words(im,DATA['demo']['stdout'].strip(),360,306+7*(1-result),38,'mono',MINT,result)
    if .01<result<.99: glint(im,250+220*result,305,21,sin(result*pi))
    return gain(im,1-ease(66.20,66.49,t))


def next_part(t,n):
    im=black(t)
    a=ease(66.46,66.90,t)
    logo(im,360,122,.76,a)
    text(im,'Next in the thread',360,224,17,'sans',GOLD,ease(66.69,67.10,t))
    text(im,'Checking the result on GitHub',360,273,26,'serif',IVORY,ease(67.10,67.6,t))
    f=ease(66.86,68.40,t)
    for i in [-1,1]:
        moth(im,n+17*i,360+i*(328-99*f),120+7*sin(t*3+i),132,f,0 if i<0 else 1)
    return gain(im,1-ease(70.26,70.95,t))


def frame(n):
    t=n/FPS
    if t<41.54: return reply(n)
    if t<43.38:
        im=black(t)
        a=ease(41.49,41.86,t)
        mark(im,167,.99,a)
        text(im,'A proposal',360,258,21,'sans',IVORY,a)
        im=gain(im,1-ease(43.09,43.37,t))
    elif t<46.16: im=real(n,t)
    elif t<56.49:
        im=gain(board(t),ease(46.12,46.45,t)*(1-.95*ease(56.21,56.49,t)))
    elif t<60.36: im=numbers(t)
    elif t<66.49: im=program(t)
    else: im=next_part(t,n)
    caption(im,t,CAPS)
    return im


if __name__=='__main__':
    WORK.mkdir(exist_ok=True,parents=True)
    typeset()
    assert cv.imwrite(str(TABLE),board(0,True))
    sheet([frame(round(t*FPS)) for t in SAMPLES[8:]],WORK/'proof.jpg',cols=4,w=395)
