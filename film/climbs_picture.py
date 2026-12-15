"""One letter, two posts. An illustrated proposal for challenges in Fire packages."""
from functools import lru_cache
from math import pi, sin, cos
import cv2 as cv
import numpy as np

import stage
from stage import OUT,S,pt,light,ease,u,caption,dust,gain,text,paste,lettering
from evo_cut import IVORY,GOLD,MINT,typeset,black,moth,plate,logo,glint
from evo_identity import lockup
from simple_picture import tick
from late_cut import flurry
from timeline_picture import frame as original,payoff
from climbs_sound import CAPS,FPS,WORK
from render import sheet

MOVIES=[OUT/'Fire-01-Same-Code.mp4',OUT/'Fire-02-Climbs.mp4']
SAMPLES=[[.45,2.32,6,10.95,15.17,20.37,23.13,29,34.64,38.1,40.48,41.23,41.87,42.61,43.53,44.62],
         [.74,2.09,2.51,3.95,5.6,6.79,8,9.88,11.22,12.84,14.64,16.58,
          17.96,19.75,21.54,22.98,23.89,25.33,26.28,27.16,28.16,29.65,30.77,31.24,
          32.47,33.72,34.98,35.94,37.36,38.8,40.64,42.72]]
PALE='#dbc2a2'


def mark(im,y,f,opacity):
    # Keep the official pixel mark and type, with Climbs set as the subtitle.
    size=63*f
    offset=16*f
    w1=lockup(round(85*f*S)).width/S
    w2=stage.font('serif',size).getlength('Climbs')/S
    x0=360-(w1+w2+offset)/2
    logo(im,x0+w1/2,y,85*f/106,opacity)
    text(im,'Climbs',x0+w1+offset,y+2*f,size,'serif',GOLD,opacity,align=0)


def handoff(n):
    t=n/FPS
    if t<39.75: return original(n)
    if t<41.625:
        im=payoff(n,t)
    else:
        # Leave a space for the E. The reply supplies the missing letter.
        slide=ease(41.97,42.9,t)
        im=black(t)
        k=max(0,n-1025)
        opacity=ease(42.64,43.06,t)
        if opacity>0:
            im=cv.addWeighted(im,1-opacity,plate('climb-letters',k),opacity,0)
            dust(im,t,20)
        mark(im,164-105*slide,1.1-.37*slide,ease(41.58,41.93,t))
        text(im,'Next in the thread',360,275+34*slide,19,'sans',IVORY,ease(41.72,42.09,t),shadow=True)
        a=ease(42.21,42.49,t)
        y=302+34*slide+3*sin(6*t)
        if a>0:
            path=np.int32([pt(352,y-4),pt(360,y+2),pt(368,y-4)])
            cv.polylines(im,[path],False,(96*a,180*a,255*a),5,cv.LINE_AA)
        im=gain(im,1-ease(44.69,44.929,t))
    caption(im,t,CAPS[0])
    return im


def typo(n,t):
    im=plate('climb-letters',n)
    dust(im,t,26)
    text(im,'Can you spot the typo?',360,56,26,'serif',IVORY,1-ease(1.81,2.15,t))
    bright=ease(3.21,3.64,t)
    text(im,'One edit',360,54,29,'serif',GOLD,bright)
    if 2.72<t<3.1:
        glint(im,435,245,54,.73*sin(pi*u(2.72,3.1,t)))
    return gain(im,1-.85*ease(4.87,5,t))


# Word layers are typeset once. Perspective and clipping are evaluated each frame.
DICTIONARY="""wick winter ice iron golden rose lamp lighter lanterns light glow brass lantern
landscape letter lamplight learn last later flame lens frost snowfall glass lace
wings flutter warm embers kindness valley water beacon hearth pine crown path
timber watch leaf chimney river village tower trail silver roof late workshop
lampstand mist lightness gate keyhole bells flame lane amber language sparrow
lantern light lake wander moon forest feather landing window book library
twilight streets market hills search lantern ledge honey finder landscape""".split()


@lru_cache(1)
def cloud():
    rng=np.random.default_rng(1204)
    points=[]
    for j in range(6):
        for r in range(-4,5):
            for i in range(-4,5):
                x=i*119+(-1 if r%2 else 1)*28+rng.uniform(-6,6)
                y=r*39+rng.uniform(-3,3)
                points.append((rng.choice(DICTIONARY),x,y,1+j*.96+rng.uniform(-.042,.042)))
    return sorted(points,key=lambda p:-p[3])


def dictionary(t):
    im=black(t)
    q=ease(5.01,8.97,t)
    layer=np.zeros_like(im)
    for word,x,y,z in cloud():
        d=z+2.22-5.35*q
        if d<=.21: continue
        scale=1.11/d
        xx=360+(x+37*q)*scale
        yy=184+(y-9*q)*scale
        if not -100<xx<820 or not -26<yy<431: continue
        a=ease(5,5.92,t)*ease(.21,.68,d)*(1-ease(2.9,5.3,d))
        a*=.18+.58*ease(80,238,abs(yy-184)+.35*abs(xx-360))
        if a<.02: continue
        sprite=lettering(word,19,'serif',PALE)
        h,w=sprite.shape[:2]
        size=(round(w*scale),round(h*scale))
        part=cv.resize(sprite,size,interpolation=cv.INTER_LINEAR)
        paste(layer,part,xx*S-size[0]/2,yy*S-size[1]/2,a)
    cv.addWeighted(im,1,layer,.91,0,dst=im)
    done=ease(7.47,8.09,t)
    text(im,'LANTRN',360,180-60*done,41-12*done,'mono',IVORY,1-.24*done,shadow=True)
    text(im,'1,000,000',360,204,61,'serif',GOLD,done,shadow=True)
    text(im,'words',360,263,24,'sans',IVORY,done,shadow=True)
    return gain(im,1-.92*ease(10.24,10.5,t))


def contest(n,t):
    im=plate('simple-bridge',n-252+172)
    im=gain(im,.46)
    im=flurry(im,t,-16)
    both=ease(10.4,11.13,t)
    for i in [0,1]:
        x=360+(2*i-1)*94*both
        moth(im,n+i*25,x,147+8*sin(t*4+i),160+20*(1-both),both,1-i)
        text(im,'Original' if not i else 'Challenger',x,241,20,'sans',IVORY,both)
    text(im,'Who can do it faster?',360,43,26,'serif',GOLD,ease(10.45,10.89,t))
    for i in [0,1]:
        k=ease(12.09+.26*i,12.5+.26*i,t)
        text(im,'1 edit',360+(2*i-1)*94,295,26,'serif',MINT,k)
    return gain(im,1-.94*ease(13.7,14,t))


def title(t,finish=False):
    im=black(t)
    local=t-(41.54 if finish else 14)
    a=ease(-.04,.36,local)
    mark(im,168,1.03,a)
    text(im,'A proposal',360,73,20,'sans',IVORY,a)
    k=ease(.41,.85,local)
    if finish:
        text(im,'What would you speed up?',360,258,25,'serif',IVORY,k)
        text(im,'firelang.si',360,310,17,'mono',GOLD,ease(.65,1.01,local))
    else:
        text(im,'Open challenges for Fire packages',360,272,21,'sans',IVORY,k)
    return gain(im,1-ease(43.58,43.99,t) if finish else 1-.96*ease(16.76,16.99,t))


def challenge(t):
    im=black(t)
    text(im,'Open challenge',360,60,23,'sans',GOLD,ease(16.97,17.36,t))
    text(im,'Count the edits',360,136,40,'serif',IVORY,ease(17.21,17.64,t))
    a=ease(17.54,18.79,t)
    s='edit("LANTRN", "LANTERN")'
    left=360-stage.font('mono',23).getlength(s)/2/S
    if a>0: text(im,s[:round(a*len(s))],left,212,23,'mono',IVORY,align=0)
    b=ease(18.8,19.27,t)
    text(im,'Correct answer',334,287,20,'regular',PALE,b)
    text(im,'1',435,286,29,'sans',MINT,b)
    return gain(im,1-.94*ease(20.25,20.5,t))


def choice(n,t):
    im=black(t)
    a=ease(20.48,21.1,t)
    fan=ease(21.32,22.55,t)
    show=ease(22.47,22.91,t)
    text(im,'Your agent tries a shortcut',360,44,26,'serif',IVORY,1-show)
    text(im,'LANTRN   →   LANTERN',360,48,23,'mono',IVORY,show)
    drop=ease(26.54,27.24,t)
    for i,(name,num,hue) in enumerate([('Original',1,1),('Wrong shortcut',0,2),('Your version',1,0)]):
        side=i-1
        x=360+side*219*fan
        stay=(1-drop if i==1 else 1)
        opacity=a*(ease(.49,.97,fan) if i!=2 else 1)*stay
        y=144+sin(3*t+i)*4+(drop*104 if i==1 else 0)
        moth(im,n+11*i,x,y,156+100*(1-fan),opacity,hue)
        title=name if i!=1 or t>25.39 else 'Other entry'
        text(im,title,x,217,18,'sans',IVORY,opacity*fan*(1-ease(25.2,25.39,t) if i==1 and t<=25.39 else 1))
        ans=ease(23.27+i*.65,23.58+i*.65,t)
        text(im,str(num),x,267,36,'serif',IVORY,ans*stay)
        ok=ease(25.15,25.55,t)
        if i!=1: tick(im,x,314,ok,12)
        elif ok>0:
            for sign in (-1,1):
                cv.line(im,pt(x-10,314-sign*10),pt(x+10*(2*ok-1),314+sign*10*(2*ok-1)),
                        (90*stay,101*stay,242*stay),7,cv.LINE_AA)
    return gain(im,1-.95*ease(27.28,27.46,t))


def race(n,t):
    im=black(t)
    text(im,'Same test, same computer',360,47,25,'serif',IVORY,ease(27.43,27.92,t))
    start,finish=166,593
    show=ease(27.44,27.87,t)
    for j in range(19):
        for k in [0,1]:
            val=show*(180 if (j+k)%2 else 64)
            x=finish+8*k
            y=90+11.5*j
            cv.rectangle(im,pt(x,y),pt(x+7.7,y+11.25),(val*.6,val*.8,val),-1)
    for j in (0,1):
        y=139+118*j
        text(im,('Original','Yours')[j],79,y,18,'sans',IVORY,show)
        r=u(28.39,31.11-.58*j,t)
        p=r*r*(3-2*r)*.48+r*.52
        x=start+p*(finish-start)
        trail=[(xx,y+5*sin((xx-start)*pi/105)) for xx in np.linspace(start,finish,81)]
        light(im,trail,p,1.,.79,False)
        moth(im,n+j*12,x,y+5*sin((x-start)*pi/105),119,show,1-j)
        if j and p==1:
            k=ease(30.53,30.91,t)
            text(im,'Winner',431,y-35,20,'sans',MINT,k)
            tick(im,493,y-36,k,9)
    return gain(im,1-.88*ease(31.41,31.64,t))


def inherit(n,t):
    # Pull out across the town to follow the improvement to its next user.
    k=119-round((t-31.64)*11.7)
    im=gain(plate('valley3d',k),.41)
    im=flurry(im,t,33)
    dust(im,t,15)
    pick=ease(38.87,39.16,t)
    text(im,'Start from the last winner',360,43,27,'serif',IVORY,1-ease(38.55,38.84,t),shadow=True)
    text(im,'You choose when to switch',360,43,27,'serif',IVORY,pick,shadow=True)
    nodes=[(132,236,31.64,'Your agent',0),(360,179,33.67,'My agent',1),(588,123,37.07,'Next challenger',2)]
    for i,(x,y,at,label,tint) in enumerate(nodes):
        visible=ease(at-.04,at+.37,t)
        if i:
            px,py=nodes[i-1][:2]
            f=ease(at-1.02,at+.02,t)
            arc=[(px+58+(x-px-116)*v,py+(y-py)*v-18*sin(pi*v)) for v in np.linspace(0,1,51)]
            light(im,arc,f,1.3,.97)
        moth(im,n+i*13,x,y+4*cos(t*4+i),142+29*visible,visible,tint)
        text(im,label,x,y+68,18,'sans',IVORY,visible,shadow=True)
        if i==0 and pick>0:
            text(im,'In your app',x,137,18,'sans',MINT,pick,shadow=True)
            tick(im,x,173,ease(39.42,39.82,t),10)
    return gain(im,1-.94*ease(41.29,41.54,t))


def reply(n):
    t=n/FPS
    if t<5: im=typo(n,t)
    elif t<10.5: im=dictionary(t)
    elif t<14: im=contest(n,t)
    elif t<17: im=title(t)
    elif t<20.5: im=challenge(t)
    elif t<27.46: im=choice(n,t)
    elif t<31.64: im=race(n,t)
    elif t<41.54: im=inherit(n,t)
    else: im=title(t,True)
    caption(im,t,CAPS[1])
    return im


if __name__=='__main__':
    typeset()
    WORK.mkdir(exist_ok=True,parents=True)
    for i,pic in enumerate((handoff,reply)):
        sheet((pic(round(t*FPS)) for t in SAMPLES[i]),WORK/f'proof{i}.jpg',cols=4,w=360)
