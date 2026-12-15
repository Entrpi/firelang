"""The living survey. Timings are seconds from the opening frame."""
from functools import lru_cache
from math import cos, pi, sin
import cv2 as cv
import numpy as np

from night import (card, parent, board, cost, fold, painted, peak, peaks, pin,
                   route, rows, winner, xy)
from stage import (AMBER, CREAM, H, S, W, camera, dust, ease, gain, light,
                   paste, place, plate, pt, soft, text, trace, u)

# Survey coordinates in pixels on the original 1920-wide map. The messenger
# pauses where the lane forks, then turns along the cottages to the bridge.
LANE = np.float32([
    (432,692),(474,704),(512,719),(543,733),(548,696),(551,676),
    (536,642),(498,612),(462,590),(442,573),(435,549),(456,518),
    (478,496),(515,483),(551,470),(584,454),(602,438),(611,420)
])/S
BRIDGE = np.float32([
    (611,420),(634,436),(686,452),(739,467),(790,486),(854,505),
    (921,526),(973,545),(1013,555),(1065,551),(1110,543),(1150,535),
    (1182,532),(1216,536),(1259,550),(1304,572),(1355,594),(1394,605),
    (1457,582),(1520,562),(1577,548),(1650,545)
])/S


@lru_cache(8)
def lamp(radius):
    r=round(radius*S)
    y,x=np.mgrid[-r:r+1,-r:r+1].astype('f')/r
    d=np.hypot(x,y)
    a=(np.exp(-6*d*d)*.33+np.exp(-68*d*d)*.7+np.exp(-390*d*d)*1.7)
    return np.uint8(np.clip(a[:,:,None]*[94,185,255],0,255))


def bead(im,point,radius,power=1):
    x,y=pt(*point)
    glow=lamp(radius)
    r=len(glow)//2
    part=im[y-r:y+r+1,x-r:x+r+1]
    cv.addWeighted(part,1,glow,power,0,dst=part)


def survey(t):
    read=ease(12.37,14.3,t)
    collect=ease(12.81,13.43,t)
    run=ease(13.21,15.02,t)
    turn=ease(15.32,17.94,t)
    pulse=sin(t*9)
    path=trace(LANE,run) if t<15.32 else np.vstack([LANE,trace(BRIDGE,turn)[1:]])
    tip=path[-1]
    im=gain(plate('map'),.84-.37*read+.023*pulse)
    if run>0:
        light(im,path,1,1.33,.92,False)
    bead(im,tip,31,collect*(1+.12*pulse))
    # A few flakes climb off the paper behind the hot nib.
    for i in range(9):
        age=(i*.73+2*t)%1
        pos=trace(path,max(0,1-age*.11))[-1] if len(path)>1 else tip
        x,y=pos+(5*sin(i*3+age*2),-age*(7+i*.67))
        cv.circle(im,pt(x,y),2,tuple(c*collect*(1-age)**.5 for c in (135,220,255)),-1,cv.LINE_AA)
    # Lead the luminous point slightly on its approach to the water.
    z=1.04+.76*read+.26*ease(16.15,17.97,t)
    x=360+(tip[0]+34-360)*read-39*ease(17,17.96,t)
    y=202+(tip[1]+37-202)*read
    x=np.clip(x,363/z,720-363/z)
    y=np.clip(y,205/z,405-205/z)
    im=camera(im,z,x,y,1.25-2.4*turn)
    dust(im,t,32)
    return im


def cards(im,n,opacity,escaped):
    heading=('NEW BEST' if n==winner else 'DISTANCE') if escaped else f'ROUTE  {n:03}'
    text(im,heading,566,94,12,'type',AMBER,opacity)
    text(im,cost(n),566,146,48,'type',CREAM,opacity)
    text(im,'distance units',566,189,14,'italic',CREAM,opacity)
    cv.line(im,pt(488,223),pt(645,223),tuple(v*opacity for v in (59,98,139)),2,cv.LINE_AA)
    text(im,'100 / 100',566,260,19,'type',AMBER,opacity)
    text(im,'houses visited',566,289,14,'italic',CREAM,opacity)
    if escaped:
        text(im,'FIRST PLATEAU   '+cost(peak),235,333,13,'type',CREAM,opacity)


def edges(n):
    r=rows[n]['route']
    return {tuple(sorted(pair)) for pair in zip(r,r[1:]+r[:1])}


# The last reversal of the initial climb is a particularly clear crossing.
# Isolate only its four affected edges. No invented or interpolated tours.
gone=edges(peak-1)-edges(peak)
added=edges(peak)-edges(peak-1)
centre=np.mean([xy[k] for e in gone for k in e],axis=0)


def swap(im,t,n):
    before=n==peak-1
    focus=ease(21.55,22.06,t)*(1-ease(22.96,23.57,t))
    if not focus: return im
    # Dim the surrounding lanes without hiding the other stops.
    im=gain(im,1-.5*focus)
    for a,b in (gone if before else added):
        light(im,[xy[a],xy[b]],1,2,.83*focus,False)
        for k in (a,b):
            cv.circle(im,pt(*xy[k]),8,(175,238,255),-1,cv.LINE_AA)
    z=1+1.96*focus
    # Keep the field of view within the actual miniature throughout the move.
    shift=focus*2.96/z
    return camera(im,z,360+(centre[0]-360)*shift,202.5+(centre[1]-202.5)*shift)


def replay(t,n,shrink,escaped=False):
    view=painted(n).copy()
    if not escaped and n in (peak-1,peak):
        view=swap(view,t,n)
    if not 21.67<t<23.55:
        pin(view,*xy[0],(t*2)%1)
    size=1-.35*shrink
    img=cv.resize(view,None,fx=size,fy=size,interpolation=cv.INTER_AREA)
    x,y=pt(2*shrink,202.5*(1-size))
    im=np.full((H,W,3),(9,10,13),np.uint8)
    im[y:y+img.shape[0],x:x+img.shape[1]]=img
    if shrink>.86: cards(im,n,ease(.86,1,shrink),escaped)
    return im


def climb(t):
    if t<19.52:
        # Use every crane pose, including the moment it comes to rest overhead.
        z=u(18.03,19.52,t)
        im=board(29.92+2.89*z)
        f=ease(0,1,z)
        im=camera(im,2.41-1.41*f,295+65*f,232-29.5*f)
        dust(im,t,60)
        return im
    if t<20.5:
        f=u(19.52,20.5,t)
        im=gain(board(33),1-.30*ease(0,.32,f))
        path=trace(route(0),f)
        light(im,path,1,1.22,.96)
        for pin_xy in path[:-1]:
            cv.circle(im,pt(*pin_xy),5,(171,223,255),-1,cv.LINE_AA)
        return im
    n=round((peak-1)*(1-(1-u(20.5,21.58,t))**1.4))
    if t>=22.5: n=peak
    return replay(t,n,ease(20.5,20.95,t))


def wrong_hill(t):
    f=ease(24.48,25.9,t)
    im=plate('hills').copy()
    x=np.arange(6,234,2)
    path=np.stack([x,191+.00228*(232-x)**2+.45*np.sin(x/6)],axis=1)
    progress=1-(1-u(24.02,24.71,t))**1.6
    light(im,path,progress,1.68)
    if progress>=1: pin(im,232,191,(t-24.71)%1)
    if f>.41: bead(im,(553,65),44,.54*ease(.41,1,f))
    im=camera(im,2.35-1.34*f,182+178*f,230-27.5*f)
    dust(im,t,35)
    return im


def prints(t):
    im=gain(soft(plate('map'),7),.37)
    lift=ease(26.09,27.02,t)
    push=ease(27.34,27.875,t)
    corners=[(12,17,21),(48,281,9),(87,575,36),(149,63,361),(peak,615,368),(102,346,389)]
    for i,(n,x,y) in enumerate(corners):
        place(im,card(n),(360,202.5),.366,x+75*(1-lift),y,7*sin(i*5),.88-.5*lift)
    # Lift one photograph out of the pile by its corner, pivot through
    # camera space, then fill the field with its map for the second climb.
    x=np.float32([-360,360,360,-360])
    y=np.float32([-202.5,-202.5,202.5,202.5])
    src=np.column_stack((x+360,y+202.5))*S
    yaw=.98*sin(lift*pi)
    roll=.44*(1-lift)-.06*(1-push)
    perspective=(.39+.19*lift+.49*push)*850/(850+x*sin(yaw))
    x=x*cos(yaw)
    dx=360-196*(1-lift)+(x*cos(roll)-y*sin(roll))*perspective
    dy=174+242*(1-lift)+28*push+(y*cos(roll)+x*sin(roll))*perspective
    quad=np.column_stack((dx,dy))*S
    shade=np.zeros((H//4,W//4),np.uint8)
    cv.fillConvexPoly(shade,np.int32(quad/4+[3,12]),143)
    mask=255-cv.resize(soft(shade,8),(W,H))
    cv.multiply(im,cv.merge([mask]*3),dst=im,scale=1/255)
    photo=card(parent).copy()
    if push>0:
        photo[:,:,:3]=cv.addWeighted(photo[:,:,:3],1-push,painted(parent),push,0)
    paste(im,cv.warpPerspective(photo,cv.getPerspectiveTransform(src,quad),(W,H)))
    dust(im,t,42)
    return im


def branch(t):
    if t<27.875:
        return prints(t)
    if t<29:
        n=peak+1+round((peaks[1]-peak-1)*u(27.875,29,t))
    else:
        # Step the archive on the fast ticks, retaining the best completed tour.
        end=1+round((len(peaks)-2)*u(29,29.875,int(t*8)/8))
        n=min(peaks[1:end+1],key=lambda k: rows[k]['cost'])
    return replay(t,n,ease(27.875,28.3,t),True)


def journey(t):
    if t<18.03: return survey(t)
    if t<24.02: return climb(t)
    if t<25.98: return wrong_hill(t)
    if t<30.99: return branch(t)
    if t<31.36:
        return replay(t,winner,1-ease(30.99,31.36,t),True)
    im=fold(59.1+3.51*u(31.36,33.14,t))
    if t>33.03:
        bead(im,(360,209),31,ease(33.03,33.27,t))
    return im
