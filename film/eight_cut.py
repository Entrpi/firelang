"""Before eight. Project both proposals onto the same miniature, from the verified run."""
from functools import lru_cache
import json
from math import sin, cos, pi
import cv2 as cv
import numpy as np
from PIL import Image,ImageDraw

import stage
from stage import W,H,BUILD,S,OUT,nr,pt,light,trace,text,caption,ease,u,gain,paste
from late_cut import charcoal,flurry,frame as first, TIMES as OPENING
from visitor_picture import background,ash,logo,IVORY,ORANGE
from rounds import bead
from render import sheet,vignette
from eight_replay import OUTPUT,display,START
from eight_model import projection
from eight_score import ROAD,BRIDGE,DELETE
from eight_voice import CAPS,FPS
from animated import typeset
from late_voice import CUT

MOVIE=OUT/'Eleven-Minutes-Late-Agents.mp4'
RED='#ff7962'
GOLD='#ffb35f'
FAINT='#d5c4ac'
GREEN='#89f3ce'
LAND=39.5
BACK=43.46
RETURN=45.375
TOOL=51.5
INTRO=54.875
TIMES=OPENING[:20]+(33.54,35.44,36.67,39.,40.71,42.57,44.32,45.17,46.5,47.91,
                     50.35,52.95,54.26,56.2,58.8,59.33)


@lru_cache(1)
def ledger():
    return json.loads(OUTPUT.read_text())


@lru_cache(1)
def night():
    im=background().copy()
    cv.addWeighted(im,1,charcoal(),.33,0,dst=im)
    return cv.multiply(im,vignette,scale=1/255)


def paper(t):
    im=night().copy()
    ash(im,t,.91,.39)
    return im


@lru_cache(240)
def ink(line,size,color):
    # A fixed baseline and a true monospaced cell keep operators aligned.
    f=stage.font('mono',size)
    width=round(f.getlength(line))
    box=Image.new('RGBA',(width+12,round(size*S*2)))
    ImageDraw.Draw(box).text((6,round(size*S)),line,font=f,fill=color,anchor='ls')
    return cv.cvtColor(np.asarray(box),cv.COLOR_RGBA2BGRA)


def code(im,s,x,y,size,color=IVORY,alpha=1,align=.5):
    if alpha<=0 or not s: return
    a=ink(s,size,color)
    paste(im,a,x*S-(a.shape[1]-12)*align-6,(y-.66*size)*S,alpha)


def line(im,x,y,x2,y2,power,thick=1):
    c=np.array((87,152,240))*min(1,max(0,power))
    cv.line(im,pt(x,y),pt(x2,y2),c.tolist(),thick,cv.LINE_AA)


def typed(im,s,x,y,size,col,k):
    n=round(k*len(s))
    w=stage.font('mono',size).getlength('0')/S
    a=x-w*len(s)/2
    code(im,s[:n],a,y,size,col,1,0)
    if 0<k<1:
        end=a+n*w
        line(im,end,y-.45*size,end,y+.56*size,1,4)


def draft(im,t):
    d=ledger()
    rules=ease(33.86,34.4,t)
    fire=ease(37.16,37.56,t)
    text(im,'before_eight.fire',360,55,14,'mono',FAINT,.88)
    line(im,147,79,147+426*ease(31.17,32.01,t),79,.51)
    # The second agent's rule takes its own place above the proposed code.
    text(im,'Route agent',360,135+60*rules,17.5,'italic',GOLD,1-fire*.35)
    typed(im,d['proposal'],360,173+58*rules,22,IVORY,u(31.29,33.01,t))
    if rules:
        text(im,'Rule agent',360,110,17.5,'italic',GOLD,rules)
        typed(im,d['rules'][0],360,143,23,IVORY,u(34.11,35.18,t))
    before=ease(35.43,35.96,t)*(1-fire)
    text(im,'Leave at '+d['leave']+'     ·     Arrive before '+d['before'],360,303,24,'serif',GOLD,before)
    if fire>0:
        line(im,147,268,573,268,.38*fire)
        code(im,'counterexample: road = '+str(d['road']),360,304,21,RED,fire)
        x=360+(9-15.5)*stage.font('mono',22).getlength('0')/S
        line(im,x-14,249,x+14,249,fire,4)
        bead(im,(x,249),16,fire*.55)
    return gain(im,ease(31.14,31.44,t))


@lru_cache(1)
def falloff():
    y=np.arange(H)[:,None,None]/H
    k=np.interp(y,[0,.10,.31,.67,.83,1],[.19,.47,1,1,.47,.12])
    return np.broadcast_to(np.uint8(255*k),(H,W,3)).copy()


def landscape(k):
    a=int(k)
    base=nr('eight-model',a)[:,:,:3].copy()
    if k>a and a<83:
        cv.addWeighted(base,1-k+a,nr('eight-model',a+1)[:,:,:3],k-a,0,dst=base)
    return cv.multiply(base,falloff(),scale=1/255)


def ride(t,bridge):
    d=ledger()
    trip=BRIDGE if bridge else ROAD
    p=u(*trip,t)
    k=34+49*u(RETURN,TOOL,t) if bridge else 34*u(LAND,BACK,t)
    im=landscape(k)
    ways=[p/S for p in projection(k)]
    path=ways[int(bridge)]
    complete=ease(trip[1]-.07,trip[1]+.23,t)
    proved=ease(48.65,49.16,t) if bridge else 0
    tone=GREEN if bridge else RED
    mins=d['bridge'] if bridge else d['road']
    if bridge:
        # Keep the failed route faintly visible while the shortcut is drawn.
        ghost=np.zeros_like(im)
        cv.polylines(ghost,[np.int32(ways[0]*S)],False,(51,65,249),4,cv.LINE_AA)
        cv.addWeighted(im,1,ghost,.42*(1-proved),0,dst=im)
    portion=p*.7+.3*p*p*(3-2*p)
    tip=trace(path,max(.00001,portion))[-1]
    if portion>0:
        layer=np.zeros_like(im)
        light(layer,path,portion,2.45,1.01,False)
        if not bridge:
            layer[:,:,1]=gain(layer[:,:,1],.65-.33*complete)
            layer[:,:,0]=gain(layer[:,:,0],.89-.34*complete)
        cv.add(im,layer,dst=im)
    ripple=1-abs((t-trip[1])/.81)
    bead(im,tip,43+max(0,ripple)*16,1.1+.12*cos(t*10))
    cv.circle(im,pt(*tip),11,(206,250,255),-1,cv.LINE_AA)
    if ripple>0 and t>trip[1]:
        layer=np.zeros_like(im)
        cv.circle(layer,pt(*tip),round(89-76*ripple),(113,236,255),3,cv.LINE_AA)
        cv.addWeighted(im,1,layer,ripple**2,0,dst=im)
    flurry(im,t,26)
    tx=display(START+int(mins*p+.0001))
    text(im,'Departure',132,31,15,'italic',FAINT)
    text(im,'Arrival',588,31,15,'italic',FAINT)
    text(im,d['leave'],132,69,38,'serif',IVORY,shadow=True)
    text(im,tx,588,69,38,'serif',tone if complete>.32 else IVORY,shadow=True)
    text(im,'Before '+d['before'],360,51,22,'italic',IVORY,shadow=True)
    text(im,('Bridge' if bridge else 'Road')+'   ·   '+str(mins)+' minutes',
         360,317,23,'serif',IVORY,1-ease(.0,.43,proved),shadow=True)
    if proved:
        code(im,d['proof'][1],360,315,21,GREEN,ease(.47,1,proved))
    if bridge and t>50.99: im=gain(im,1-.79*ease(51.02,TOOL,t))
    return im


def delete(im,t):
    d=ledger()
    k=ease(DELETE,DELETE+.225,t)
    text(im,'Same rule',360,65,18,'italic',GOLD)
    code(im,d['rules'][0],360,101,20,FAINT)
    line(im,203,144,517,144,.52)
    size=44
    cell=stage.font('mono',size).getlength('0')/S
    x=360-(5.0-.5*k)*cell
    code(im,'road <',x,206,size,IVORY,1,0)
    code(im,' 11',x+(7-k)*cell,206,size,IVORY,1,0)
    code(im,'=',360+cell*1.5,206+24*k,size,RED,1-k)
    text(im,'11 minutes or less',360,288,24,'italic',RED,1-ease(.04,.45,k))
    text(im,'Less than 11 minutes',360,288,24,'italic',GREEN,ease(.51,.97,k))
    if t>=DELETE:
        a=u(DELETE,DELETE+.69,t)
        layer=np.zeros_like(im)
        for j in range(64):
            angle=2*pi*j*.618
            r=(13+51*(1+sin(j*74.5))/2)*a**.72
            pt1=pt(360+cell*1.5+r*cos(angle),206+.7*r*sin(angle)+r*a*.8)
            cv.circle(layer,pt1,j%3+1,(77,168,255),-1,cv.LINE_AA)
        cv.addWeighted(im,1,layer,1-a,0,dst=im)
    return im


def handoff(t):
    """A last letter. Its contents are the actual failing input."""
    im=paper(t)
    progress=ease(52.06,53.68,t)
    dissolve=ease(54.42,54.89,t)
    left=1-dissolve
    right=ease(52.34,53.06,t)*left
    text(im,'Fire’s reply',360,58,21,'italic',FAINT,left)
    text(im,'One agent',148,135,25,'serif',IVORY,left)
    text(im,'Another agent',572,135,25,'serif',IVORY,right)
    text(im,'Built the tool',148,245,18,'italic',GOLD,left)
    text(im,'Used it to fix the route',572,245,18,'italic',GOLD,right)
    y=194
    pts=[(148,y),(572,y)]
    x=148+424*progress
    if left>0:
        line(im,148,y,572,y,.34*left,2)
        light(im,pts,progress,1.52,left,False)
        bead(im,(148,y),28,left)
        bead(im,(572,y),28,right)
        bead(im,(x,y),39,left)
        sprite=np.zeros_like(im)
        outline=np.int32([pt(x+i,y+j) for i,j in [(-22,-15),(22,-15),(22,15),(-22,15)]])
        cv.fillConvexPoly(sprite,outline,(23,65,122),cv.LINE_AA)
        cv.polylines(sprite,[outline],True,(123,190,255),4,cv.LINE_AA)
        cv.polylines(sprite,[np.int32([pt(x+i,y+j) for i,j in [(-22,-15),(0,2),(22,-15)]])],
                     False,(168,230,255),4,cv.LINE_AA)
        cv.addWeighted(im,1,sprite,left,0,dst=im)
    result=ledger()['rejected']['counterexample']
    code(im,json.dumps(result),360,289,21,IVORY,ease(51.78,52.08,t)*left)
    return gain(im,ease(51.47,51.78,t))


def lockup(t):
    im=background().copy()
    pulse=np.exp(-((t-55.88)/.22)**2)
    ignite=ease(55.60,56.03,t)
    ash(im,t-20,1,.49+.32*pulse)
    intro=ease(54.83,55.20,t)*(1-ease(56.15,56.65,t))
    text(im,'Introducing',360,94,24,'italic',IVORY,intro)
    move=ease(56.12,56.93,t)
    logo(im,360,208-70*move,.85-.073*move+.054*pulse,ignite,pulse+.16)
    text(im,'A programming language',360,235,20,'regular',IVORY,ease(56.48,57.03,t))
    text(im,'built by agents, for agents.',360,276,25,'italic',ORANGE,ease(57.31,57.86,t))
    return gain(im,1-ease(59.48,59.952,t))


def frame(t):
    if round(t*FPS)<CUT+8: return first(t)
    if t<LAND: im=draft(paper(t),t)
    elif t<BACK: im=ride(t,False)
    elif t<RETURN: im=delete(paper(t),t)
    elif t<TOOL: im=ride(t,True)
    elif t<INTRO: im=handoff(t)
    else: return lockup(t)
    caption(im,t,CAPS)
    return im


if __name__=='__main__':
    typeset()
    samples=(31.95,33.42,35.14,36.51,38.55,39.92,40.68,41.34,42.96,44.23,44.68,45.17,
             46.11,46.78,47.87,49.94,52.12,52.9,54.03,55.99,58.71)
    sheet((frame(round(t*FPS)/FPS) for t in samples),BUILD/'eight-cuts.jpg',cols=3,w=480)
