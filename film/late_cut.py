"""Eleven Minutes Late. Follow the red wheel, the minute hand and the line of fire."""
from functools import lru_cache
from math import sin, cos
import cv2 as cv
import numpy as np

from animated import typeset
from late_voice import FPS, CUT, CAPS
from late_home import READ, WARNING, DOOR, LISTEN
from stage import W, H, S, BUILD, OUT, nr, pt, mat, trace, light, dust, text, caption
from stage import gain, soft, u, ease, plate
from visitor_picture import ash, logo, background, IVORY, ORANGE
from valley3d import air
from rounds import LANE, BRIDGE, bead
from render import sheet, vignette

MOVIE=OUT/'Eleven-Minutes-Late.mp4'
TIMES=(.72,1.85,4.89,6.33,8.89,11.18,11.77,13.58,14.45,15.4,16.63,17.89,
       19.58,21.27,22.34,23.7,25.33,27.2,28.47,30.18,32.59,34.45,36.22,38.96)
SNOW=np.random.default_rng(1107).random((93,5))
ROAD=np.vstack([LANE,BRIDGE[1:-3]])


def flurry(im,t,velocity=0):
    # Two layers. The nearest flakes move fastest during the tracking shot.
    layer=np.zeros_like(im)
    for a,b,c,d,e in SNOW:
        speed=.28+.72*c*c
        x=(a*W+t*speed*(velocity+40)+18*sin(t*1.6+d*21))%(W+32)-16
        y=(b*H+t*(69+102*speed)+11*cos(t*1.37+d*21))%(H+32)-16
        power=(33+63*e)*(.7+.3*sin(t*4+e*16))
        tail=velocity*speed*.008
        cv.line(layer,(round(x-tail),round(y-1)),(round(x),round(y+1)),
                (power,power*.98,power*.87),round(1+4*speed),cv.LINE_AA)
    cv.add(im,cv.GaussianBlur(layer,(9,9),1.64),dst=im)
    return im


def shot(name,n):
    return nr(name,n)[:,:,:3].copy()


def story(i):
    t=i/FPS
    if i<24:
        k=11+3*i
        z=cv.imread(str(BUILD/'valley3d'/f'depth{k:03}.png'))
        im=air(nr('valley3d',k),z,k/FPS)
        return gain(flurry(im,t,-170),.11+.89*ease(0,6,i))
    if i<132:
        return shot('bicycle',i-24)
    if i<276:
        im=shot('sorting',i-132)
        dust(im,t,22)
        return im
    if i<308:
        f=(i-276)/31
        return shot('regulator',round(97*(1-.4*f-.6*f*f)))
    if 356<=i<408:
        k=round((i-356)*135/51)
        im=shot('rounds-map',k)
        dust(im,t,42)
        return im
    if i<456:
        k=i-308-(52 if i>=408 else 0)
        return flurry(shot('running',k),k/FPS,-868)
    if i<516:
        return flurry(shot('stoop',round((i-456)*71/59)),t)
    if i<READ:
        return shot('delivery',round((i-516)*42/31))
    if i<WARNING:
        im=shot('read',i-READ)
        # Keep the focus on her eyes until the reverse angle reveals the writing.
        edge=round(.70*H)
        focus=np.clip(np.linspace(-.17,1.91,H-edge),0,1).astype('f')
        coc=np.broadcast_to(focus[:,None],(H-edge,W))
        im[edge:]=cv.blendLinear(im[edge:],soft(im[edge:],13),1-coc,coc)
        return im
    if i<DOOR:
        return shot('warning',round((i-WARNING)*71/(DOOR-WARNING-1)))
    if i<LISTEN:
        return shot('threshold',i-DOOR)
    return shot('listen',i-LISTEN)


@lru_cache(1)
def charcoal():
    """Keep only the fine lines of the same engraved survey in the dark."""
    paper=cv.cvtColor(plate('map'),cv.COLOR_BGR2GRAY)
    ink=cv.subtract(soft(paper,6),paper)
    return cv.merge([gain(ink,.15),gain(ink,.29),gain(ink,.48)])


def path_of_light(im,t):
    k=ease(31.16,35.16,t)
    f=.59*k+.41*u(31.17,35.16,t)
    power=ease(31.11,31.46,t)*(1-ease(34.86,35.83,t))
    line=trace(ROAD,max(.0001,f))
    head=line[-1]
    archive=charcoal().copy()
    layer=np.zeros_like(im)
    cv.polylines(layer,[np.int32(ROAD*S)],False,(12,33,58),2,cv.LINE_AA)
    cv.addWeighted(layer,1,archive,.72,0,dst=layer)
    light(layer,line,1,1.62,1,True)
    for j in (0,3,10,17,25,30,len(ROAD)-1):
        if j>=len(line)-1 and f<1: continue
        x,y=ROAD[j]
        cv.circle(layer,pt(x,y),round(4.1*S),(60,156,255),2,cv.LINE_AA)
        cv.circle(layer,pt(x,y),round(1.85*S),(167,236,255),-1,cv.LINE_AA)
        bead(layer,(x,y),23,.54)
    bead(layer,head,47,1+.13*sin(t*12))
    for j in range(29):
        age=(j*.341+1.83*t)%1
        if age>max(.1,3*f):continue
        a,b=trace(ROAD,max(0,f-age*.089))[-1]
        amp=(1-age)**1.23
        cv.circle(layer,pt(a+age*12*sin(j*41),b-age*(12+8*cos(j))),
                  round(1+2*amp),(77*amp,177*amp,255*amp),-1,cv.LINE_AA)
    # Pull back to see the whole route, then track the last ember to the wordmark.
    release=ease(34.31,35.79,t)
    z=1.7-.513*ease(31.16,34.33,t)+1.06*release
    p=.67-.39*k
    p=p+(1-p)*release
    center=(1-p)*np.array((346,223))+p*head
    layer=cv.warpAffine(layer,mat(center,z,-6+11*k),(W,H))
    cv.multiply(layer,vignette,scale=1/255,dst=layer)
    cv.addWeighted(im,1,layer,power,0,dst=im)


def endcard(t):
    if t<(CUT+8)/FPS:
        return np.zeros((H,W,3),np.uint8)
    im=background().copy()
    pulse=np.exp(-((t-35.88)/.22)**2)
    ignite=ease(35.61,36.08,t)
    if t<35.83: path_of_light(im,t)
    ash(im,t,ease(32,36.5,t),.24+.42*ignite+.32*pulse)
    intro=ease(34.81,35.27,t)*(1-ease(36.15,36.65,t))
    text(im,'Introducing',360,94,24,'italic',IVORY,intro)
    move=ease(36.12,36.93,t)
    logo(im,360,208-70*move,.85-.073*move+.054*pulse,ignite,pulse+.16)
    text(im,'A programming language',360,235,20,'regular',IVORY,ease(36.48,37.03,t))
    text(im,'built by agents, for agents.',360,276,25,'italic',ORANGE,ease(37.31,37.86,t))
    return gain(im,ease(31.14,31.41,t)*(1-ease(39.48,39.96,t)))


def frame(t):
    i=round(t*FPS)
    if i<CUT:
        im=story(i)
        cv.addWeighted(im,.51,cv.multiply(im,vignette,scale=1/255),.49,0,dst=im)
    else:
        im=endcard(t)
    if (i<WARNING or DOOR<=i<CUT or i>=CUT+8) and t<34.94:
        caption(im,t,CAPS)
    return im


if __name__=='__main__':
    typeset()
    sheet((frame(round(t*FPS)/FPS) for t in TIMES),BUILD/'late-proof.jpg',cols=4,w=424)
