"""From real compiler builds to a lineage of copper moths."""
from functools import lru_cache
import json
from math import pi,sin,cos
import cv2 as cv
import numpy as np

import stage
from stage import OUT,BUILD,H,W,S,pt,text,caption,nr,gain,ease,u,light,soft,trace,dust
from compiler_picture import plate,beam,dial,source,decision,instruction_row
from visitor_picture import background,ash,IVORY
from evo_identity import logo
from eight_cut import FAINT,GOLD,code,flurry,line,typeset,landscape
from eight_model import projection
from rounds import bead
from evo_voice import FPS,CAPS
from render import sheet

MOVIE=OUT/'Fire-Evolution.mp4'
JSON=MOVIE.with_suffix('.json')
FIRE='#ff842f'
PALE='#dbc2a2'
MINT='#98eed3'
SAMPLES=[.34,1.92,3.99,6.83,10.75,14.73,18.68,21.09,23.83,25.92,27.95,
         30.79,32.62,33.77,35.45,37.89,40.15,42.22,43.6,45.57,47.89,50.34,
         52.82,54.94,56.97,58.63,60.75,61.93,62.72,64.98,68.33,72.22]


@lru_cache(1)
def data():
    return json.loads(JSON.read_text())


def gen(n):
    return data()['generations'][n]


def black(t):
    im=background().copy()
    ash(im,t,.89,.81)
    dust(im,t,18)
    return im


@lru_cache(96)
def insect(k):
    # Black outside the model. Retain its internal highlights during compositing.
    return nr('evo-moth',k)[80:840,240:1680,:3].copy()


def moth(im,n,x,y,w,power=1,tint=0):
    if power<.006 or w<4: return
    img=insect(n%96)
    size=round(w*S)
    a=cv.resize(img,(size,round(size*760/1440)),interpolation=cv.INTER_AREA if size<=1440 else cv.INTER_CUBIC)
    y0=round(y*S-a.shape[0]/2)
    x0=round(x*S-a.shape[1]/2)
    x1=max(0,x0)
    y1=max(0,y0)
    x2=min(W,x0+size)
    y2=min(H,y0+a.shape[0])
    if x2<=x1 or y2<=y1: return
    a=a[y1-y0:y2-y0,x1-x0:x2-x0]
    if tint:
        # Mutations are distinguished by both warm metal tone and letter.
        if tint==1: a=cv.transform(a,np.float32([[.7,.37,0],[0,.53,.47],[0,0,.88]]))
        if tint==2: a=cv.transform(a,np.float32([[.6,.31,.03],[0,.65,0],[0,0,1]]))
    here=im[y1:y2,x1:x2]
    cv.addWeighted(here,1,a,power,0,dst=here)


def glint(im,x,y,r=18,strength=.8):
    bead(im,(x,y),r,strength)


def question(im,t,top=321):
    # Keep the complete thought on screen through selection, even on muted playback.
    first,second=(c[3] for c in CAPS[:2])
    accent='natural selection'
    before=first.removesuffix(accent)
    size=28
    face=stage.font('sans',size)
    x=360-face.getlength(first)/(2*S)
    reveal=ease(.63,1.04,t)
    y=top+20*(1-reveal)
    text(im,before.rstrip(),x,y,size,'sans',IVORY,align=0)
    text(im,accent,x+face.getlength(before)/S,y,size,'sans',GOLD,align=0)
    text(im,second,360,y+39,size,'sans',IVORY,reveal)


def opening(t):
    im=black(t)
    n=round(t*FPS)
    # Start inside the wings. Pull back to reveal successive mutations.
    pull=ease(.08,1.07,t)
    rise=ease(1.19,1.82,t)
    root_y=146-70*pull-21*rise
    narrow=ease(2.5,3.48,t)
    first_y=188-39*rise
    for i in (-1,0,1):
        x=360+216*i
        spread=ease(.72+.065*i,1.19+.065*i,t)
        branch(im,360,root_y+24,x,first_y-8,spread,.84*(1-narrow))
        for j in (-1,0,1):
            col=3*i+j
            xx=360+72*col
            start=1.24+.043*abs(col)
            fork=ease(start,start+.42,t)
            branch(im,x,first_y+11,xx,237,fork,.72*(1-narrow))
    moth(im,n+7,360,root_y,577-388*pull-34*rise,1.08*(1-narrow))
    for i in (-1,0,1):
        x=360+216*i
        birth=ease(.97+.065*i,1.36+.065*i,t)
        moth(im,n+9*i+4,x,first_y+3*sin(5*t+i),birth*(181-47*rise),
             birth*(1-narrow),[1,0,2][i+1])
    # The fainter variations fall away. Track one surviving moth into the title.
    for col in range(-4,5):
        if not col: continue
        delay=abs(col)*.043
        birth=ease(1.51+delay,1.94+delay,t)
        loss=ease(2.36-delay,3.41-delay,t)
        x=360+72*col+29*col*loss
        y=249+4*sin(6*t+col)-37*loss
        moth(im,n+7*col,x,y,70*birth,1.19*birth*(1-loss),col%3)
    born=ease(1.51,1.94,t)
    focus=ease(2.45,3.88,t)
    y=249-105*ease(2.42,3.51,t)+3*sin(6*t)
    moth(im,n+7,360,y,73*born+405*focus+51*ease(3.61,4.6,t),1.18)
    glint(im,360,y,33,.54*ease(2.06,2.4,t)*(1-ease(2.42,2.92,t)))
    question(im,t)
    return gain(im,1-.99*ease(4.33,4.67,t))


def title(t,final=False):
    im=black(t)
    sec=t-(69.58 if final else 4.67)
    a=ease(.02,.39,sec)
    x=360
    logo(im,x,141,.91,a,.51)
    text(im,'A programming language for AI agents',x,233,20,'sans',IVORY,ease(.42,.94,sec))
    if final:
        text(im,'firelang.si',x,296,18,'mono',GOLD,ease(.81,1.38,sec))
    return gain(im,1-ease(74.18,74.91,t))


def rules(t):
    sec=t-8.29
    n=round(t*FPS)-round(8.29*FPS)
    im=flurry(plate('running',n),t,-767)
    # Give the moving character a clear strip below the rule.
    cover=np.clip(1-np.arange(360)/360,0,1)**.68
    im[:360]=cv.multiply(im[:360],np.broadcast_to((1-.91*cover[:,None,None]),(360,W,3)),dtype=cv.CV_8U)
    text(im,'Arrive in under 11 minutes',360,35,22,'serif',IVORY,ease(.01,.35,sec),shadow=True)
    checked=ease(1.61,2.27,sec)
    code(im,'ensures result < 11',360,79,16,GOLD,ease(.55,.92,sec))
    if checked:
        pts=np.float32([(466,77),(473,84),(487,68)])
        cv.polylines(im,[np.int32(trace(pts,checked)*S)],False,(157,242,167),6,cv.LINE_AA)
    return im


def press(t):
    sec=t-12
    im=plate('evo-press',round(sec*FPS)%108)
    dust(im,t,29)
    text(im,'Compiler',360,43,26,'serif',IVORY,ease(.02,.42,sec))
    for x,y,s,at in [(41,225,'Fire code',.2),(495,680,'Instructions',1.62)]:
        k=ease(at,at+.4,sec)
        text(im,s,(x+y)/2,135,20,'sans',IVORY,k)
        line(im,x,173,x+(y-x)*k,173,k*.46)
        v=(sec/1.125+(0 if x==41 else .15))%1
        beam(im,x,173,y,173,v,k*min(1,v*7,(1-v)*7))
    return im


def species(t):
    im=black(t)
    sec=t-19.68
    a=ease(.01,1.13,sec)
    n=round(t*FPS)
    for i in range(3):
        for side in (-1,1):
            x=360+side*(118+71*i+13*sin(t*2+i))
            moth(im,n+side*i*11,x,141+32*(2-i)+9*cos(t*3+i),90-14*i,
                 .65*ease(.12+.13*i,.42+.18*i,sec),i%3)
    moth(im,n,360,136,170+118*a,1.11)
    text(im,'Darwinian evolution',360,271,36,'serif',IVORY,ease(.32,.83,sec))
    return im


def mapshot(t):
    a=t-22.36
    k=round(a*40)
    im=landscape(k)
    road,bridge=[c/S for c in projection(k)]
    cv.polylines(im,[np.int32(road*S)],False,(196,118,41),4,cv.LINE_AA)
    f=ease(.04,1.62,a)
    light(im,bridge,f,2.4,1.09,False)
    bead(im,trace(bridge,max(.0001,f))[-1],36,1)
    flurry(im,t)
    text(im,'Route',360,40,26,'serif',IVORY,shadow=True)
    text(im,decision('route'),360,85,15,'mono',IVORY,shadow=True)
    text(im,'10 minutes',360,313,22,'sans',GOLD,ease(.93,1.4,a),shadow=True)
    return im


def stamp(t):
    n=round(t*FPS)-round(24.3*FPS)
    im=plate('compiler-stamps',n)
    dust(im,t,17)
    text(im,'Postage',548,97,26,'serif',IVORY)
    code(im,decision('stamps'),548,155,13.4,GOLD)
    text(im,'2 stamps',548,243,23,'sans',IVORY,ease(25.29,25.74,t))
    return im


def habitat(t):
    im=black(t)
    text(im,'What must stay true?',360,62,30,'serif',IVORY,ease(26.02,26.37,t))
    for i,(name,ans) in enumerate([('route(11)','10 minutes'),('stamps(25)','2 stamps')]):
        y=160+i*95
        k=ease(26.27+i*.42,26.73+i*.42,t)
        code(im,name,213,y,20,FAINT,k)
        line(im,294,y,294+97*k,y,.59*k)
        if k>0: beam(im,294,y,391,y,k,sin(pi*k))
        text(im,ans,495,y,21,'sans',GOLD,k)
        if k>=1:
            cv.polylines(im,[np.int32([(579*S,y*S),(585*S,(y+5)*S),(597*S,(y-7)*S)])],
                         False,(171,237,157),5,cv.LINE_AA)
    return im


def shortcut(t):
    im=black(t)
    a=t-32.98
    back=ease(.1,.68,a)-ease(.87,1.48,a)
    direct=ease(1.55,1.84,a)
    text(im,'Choosing between two values',360,49,24,'serif',IVORY)
    dial(im,174,170,'Processor','',1,1-back)
    dial(im,546,170,'Memory','',1-.86*direct,back)
    line(im,236,170,484,170,.61*(1-direct))
    x=174+372*back
    glint(im,x,170,47,.62)
    text(im,'10',x,170,30,'serif',IVORY)
    text(im,'Save, then reload',360,309,19,'italic',FAINT,1-direct)
    text(im,'Choose directly in the processor',360,309,19,'italic',GOLD,direct)
    return im


def tests(t):
    im=black(t)
    n=data()['cases_per_compiler']
    a=t-35.94
    pct=ease(.19,3.74,a)
    filled=round(n*pct)
    text(im,'Tests per compiler',360,42,22,'serif',IVORY)
    text(im,f'{filled} / {n}',360,105,40,'serif',MINT if filled==n else GOLD)
    cells=np.zeros_like(im)
    for i in range(n):
        x=360+(i%32-15.5)*15
        y=161+(i//32)*15
        f=ease(i-.92,i+.23,n*pct)
        cv.circle(cells,pt(x,y),9,(41,45,53) if not f else (157,234,137) if filled==n else (88,158,252),-1,cv.LINE_AA)
        if f: cv.line(cells,pt(x-1,y),pt(x+1,y-1),(183,233,254),3,cv.LINE_AA)
    cv.addWeighted(cells,1,soft(cells,12),.45,0,dst=cells)
    cv.add(im,cells,dst=im)
    return im


def branch(im,x,y,dx,dy,k,power):
    if power<.005 or k<=0: return
    p=np.linspace(0,k,51)
    pts=np.column_stack((x+(dx-x)*p*p*(3-2*p),y+(dy-y)*p))
    cv.polylines(im,[np.int32(pts*S)],False,tuple(c*power for c in (53,123,220)),2,cv.LINE_AA)
    if k<1: glint(im,*pts[-1],19,power)


def family(t,round_,start,finish,mutation=False):
    im=black(t)
    a=t-start
    g=gen(round_)
    text(im,'One rule, three mutations' if mutation else f'Generation {round_}',360,34,21,'serif',IVORY)
    n=round(t*FPS)
    select=0 if mutation else ease(finish,finish+.55,t)
    old=1-select
    if old:
        moth(im,n,360,99,122,old)
        text(im,'Parent',448,98,15,'italic',PALE,old)
    for j,child in enumerate(g['candidates']):
        is_winner=child['mask']==g['winner']['mask']
        x=360+222*(j-1)
        delay=.28+j*(.49 if mutation else .24)
        progress=ease(delay,delay+.62,a)
        amp=ease(delay+.27,delay+.76,a)
        branch(im,360,132,x,184,progress,old*.82)
        h=select if is_winner else 0
        xx=x+(360-x)*h
        yy=228-89*h
        strength=amp*(1 if is_winner else old)
        moth(im,n+7*(j-1),xx,yy,144+117*h,strength,(1,0,2)[j])
        if mutation:
            text(im,('A','B','C')[j],x,288,19,'italic',GOLD,amp)
            code(im,('x or y','x or 10','2 or 1')[j],x,323,15,FAINT,amp)
            continue
        text(im,str(child['total']),x,294,29,'serif',GOLD if is_winner and select else IVORY,amp*old)
    if not mutation:
        text(im,'Total instructions across both functions',360,335,15,'regular',FAINT,old)
        if select>0:
            text(im,'Route' if round_==1 else 'Route  +  Postage',360,247,29,'serif',GOLD,select)
            text(im,'One shortcut' if round_==1 else 'Inherited the first change and added a second',
                 360,303,16,'sans',IVORY,select)
    return im


@lru_cache(1)
def live():
    return json.loads((OUT/'Fire-Live.json').read_text())


# A real-time replay of the session. Keep compilations that were already in flight
# attached to the compiler with which they started.
OFFSET=51.79


def builds(t):
    return [e for e in live()['events'] if e['event']=='compile' and e['ms']<=(t-OFFSET)*1000]


def footer(im,t):
    ready=builds(t)
    a=ease(51.67,51.96,t)
    elapsed=min(live()['events'][-1]['ms']/1000,max(0,t-OFFSET))
    label=f'Build {ready[-1]["request"]:02d}' if ready else 'Starting'
    text(im,'Session replay   ·   1×',43,329,15,'sans',IVORY,a,align=0,shadow=True)
    text(im,label,672,329,15,'sans',IVORY,a,align=1,shadow=True)
    if a>0:
        left=246
        right=527
        line(im,left,329,right,329,.32*a)
        frac=elapsed/(live()['events'][-1]['ms']/1000)
        end=left+(right-left)*frac
        line(im,left,329,end,329,a,2)
        for e in live()['events']:
            if e['event']=='promote' and e['ms']<=elapsed*1000:
                x=left+(right-left)*e['ms']/live()['events'][-1]['ms']
                cv.circle(im,pt(x,329),8,(156,240,191),-1,cv.LINE_AA)
        glint(im,end,329,12,a)


def session(t):
    im=black(t)
    n=round(t*FPS)
    if t<54.1:
        a=ease(51.14,51.94,t)
        text(im,'An experimental Fire session',360,52,28,'serif',IVORY,a)
        line(im,360,110,360,110+155*a,a*.5)
        moth(im,n,183,172,210,a)
        text(im,'Evolving the compiler',183,273,18,'sans',IVORY,a)
        press0=plate('evo-press',n%108)
        tile=cv.resize(press0[113:953,411:1509],(629,481),interpolation=cv.INTER_AREA)
        y,x=204,1121
        # A soft aperture around the brass press keeps the two sides on one continuous set.
        yy,xx=np.mgrid[-1:1:481j,-1:1:629j]
        mask=(1-np.clip((np.maximum(abs(xx),abs(yy))-.69)/.31,0,1)).astype('f')
        region=im[y:y+481,x:x+629]
        cv.addWeighted(region,1,np.uint8(tile*mask[...,None]),a,0,dst=region)
        text(im,'Building a program',540,273,18,'sans',GOLD,a)
    elif t<57.65:
        text(im,'A third program',360,49,28,'serif',IVORY)
        text(im,'Never used to choose the winner',360,94,15,'italic',GOLD)
        rows=live()['held_out'].splitlines()
        for i,s in enumerate((rows[0],rows[2],'#eval lanterns(19)')):
            f=ease(54.15+.48*i,54.91+.49*i,t)
            code(im,s[:round(len(s)*f)],138,151+i*46,19,IVORY if i!=2 else GOLD,1,0)
    elif t<61.19:
        k=round(t*FPS)-round(57.65*FPS)
        im=plate('evo-lanterns',k)
        text(im,'7:00 PM',360,58,23,'serif',IVORY,shadow=True)
    else:
        onset=next(e['ms'] for e in live()['events'] if e['event']=='compile' and
                   e['instructions']==live()['summary']['after'])/1000+OFFSET
        k=ease(onset-.01,onset+.28,t)
        ready=builds(t)
        answer=ready[-1]['output']
        count=ready[-1]['instructions']
        moth(im,n,360,61,138,1,2 if k else 0)
        text(im,'New compiler' if k else 'Previous compiler',360,136,23,'serif',IVORY)
        code(im,answer,360,186,21,GOLD)
        instruction_row(im,count,1,360,234,17)
        text(im,f'{count} instructions',360,274,17,'regular',IVORY)
    footer(im,t)
    return im


def close(t):
    if t<66.7:
        # Last 36 frames settle slowly on the pair of lights.
        k=84+35*u(63.67,66.67,t)
        i=int(k)
        im=plate('evo-lanterns',i)
        if i<119: cv.addWeighted(im,1-(k-i),plate('evo-lanterns',i+1),k-i,0,dst=im)
        n=live()['summary']['requests']
        text(im,f'{n} builds',360,116,25,'serif',IVORY,ease(63.72,64.11,t),shadow=True)
        text(im,'Same answer every time',360,161,16,'sans',IVORY,ease(64.19,64.61,t),shadow=True)
        return gain(im,1-.89*ease(66.33,66.7,t))
    if t<69.58:
        im=black(t)
        a=ease(66.7,67.35,t)
        b=ease(68.67,69.58,t)
        moth(im,round(t*FPS),277+83*(1-b),176-35*b,441+51*a-392*b,a*(1-ease(.83,1,b)))
        return im
    return title(t,True)


def frame(t):
    if t<4.67: return opening(t)
    elif t<8.29: im=title(t)
    elif t<12: im=rules(t)
    elif t<15.75: im=press(t)
    elif t<19.68: im=source(17.27+(t-15.75)*.76,logo)
    elif t<22.36: im=species(t)
    elif t<24.3: im=mapshot(t)
    elif t<26.04: im=stamp(t)
    elif t<28.73: im=habitat(t)
    elif t<32.98: im=family(t,1,28.73,33,True)
    elif t<35.94: im=shortcut(t)
    elif t<40.68: im=tests(t)
    elif t<46.3: im=family(t,1,40.68,43.79)
    elif t<51.17: im=family(t,2,46.3,48.63)
    elif t<63.67: im=session(t)
    else: im=close(t)
    if not 6.17<=t<8.29:
        caption(im,t,CAPS)
    return im


if __name__=='__main__':
    typeset()
    sheet((frame(round(t*FPS)/FPS) for t in SAMPLES),BUILD/'evo-proof.jpg',cols=4,w=378)
