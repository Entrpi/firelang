"""Camera, title lettering, practical lighting and compositing. Layout units: 720 x 405."""
from functools import lru_cache
from math import pi, sin, cos
from pathlib import Path
import os
import cv2 as cv
import numpy as np
from PIL import Image, ImageFont, ImageDraw
from voices import HERE, OUT, LINES

cv.setNumThreads(4)
BUILD = Path(os.environ.get('FILM_WORK', '.fire-build/postman'))
W, H = 1920, 1080
S = W/720
MID = (360,202.5)
AMBER = '#e0a45a'
CREAM = '#ffebc9'
INK = '#341d12'
TAU = 2*pi


def u(a,b,t):
    return min(1., max(0., (t-a)/(b-a)))


def ease(a,b,t):
    f = u(a,b,t)
    return f*f*(3-2*f)


def step(t):
    return int(t*12+.000001)/12


def pt(x,y):
    return round(x*S), round(y*S)


def mat(centre=MID, scale=1, roll=0, to=MID):
    m = cv.getRotationMatrix2D(pt(*centre),roll,scale)
    m[:,2] += np.subtract(pt(*to), pt(*centre))
    return m


def camera(a,scale=1,x=360,y=202.5,roll=0):
    return cv.warpAffine(a,mat((x,y),scale,roll),(W,H),borderMode=cv.BORDER_REFLECT_101)


def grad(a,b,t):
    return cv.addWeighted(a,1-t,b,t,0)


def gain(im,amount,bias=0):
    return cv.convertScaleAbs(im,alpha=amount,beta=bias)


def soft(im,amount):
    d = max(1,int(amount/3))
    if d==1: return cv.GaussianBlur(im,(0,0),amount)
    sm = cv.resize(im,None,fx=1/d,fy=1/d,interpolation=cv.INTER_AREA)
    return cv.resize(cv.GaussianBlur(sm,(0,0),amount/d),(im.shape[1],im.shape[0]))


@lru_cache(12)
def plate(name):
    im=cv.imread(str(HERE/'art'/f'{name}.png'))
    assert im is not None, name
    return cv.resize(im,(W,H),interpolation=cv.INTER_CUBIC) if im.shape[:2]!=(H,W) else im


@lru_cache(4)
def nr(shot,i):
    im=cv.imread(str(BUILD/shot/f'frame_{i:05}.png'),cv.IMREAD_UNCHANGED)
    assert im is not None and im.shape[:2]==(H,W)
    return im


def paste(out,sprite,x=0,y=0,opacity=1):
    x,y=round(x),round(y)
    h,w=sprite.shape[:2]
    x0,y0,x1,y1=max(x,0),max(y,0),min(W,x+w),min(H,y+h)
    if opacity<=0 or x0>=x1 or y0>=y1: return
    src=sprite[y0-y:y1-y,x0-x:x1-x]
    dst=out[y0:y1,x0:x1]
    alpha=src[:,:,3].astype(np.float32)*np.float32(opacity/255)
    colour=src[:,:,:dst.shape[2]].copy()
    if dst.shape[2]==4: colour[:,:,3]=255
    cv.blendLinear(colour,dst,alpha,1-alpha,dst=dst)


def place(out,sprite,centre,scale,x,y,roll=0,opacity=1):
    m=mat(centre,scale,roll,(x,y))
    h,w=sprite.shape[:2]
    corners=np.array([[0,0,1],[0,h,1],[w,h,1],[w,0,1]])@m.T
    x0,y0=np.maximum(0,corners.min(axis=0).astype(int))
    x1,y1=np.minimum((W,H),corners.max(axis=0).astype(int)+2)
    if x1<=x0 or y1<=y0: return
    m[:,2]-=(x0,y0)
    paste(out,cv.warpAffine(sprite,m,(x1-x0,y1-y0)),x0,y0,opacity)


@lru_cache(120)
def font(family,size):
    name,n={'serif':('Baskerville',0),'italic':('Baskerville',2),'bold':('Baskerville',1),
            'logo':('Baskerville',3),'sans':('Avenir Next',2),'black':('Avenir Next',0),
            'mono':('Menlo',0),'type':('Menlo',1)}[family]
    return ImageFont.truetype(name+'.ttc',round(size*S),index=n)


@lru_cache(180)
def lettering(s,size,family='serif',color=CREAM,shadow=False):
    f=font(family,size)
    l,t,r,b=f.getbbox(s)
    p=14
    layer=Image.new('RGBA',(r-l+2*p,b-t+2*p))
    draw=ImageDraw.Draw(layer)
    if shadow:
        draw.text((p-l,p+3-t),s,font=f,fill='#120c08',stroke_width=5,stroke_fill='#120c0890')
    draw.text((p-l,p-t),s,font=f,fill=color,stroke_width=1 if shadow else 0,stroke_fill='#2c170bba')
    return cv.cvtColor(np.asarray(layer),cv.COLOR_RGBA2BGRA)


def text(im,s,x,y,size,family='serif',color=CREAM,opacity=1,align=.5,shadow=False):
    a=lettering(s,size,family,color,shadow)
    h,w=a.shape[:2]
    paste(im,a,x*S-align*(w-28)-14,y*S-h/2,opacity)


def caption(im,t,cues=LINES):
    for a,b,_,s in cues:
        if a<=t<b:
            f=font('sans',16.7)
            lines=[s]
            if f.getlength(s)>W*.84:
                i=min([i for i,v in enumerate(s) if v==' '],key=lambda i:abs(i-len(s)*.5))
                lines=[s[:i],s[i+1:]]
            h=round(S*(68+len(lines)*22))
            shade=np.linspace(1,.27,h,dtype='f')**.83
            im[-h:]=cv.multiply(im[-h:],np.broadcast_to(shade[:,None,None],(h,W,3)),dtype=cv.CV_8U)
            for i,line in enumerate(lines):
                text(im,line,360,376-(len(lines)-1-i)*21,16.7,'sans','#fff6e7',shadow=True)
            break


def trace(points,portion):
    a=np.array(points,dtype='f')
    if portion>=1:return a
    d=np.r_[0,np.cumsum(np.linalg.norm(np.diff(a,axis=0),axis=1))]
    n=max(1,min(len(d)-1,np.searchsorted(d,d[-1]*portion)))
    p=a[n-1]+(a[n]-a[n-1])*(d[-1]*portion-d[n-1])/max(.0001,d[n]-d[n-1])
    return np.vstack([a[:n],p])


def light(im,points,portion=1,width=1.4,power=1,head=True):
    if power<=0 or portion<=0: return
    path=trace(points,portion)
    stroke=np.zeros((H,W),np.uint8)
    coords=np.rint(path*S).astype(np.int32)
    cv.polylines(stroke,[coords],False,229,max(1,round(width*S)),cv.LINE_AA)
    if head: cv.circle(stroke,tuple(coords[-1]),round(max(2.8,2*width)*S),255,-1,cv.LINE_AA)
    near=soft(stroke,4.3)
    far=soft(stroke,21)
    glow=cv.addWeighted(near,1.5,far,4,0)
    col=cv.merge([gain(stroke,.44),cv.addWeighted(stroke,.74,glow,.39,0),cv.add(stroke,glow)])
    cv.addWeighted(im,1,col,power,0,dst=im)
    if head:
        cv.circle(im,tuple(coords[-1]),round(width*S*.95),(204,251,255),-1,cv.LINE_AA)


rng=np.random.default_rng(73)
motes=rng.random((120,4))

def dust(im,t,n=36):
    layer=np.zeros_like(im)
    for x,y,s,f in motes[:n]:
        loc=pt((x*720+t*3*s+6*sin(f*20+t))%720,(y*405-t*(1+4*s))%405)
        amp=(.5+.5*cos(f*50+t*(1+s)))**1.5
        cv.circle(layer,loc,round(1+3*s),(27*amp,58*amp,90*amp),-1,cv.LINE_AA)
    cv.add(im,cv.GaussianBlur(layer,(7,7),1.3),dst=im)


def deform(im,actions):
    """Small articulated puppet motions: localized translation in stage units."""
    # Sum overlapping Gaussian controls on a low resolution mesh.
    a=np.zeros((135,240,2),dtype='f')
    y,x=np.mgrid[:135,:240].astype('f')*3+1.5
    for cx,cy,rx,ry,dx,dy in actions:
        weight=np.exp(-((x-cx)/rx)**2-((y-cy)/ry)**2)
        a[:,:,0]-=weight*(dx*S)
        a[:,:,1]-=weight*(dy*S)
    grid=cv.resize(a,(im.shape[1],im.shape[0]),interpolation=cv.INTER_CUBIC)
    grid[:,:,0]+=np.arange(im.shape[1],dtype='f')
    grid[:,:,1]+=np.arange(im.shape[0],dtype='f')[:,None]
    return cv.remap(im,grid,None,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
