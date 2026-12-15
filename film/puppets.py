"""The day shift: articulated cutouts, close-ups and clock montage."""
from functools import lru_cache
from math import sin, cos, exp
import numpy as np
import cv2 as cv
import soundfile as sf
from stage import (W,H,S,TAU,MID,HERE,AMBER,CREAM,pt,u,ease,step,gain,soft,camera,
                   plate,nr,paste,place,text,light,dust,deform)


@lru_cache(2)
def key(name):
    b,g,r=cv.split(plate(name).astype('f'))
    spill=np.maximum(0,g-np.maximum(r,b))
    # Keep fine spokes and stray wool fibres. Remove green from translucent edges.
    alpha=np.clip(1.06-spill/221,0,1)
    g=np.minimum(g,np.maximum(b,r)*.87+7)
    rgb=np.stack([b,g,r],axis=2)/np.maximum(.43,alpha[:,:,None])
    a=np.dstack([np.clip(rgb,0,255),255*alpha]).astype('uint8')
    if name=='arthur':
        a=cv.copyMakeBorder(a,0,24,0,0,cv.BORDER_CONSTANT)
        for x in (210,521):
            cv.ellipse(a,pt(x,327),pt(80,80),0,71,109,(21,22,23,255),round(S*4.5),cv.LINE_AA)
    return a


def shadow(im,x,y,w,r):
    shade=np.zeros((H//4,W//4),np.uint8)
    cv.ellipse(shade,(int(x*S/4),int(y*S/4)),(int(w*S/4),5),-r,0,360,167,-1)
    k=255-cv.resize(soft(shade,3),(W,H))
    cv.multiply(im,cv.merge([k]*3),dst=im,scale=1/255)


@lru_cache(22)
def cyclist(phase):
    # Move the head, scarf, knees and crank on twos; the hubs remain pinned.
    a=phase*TAU/22
    bob=cos(2*a)
    v=deform(key('arthur')[:H],[(399,81,103,100,5*sin(a),5+5*bob),
        (302,127,103,70,2*sin(a),3*bob),(135,91,119,61,4*sin(a),10*sin(2*a)),
        (190,205,82,52,0,2*sin(a)),(368,282,50,45,-24*sin(a),18*cos(a)),
        (362,364,37,26,18*sin(a),-13*cos(a)),(368,215,36,38,-10*sin(a),10*cos(a))])
    v=np.vstack((v,key('arthur')[H:]))
    for x in (210,521):
        # Brass spoke reflectors, travelling with the wheel.
        for k in (0,1):
            phi=a+k*TAU/2
            cv.circle(v,pt(x+69*cos(phi),327+69*sin(phi)),5,(61,157,230,255),-1,cv.LINE_AA)
    return v


@lru_cache(1)
def street():
    return soft(plate('lane'),2.35)


def ride(t):
    q=step(t)
    if t<2.08:
        im=camera(plate('lane'),1.02+.078*t,360+15*t,200+7*t)
        dust(im,t,47)
        return gain(im,.58+.42*ease(0,1.5,t))
    hill=t>=7.5
    close=5.15<=t<7.5
    if hill:
        f=u(7.5,12.75,t)
        x=265+67*f
        y=309-.199*(x-360)
        roll=11.25
        size=.635
        im=camera(street(),1.45,302+120*f,263,roll)
        phase=int((q-7.5)*9.4)%22
    elif close:
        f=u(5.15,7.5,t)
        x,y,roll,size=286+32*f,599,0,1.4
        im=camera(street(),1.84,210+278*f,172)
        phase=int(q*15)%22
    else:
        f=u(2.08,5.15,t)
        x,y,roll,size=-29+391*f,348,0,.724
        im=camera(street(),1.18,307+104*f,218)
        phase=int(q*15)%22
    if not close: shadow(im,x,y-1,size*228,roll)
    place(im,cyclist(phase),(365,408),size,x,y+.6*sin(q*13),roll)
    if hill:
        sx=-65+696*f
        sy=352-.199*(sx-360)
        slow=.268+.01*sin(14*q)
        shadow(im,sx,sy-1,54,roll)
        place(im,key('snail'),(346,352),slow,sx,sy,roll+2*sin(9*q))
    dust(im,t,17)
    return im


@lru_cache(1)
def wall():
    return gain(soft(camera(plate('postmaster'),2.2,178,180),31),.47)


def clock(t):
    final=t>=74
    z=t-74.4 if final else t-12.75
    frame=round(12*(min(5.95,4.81+z*.96) if final else max(0,z)))
    idx=4 if final else sum(z>a for a in (1.13,2.24,3.4))
    label=['MONDAY','TUESDAY','WEDNESDAY','THURSDAY','FRIDAY'][idx]
    time=['4:30','4:15','3:42','2:17','9:01'][idx]
    base=wall().copy()
    clock=nr('clock',min(71,max(0,frame))).copy()
    # Ink numerals at the quarter hours on the enamel dial.
    for n in range(1,13):
        a=TAU*n/12
        text(clock,str(n),360+101*sin(a),202.5-101*cos(a),16,'bold','#241711')
    text(clock,'G. P. O.',360,152,8,'bold','#442010')
    text(clock,'1879',360,166,6,'serif','#442010')
    place(base,clock,MID,.92+.018*z,223,200)
    y=201+3*sin(z*3)*exp(-z*3) if z>=0 else 201
    text(base,'R E T U R N E D',539,y-63,10,'sans',AMBER)
    text(base,time,539,y-6,76,'serif')
    text(base,'A.M.' if final else 'P.M.',539,y+37,13,'italic')
    text(base,label,539,y+72,12,'type',AMBER)
    dust(base,t,38)
    return base


speech,sr=sf.read(HERE/'art/dialogue.flac')
volume=np.sqrt(np.mean(speech.reshape(-1,sr//24)**2,axis=1))


def talk(t,arthur=False,level=None):
    q=step(t)
    a=min(1,volume[int(q*24)]*4.9) if level is None else level
    if arthur:
        im=plate('reply').copy()
        nod=-3*ease(20.05,20.42,q)+3*sin((q-20.5)*10)*a
        jaw=6*a
        actions=[(365,242,43,15,0,-jaw*.67),(363,266,38,22,0,jaw*.71),
                 (333,145,25,12,0,-5*ease(20,20.29,q)),(360,159,112,118,4*a,nod)]
        eyes=[(336,161),(393,161)]
        blink=abs(q-21.75)<.08
        zoom=1.04+.11*ease(20,21.7,t)
    else:
        im=plate('postmaster').copy()
        late=t>70
        start=76.25 if late else 17.75
        nod=3*sin(q*5)*a-3*ease(start,start+.35,t)
        actions=[(358,150,120,111,1.8*sin(q*5),nod), (360,229,46,27,0,6*a),
                 (380,133,26,14,0,-6*ease(start,start+.5,q))]
        if a>.08:
            cv.ellipse(im,pt(359,215),pt(11+6*a,1+5*a),0,0,360,(9,10,31),-1,cv.LINE_AA)
            cv.ellipse(im,pt(359,216+3*a),pt(7*a,1.75*a),0,0,360,(52,66,124),-1,cv.LINE_AA)
        eyes=[(333,153),(383,150)]
        blink=abs(q-(start+.16))<.082 or abs(q-(start+2.75))<.074
        zoom=(1.18 if late else 1.02)+.117*ease(start,start+2.3,t)
    if blink:
        for x,y in eyes:
            cv.ellipse(im,pt(x,y),pt(10,8),0,0,360,(78,133,182),-1,cv.LINE_AA)
            cv.ellipse(im,pt(x,y-2),pt(9,4),0,0,180,(24,34,59),4,cv.LINE_AA)
    im=camera(deform(im,actions),zoom,360,202-23*(zoom-1))
    dust(im,t,33)
    return im


def asleep(t):
    f=ease(22.2,27,t)
    q=step(t)
    breath=sin((q-22.2)*2.1)
    im=deform(plate('asleep'),[(189,123,102,123,-2*breath,-3*breath),
          (169,266,113,96,0,-5*breath),(229,154,31,15,0,-2*breath)])
    steam=np.zeros_like(im)
    for i in range(3):
        p=np.array([pt(447+i*7+4*sin(q*3+h*.16+i),253-h) for h in range(63)],np.int32)
        cv.polylines(steam,[p],False,(47,56,64),4,cv.LINE_AA)
    im=cv.add(im,soft(steam,6))
    im=camera(im,1.24-.231*f,292+70*f,177+25*f)
    dust(im,t)
    return im


def map_insert(t):
    f=ease(26.8,29.9,t)
    im=gain(plate('map'),.81-.34*f)
    road=[(113,221),(135,214),(191,204),(213,193),(226,181),(229,163),(247,138),
          (291,102),(307,100),(354,115),(365,133),(368,169),(356,190),(351,204),
          (374,207),(403,208),(429,201),(463,199),(487,215),(528,226),(563,216),(624,193)]
    light(im,road,u(26.87,29.48,t),1.95)
    im=camera(im,1.045+.20*f+.63*ease(29.24,29.94,t),353+49*f,204-18*f,1.3*(1-f))
    dust(im,t,27)
    return im


@lru_cache(1)
def stamp():
    a=np.zeros((H,W,4),np.uint8)
    cv.rectangle(a,pt(209,153),pt(511,252),(25,65,255,255),17,cv.LINE_AA)
    cv.rectangle(a,pt(217,161),pt(503,244),(33,80,255,255),4,cv.LINE_AA)
    # A two-pass ink mask preserves the paper grain through the letters.
    from stage import lettering
    letters=lettering('REJECTED',47,'black','#ff5424')
    h,w=letters.shape[:2]
    a[(H-h)//2:(H-h)//2+h,(W-w)//2:(W-w)//2+w]=letters
    g=np.random.default_rng(12).random((H,W))
    a[:,:,3][g<.18]=32
    return a


def reject(t):
    f=ease(40.33,42.62,t)
    impact=0 if t<42.75 else exp(-(t-42.75)*15)
    im=camera(plate('bag'),1.16-.145*f+.056*impact,360,179+23*f,1.2*impact)
    im=gain(im,1-.6*ease(42.34,42.74,t))
    if t>=42.75:
        place(im,stamp(),MID,1.37+.66*impact,360,195,10)
        text(im,'0  /  100   DELIVERED',360,311,14,'type')
    dust(im,t)
    return im


@lru_cache(1)
def water():
    mask=np.zeros((H,W),np.uint8)
    cv.line(mask,pt(465,36),pt(515,297),255,10)
    return cv.inpaint(plate('lake'),mask,6,cv.INPAINT_TELEA)


def lake(t):
    f=u(79.5,85,t)
    a=water().copy()
    q=step(t)
    bite=exp(-4*max(0,t-82.5))*sin(19*max(0,t-82.5))
    bob=sin(q*4.2)*1.4+8*bite
    a=deform(a,[(167,110,82,94,0,1.4*sin(q*2.3)),(215,315,43,35,3*sin(q*2.6),1),
                (515,313,12,15,0,bob),(459,351,135,50,2.2*sin(q*3),.78*sin(q*2))])
    for i in range(3):
        pulse=(.57*t+i/3)%1
        r=9+70*pulse
        ripples=np.zeros_like(a)
        cv.ellipse(ripples,pt(515,316),pt(r,r*.115),0,4,175,(46,91,153),2,cv.LINE_AA)
        cv.ellipse(ripples,pt(515,316),pt(r,r*.115),0,191,353,(26,54,103),2,cv.LINE_AA)
        cv.addWeighted(a,1,ripples,.7*(1-pulse),0,dst=a)
    # The piece of thread that finally learns a route around the fish.
    points=[(234,187),(295,140),(346,101),(410,59),(463,33)]
    for k in range(101):
        s=k*.01
        points.append((464+51*s+ease(81.95,82.66,t)*32*sin(TAU*s)*sin(3.14*s),33+(280+bob)*s))
    cv.polylines(a,[np.int32(np.array(points[5:])*S)],False,(121,157,181),1,cv.LINE_AA)
    light(a,points,u(81.1,82.52,t),1.05,.92)
    a=camera(a,1.09-.086*f,341+19*f,212-10*f)
    dust(a,t,41)
    return gain(a,1-ease(83.91,84.92,t))
