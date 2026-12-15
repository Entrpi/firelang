"""The last collection. A wall of brass races and 220 separately addressed letters."""
import argparse
import os
from math import sin
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import cv2 as cv
from door3d import box, surfaces
from marionette import Stage
from rounds3d import sheet, fixture
from stage import ease

N=144
BAYS=11
RUN=20
STEP=2.25
WIDTH=1.78
HERO=RUN*(BAYS//2+1)-1


def stationery(s):
    """Print the numbered stock as an atlas. The close-up has its own larger negative."""
    rng=np.random.default_rng(117)
    W,H=768,432
    hand=ImageFont.truetype('Bradley Hand Bold.ttf',178)
    small=ImageFont.truetype('Baskerville.ttc',22,index=1)
    mast=ImageFont.truetype('Baskerville.ttc',25,index=1)
    atlas=Image.new('RGB',(16*384,14*216))
    for i in range(RUN*BAYS):
        ink=rng.choice(['#261910','#321c13','#19202b','#271b2b'])
        w,h=W,H
        tint=rng.choice(['#e6c595','#dcbd94','#ffebc0','#f4d8a3','#e3d7bf'])
        if i==HERO: tint='#f7dfb6'
        page=Image.new('RGB',(w,h),tint)
        d=ImageDraw.Draw(page)
        for edge in (7,11):
            d.rectangle([edge,edge,w-edge,h-edge],outline='#b88c63',width=1)
        # A postage stamp with a scalloped edge, a two-stage bell tower, stars and a value.
        stamp=Image.new('RGBA',(140,149))
        a=ImageDraw.Draw(stamp)
        colour='#a02e26' if i==HERO else rng.choice(['#a02e26','#244945','#73455b','#355571'])
        ivory='#ffebcc'
        a.rectangle((7,6,132,142),ivory)
        for j in range(6,144,10):
            for cx,cy in [(j,6),(j,142),(7,j),(132,j)]:
                a.ellipse((cx-3,cy-3,cx+3,cy+3),fill=(0,0,0,0))
        a.rectangle((13,13,126,135),colour)
        a.rectangle((18,18,121,130),outline=ivory,width=2)
        a.text((70,29),'POST',font=small,fill=ivory,anchor='mm')
        a.line([(22,44),(116,44)],ivory,1)
        for k in range(3):
            a.polygon([(40,111),(70,57+k*6),(100,111)],ivory if k==0 else colour)
        a.polygon([(57,81),(70,47),(83,81)],ivory)
        a.rectangle((60,83,80,119),ivory)
        a.ellipse((65,86,75,96),colour)
        a.rectangle((67,108,73,118),colour)
        a.line([(28,119),(109,119)],ivory,2)
        a.text((39,100),'1',font=mast,fill=ivory,anchor='mm')
        a.text((102,100),'d',font=mast,fill=ivory,anchor='mm')
        stamp=stamp.rotate(rng.uniform(-6,6),Image.Resampling.BICUBIC)
        page.paste(stamp,(603,21),stamp)
        # The postmark crosses the gum line.
        d=ImageDraw.Draw(page,'RGBA')
        grey=(37,25,20,180)
        X,Y=rng.integers(576,599),rng.integers(102,129)
        for r in (60,55):
            d.ellipse((X-r,Y-r,X+r,Y+r),outline=grey,width=2)
        for m in range(-2,3):
            d.line([(k,Y+12*m+5*sin(k*.102)) for k in range(X+58,749)],grey,3)
        d.text((X,Y-21),'G.P.O.',font=small,fill=grey,anchor='mm')
        d.text((X,Y+10),f'{i+1:03}',font=mast,fill=grey,anchor='mm')
        d.line([(X-43,Y-7),(X+44,Y-7)],grey,2)
        for j in range(3):
            d.line([(46,55+j*12),(162-j*28,55+j*12)],(114,69,30,100),2)
        # Individual impressions: vary the slant, pressure and baseline for each digit.
        value=(137*i+213)%720
        if value==469: value=470
        hr,minute=divmod(value,60)
        text='7:49' if i==HERO else f'{hr or 12}:{minute:02}'
        w=sum(hand.getlength(c) for c in text)
        x=(W-w)*.5-18
        skew=rng.uniform(-.09,.055)
        for c in text:
            cell=Image.new('RGBA',(204,216))
            draw=ImageDraw.Draw(cell)
            draw.text((102,102),c,font=hand,anchor='mm',fill=ink,stroke_width=int(rng.integers(0,3)))
            cell=cell.rotate(float(rng.uniform(-6,5)),Image.Resampling.BICUBIC)
            width=hand.getlength(c)
            page.paste(cell,(round(x+width*.5-102),round(139+skew*(x-360)+rng.uniform(-5,4))),cell)
            x+=width
        # A tapering ink stroke with subpixel coverage at the hero distance.
        paper=np.asarray(page).copy()
        line=np.int32([(16*k,16*(346+skew*(k-360)+4*sin(k*.012))) for k in range(168,580)])
        cv.polylines(paper,[line],False,(104,77,57),1,cv.LINE_AA,shift=4)
        page=Image.fromarray(np.uint8(np.clip(paper+rng.normal(0,5,(H,W,1)),0,255)))
        if i==HERO: page.save(s.dir/'Last.png')
        atlas.paste(page.resize((384,216),Image.Resampling.LANCZOS),((i%16)*384,(i//16)*216))
    atlas.save(s.dir/'Times.png',compress_level=1)


def office(s):
    surfaces(s)
    s.group('Entry')
    box(s,'Leather',(0,2.8,1.7),(34,.41,19))
    box(s,'Recess',(0,-2.3,-.19),(35,16,.22))
    for i in range(22):
        box(s,'Oak'+str(i%4),(-14.7+1.4*i,-2,-.081),(1.398,13,.16),.012)
    # Faded letterpress numbers clipped under the brass card holders.
    panel=Image.new('RGB',(11*144,5*48),'#ebc589')
    d=ImageDraw.Draw(panel)
    font=ImageFont.truetype('Baskerville.ttc',36,index=1)
    for i in range(BAYS):
        for j in range(5):
            d.text((i*144+72,j*48+24),f'{11*(4-j)+i+1:02}',font=font,anchor='mm',fill='#3a2115')
    panel.save(s.dir/'Numbers.png')
    s.material('Labels','#ffffff',.89,base_color_image=str(s.dir/'Numbers.png'))
    ax,ay=np.meshgrid([0,1],[0,1])
    for i in range(BAYS):
        x=STEP*(i-BAYS//2)
        # Each inclined bed has its own brass throat and paired runners.
        box(s,'Oak3',(x,.23,1.63),(2.12,3.6,.185),.032,rot=(35,0,0))
        box(s,'Paint1',(x,.165,1.723),(1.94,3.58,.036),.015,rot=(35,0,0))
        for k in [-1,1]:
            box(s,'Brass',(x+k*.667,.15,1.746),(.055,3.59,.03),.013,rot=(35,0,0))
            box(s,'Oak1',(x+k*1.013,.11,1.8),(.126,3.59,.356),.028,rot=(35,0,0))
            box(s,'LightBrass',(x+k*1.014,.001,1.948),(.107,3.62,.055),.012,rot=(35,0,0))
            box(s,'Oak0',(x+k*1.067,1.36,3.4),(.117,1.2,7.8),.021)
            box(s,'Patina',(x+k*1.065,.741,3.57),(.04,.04,7.4))
        box(s,'Brass',(x,-1.274,.667),(2.119,.104,.168),.027,rot=(35,0,0))
        box(s,'Recess',(x,1.98,2.71),(2.1,.03,1.46))
        for j in range(5):
            z=3.28+j*.816
            box(s,'Oak1',(x,1.28,z),(2.05,1.29,.828),.062)
            box(s,'Oak3',(x,.617,z),(1.916,.088,.68),.034)
            box(s,'Patina',(x,.55,z+.081),(.84,.092,.341),.039)
            label='Tag'+str(i*5+j)
            card=sheet(s,label,(ax-.5)*.674,(ay-.5)*.201,ax*0,(i+ax)/11,(4-j+ay)/5)
            s.group(label,material='Labels',position=(x,.488,z+.081),rotation=(90,0,0),shape=card)
            s.ball('Entry','Brass',(x,.471,z-.185),(.128,.139,.089),seg=14)
            for k in (-1,1):
                s.ball('Entry','LightBrass',(x+k*.382,.502,z+.077),(.022,)*3,seg=9)
        box(s,'Frame',(x,1.41,.96),(2.15,.75,2.34))
    fixture(s,'Dawn',(-9,-6,5),(0,-2,0),'#ffbf70',2100,(1.05,1.84))
    # Slatted transom light falls across the polished races.
    for k in range(6):
        box(s,'Frame',(-5.6,-4.42,1.89+k*.67),(.18,6,.18),.01,rot=(0,9,-8))
    fixture(s,'Sky',(5,1,7),(1,-1,.3),'#8ebdff',830,(4,3))
    fixture(s,'Bounce',(0,-4,6),(0,-1,.3),'#ffdb9a',388,(3,3))


def key(s,target,name,frame,value):
    s.keys.append(dict(target=target,property=name,time=frame/12,value=value,ease='linear'))


def mail(s):
    rng=np.random.default_rng(787)
    a,b=np.meshgrid(np.linspace(0,1,10),np.linspace(0,1,5))
    x=(a-.5)*WIDTH
    y=(b-.5)*WIDTH*9/16
    model=sheet(s,'Stock',x,y,.008*(2*a-1)**4+.006*(2*b-1)**4,.004+.992*a,.008+.984*b)
    for j in range(BAYS):
        lane=j-BAYS//2
        for n in range(RUN):
            i=j*RUN+n
            obj=f'Post{i:03}'
            mat='Ink'+str(i)
            if i==HERO:
                s.material(mat,'#ffffff',.9,texture=.23,tile=.22,base_color_image=str(s.dir/'Last.png'))
            else:
                s.material(mat,'#ffffff',.88,texture=.16,tile=.28,base_color_image=str(s.dir/'Times.png'),
                           uv_scale=(1/16,1/14),uv_offset=((i%16)/16,(i//16)/14))
            start=-8+round(n*5.5)+j%5
            if i==HERO: start=96
            x0=lane*STEP
            rest=(x0+rng.uniform(-.11,.11),-3.26+rng.uniform(-.25,.25),.022*n+.016)
            tilt=rng.uniform(-12,12)
            if i==HERO: rest=(0,-3.32,.022*n+.016);tilt=-4
            s.group(obj,material=mat,shape=model)
            # Exit the wooden race, glide down, then slip across the pile.
            for dt,y,z,pitch,roll,f in (
                    (0,2.52,3.469,35,0,0),(4,1.14,2.501,35,0,0),
                    (8,-.33,1.473,35,0,0),(10,-1.05,.966,35,0,0),
                    (11,-1.43,.74,26,-1,.12),(12,-1.81,.658,13,3,.32),
                    (14,-2.51,rest[2]+.176,3,-2,.65),(16,rest[1]+.169,rest[2]+.018,1,0,.90),
                    (18,rest[1],rest[2],0,0,1)):
                frame=start+dt
                if frame<0: continue
                key(s,obj,'position',frame,[x0+(rest[0]-x0)*f,y,z])
                key(s,obj,'rotation_euler',frame,[pitch,roll*(-1)**n,tilt*f])
    s.group('Pivot')
    s.group('Lens','Pivot',(0,0,11),camera=dict(fov=33))
    s.cmd('camera_set_active',camera='Lens')
    ts=np.arange(N)
    f=np.array([ease(-9,100,t) for t in ts])
    g=np.array([ease(71,143,t) for t in ts])
    land=np.array([ease(103,114,t) for t in ts])
    s.track('Pivot','position',[(4*(1-k),.29-1.81*k-1.8*v,1.65-.71*k-.50*v)
                               for k,v in zip(f,land)])
    s.track('Pivot','rotation_euler',[(53-22*k-20*b,0,15-22*k+4*b) for k,b in zip(f,g)])
    s.track('Lens','position',[(0,0,14.5-8.1*k-4.46*b) for k,b in zip(f,g)])


def make():
    s=Stage('sorting',N,-.18)
    s.cmd('settings_update',bloom=.052,vignette=.195,ao_distance=.29,grain=.004,shutter=.08)
    s.cmd('world_update',background='solid',color_top='#475a78',
          color_bottom='#212232',env_intensity=.68,ground=False)
    stationery(s)
    office(s)
    mail(s)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',nargs='+',type=int)
    p.add_argument('--samples',type=int,default=16)
    a=p.parse_args()
    s=make()
    if a.proof:
        path=s.write()
        for n in a.proof:
            subprocess.run([os.environ.get('NANORENDER','nanorender'),'render',str(path),
              '--ray-tracing','quick','--out',str(s.dir/f'pose-{n}.png'),'--time',str(n/12),
              '--samples','6','--size','960x540'],check=True)
    else:
        s.shoot(samples=a.samples)
