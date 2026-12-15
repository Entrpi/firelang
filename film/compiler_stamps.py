"""At the post office. Two engraved stamps settle on vellum in a pool of desk light."""
import argparse
from math import sin,cos,pi,atan2,degrees,hypot,exp
import os
import subprocess

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from marionette import Stage
from door3d import surfaces,box,spindle
from rounds3d import fixture,sheet
from stage import ease

N=84
LAND=(12,33)


def engrave(s):
    rng=np.random.default_rng(712)
    cream='#ffe7bc'
    red='#aa2024'
    deep='#781321'
    art=Image.new('RGB',(960,1120),cream)
    g=ImageDraw.Draw(art)
    g.rectangle((49,47,911,1073),red)
    for m,width in [(67,6),(81,2),(98,3)]:
        g.rectangle((m,m,960-m,1120-m),outline=cream,width=width)
    for x in range(114,850,16):
        g.ellipse((x,102,x+6,108),cream)
        g.ellipse((x,1011,x+6,1017),cream)
    title=ImageFont.truetype('Baskerville.ttc',153,index=1)
    num=ImageFont.truetype('Baskerville.ttc',138,index=1)
    g.text((480,191),'POST',cream,title,anchor='mm')
    for x in [179,781]:
        for y,w in [(163,37),(184,51),(205,37)]:
            g.line((x-w,y,x+w,y),cream,5)
    for y in [269,281,987,998]: g.line((110,y,850,y),cream,4)
    for y in range(292,832,12):
        g.line((117,y,843,y),deep,3)
    for i in range(82):
        x,y=rng.integers([130,297],[831,721])
        r=rng.integers(3,8)
        g.ellipse((x-r,y-r,x+r,y+r),cream)
    # Guilloche rays, then hills cut with meandering strokes.
    for i in range(38):
        angle=pi*(1.04+.92*i/37)
        g.line([(480+k*cos(angle),622+k*sin(angle)) for k in [180,304]],cream,3)
    for y in [665,762,872]:
        points=[(x,y+46*sin(.012*x+y)) for x in range(116,845,3)]
        g.polygon(points+[(842,975),(116,975)],cream)
        for j in range(17):
            g.line([(x,yy+18+9*j) for x,yy in points if yy+18+9*j<975],red,4)
    for x,h in [(158,167),(210,245),(267,163),(716,252),(785,191),(685,155)]:
        for i in range(4):
            y=778-h+i*h*.19
            w=h*(.117+.03*i)
            g.polygon([(x,y),(x-w,y+.44*h),(x+w,y+.44*h)],deep,outline=cream,width=5)
    # Bell tower, clock and the little roofs of the sorting office.
    g.polygon([(258,814),(480,598),(702,814)],red,outline=deep,width=11)
    g.line([(262,814),(480,598),(698,814)],cream,18)
    g.rectangle((303,813,656,965),deep,outline=cream,width=10)
    for x in (327,578):
        g.rectangle((x,844,x+48,922),cream)
        g.line((x+24,844,x+24,922),deep,5)
        g.line((x,879,x+48,879),deep,6)
    g.rectangle((399,555,561,967),cream,outline=deep,width=11)
    g.polygon([(480,335),(364,587),(596,587)],deep,outline=cream,width=11)
    g.polygon([(480,366),(480,566),(391,566)],cream)
    g.ellipse((468,315,492,339),cream)
    for r,c in [(62,deep),(49,cream)]:
        g.ellipse((480-r,685-r,480+r,685+r),c)
    g.line([(443,664),(480,685),(451,706)],deep,8)
    g.rounded_rectangle((442,814,518,984),38,deep)
    g.rectangle((437,851,523,964),deep)
    for y in [762,774,789]: g.line((401,y,558,y),deep,5)
    for x,h in [(212,'1'),(748,'d')]:
        g.ellipse((x-93,786,x+93,971),red,outline=cream,width=5)
        g.ellipse((x-84,795,x+84,962),red,outline=cream,width=3)
        g.text((x,862),h,cream,num,anchor='mm')
    values=np.array(art,dtype=float)
    values+=rng.normal(0,10,(1120,960,1))
    dots=cv.resize(rng.normal(size=(215,206)),(960,1120),interpolation=cv.INTER_CUBIC)
    values+=np.clip(dots-1.15,0,1)[:,:,None]*[4,45,38]
    path=s.dir/'post.png'
    Image.fromarray(np.uint8(np.clip(values,0,255))).save(path,compress_level=1)
    s.material('Printing','#ffffff',.89,texture=.26,tile=.18,base_color_image=str(path))


def perforations(s):
    """The perforations, curled corners and paper thickness are in the model."""
    # Denser sampling on all four edges than inside the print.
    def edge(k):
        t=np.linspace(0,1,k*10+1)
        return .023*np.sqrt(np.maximum(0,1-((t*k%1-.5)/.337)**2))
    x,y=np.meshgrid(np.linspace(0,1,141),np.linspace(0,1,161))
    dx=edge(16)[:,None]
    dy=edge(14)[None,:]
    x=x+dx*((1-x)**24-x**24)
    y=y+dy*((1-y)**24-y**24)
    z=.002+.003*np.cos(7*y)*np.sin(5*x)+.015*(1-x)**5*y**3+.023*x**5*(1-y)**6
    z+=.007*np.maximum(abs(x-.5),abs(y-.5))**3
    return sheet(s,'Scallop',(x-.5)*.955,(y-.5)*1.102,z,x,y)


def mail(s):
    s.group('Entry')
    s.material('Walnut','#48211b',.56,texture=.36)
    box(s,'Walnut',(0,0,-.25),(23,18,.2))
    for j in range(-3,4):
        box(s,'Oak'+str(j%4),(0,2.2*j+.82,-.081),(2.193,19,.16),.012,rot=(0,0,90))
    box(s,'Leather',(4.46,0,.001),(8,10,.006),.002)
    s.material('Blotter','#24131b',.74,texture=.36)
    s.group('Desk','Entry',(-.43,-.06,.028),(0,0,-8))
    box(s,'Blotter',(3.88,-.4,0),(7,6,.022),.009,'Desk')
    for x in [.45,.482]:
        box(s,'Patina',(x,-.4,.013),(.007,5.8,.004),.001,'Desk')
    s.group('Cover','Entry',(-1.125,.19,.054),(0,0,-6))
    box(s,'Linen',(-1.2,-.65,-.027),(4.89,3.06,.025),.011,'Cover')
    box(s,'Paper',(-1.2,-.65,-.009),(4.89,3.06,.018),.008,'Cover')
    s.material('Inlay','#ac6743',.79,texture=.25)
    for k in (.053,.087):
        x=1.245-k
        y=.88-k
        box(s,'Inlay',(-1.2,y,.001),(2*(x+1.2),.006,.002),.001,'Cover')
        box(s,'Inlay',(x,-.65,.001),(.006,2*(y+.65),.002),.001,'Cover')
    for y in (-.946,-1.256,-1.566):
        box(s,'Inlay',(-1.42,y,.001),(3.39,.004,.002),.001,'Cover')
    # A fountain pen runs just above the envelope.
    s.group('Fountain','Entry',(-1.44,1.528,.142),(0,0,82))
    s.material('Barrel','#10161b',.22,clearcoat=.43)
    for y,r,h,m in [(.88,.129,3.36,'Barrel'),(-.65,.133,.076,'LightBrass'),
                    (-.53,.130,.018,'Brass'),(-.88,.112,.16,'Patina'),(-1.12,.1,.37,'Barrel'),
                    (-1.28,.105,.048,'LightBrass')]:
        spindle(s,'Fountain',m,(0,y,0),r,h,.008,rot=(0,0,0))
    s.oval('Fountain','Brass',[(-1.76,.003,.003,0),(-1.68,.035,.018,.012),
           (-1.451,.105,.04,.03),(-1.26,.083,.056,0)])
    s.ball('Fountain','Barrel',(0,-1.522,.071),(.022,.021,.011))
    box(s,'Barrel',(0,-1.635,.05),(.004,.211,.004),.001,'Fountain',(-12,0,0))


def mount(s,shape,index):
    hand=1 if index else -1
    root=s.group('Stamp'+str(index),'Cover',material='Printing',shape=shape)
    xyz=[]; rot=[]; scale=[]
    for i in range(N):
        dt=i-LAND[index]
        f=max(0,-dt/12)
        slide=1-ease(-6,1,dt)
        settle=max(0,dt)
        wobble=sin(settle*1.23)*exp(-settle*.63)
        xyz.append((hand*.525+.55*hand*f+.023*slide,.045-hand*.016+2.12*f+.41*f*f,
                    .005+1.59*f+.32*f*f+.016*abs(wobble)))
        rot.append((34*f+2*wobble,hand*(28*f+3*wobble),-hand*1.6+hand*20*f+2*slide))
        scale.append((1,1,1+5.4*f+1.4*abs(wobble)))
    for prop,track in [('position',xyz),('rotation_euler',rot),('scale',scale)]:
        s.track(root,prop,track)


def build():
    s=Stage('compiler-stamps',N,.19)
    s.dir=s.dir/'geometry'
    s.dir.mkdir(exist_ok=True)
    s.cmd('settings_update',fps=24,duration=N/24,ao_distance=.17,grain=.004,
          vignette=.36,shutter=.15,bloom=.044,sharpen=.08)
    s.cmd('world_update',background='solid',ground=False,color_top='#92869b',
          color_bottom='#2d1722',env_intensity=.24)
    surfaces(s)
    mail(s)
    engrave(s)
    shape=perforations(s)
    for i in range(2): mount(s,shape,i)
    fixture(s,'Lamp',(-3.17,1.95,3.1),(-1.17,.17,0),'#ffca91',120,(1.21,1.17))
    fixture(s,'Sky',(1.3,.63,4.1),(-1,.15,0),'#99c2ff',40,(2.17,2.13))
    fixture(s,'Amber',(-1,3.41,1.17),(-1,.21,0),'#ffab51',45,(1.32,.34))
    s.group('Lens',camera=dict(fov=28,aperture=1.43))
    pos=[]; rot=[]; focus=[]
    for i in range(N):
        t=i/(N-1)
        k=.48*t+.52*ease(0,1,t)
        eye=np.array([-.71+.81*k,-2.54+.41*k,6.95-.91*k])
        aim=np.array([.068-.232*k,0,.062])
        x,y,z=aim-eye
        pos.append(eye)
        rot.append((degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),-2+3*k))
        focus.append(np.linalg.norm(aim-eye)+.06-.1*k)
    s.track('Lens','position',pos)
    s.track('Lens','rotation_euler',rot)
    s.track('Lens','focus_distance',focus)
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(key['time']*.5,7)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',type=int,nargs='+')
    a=p.parse_args()
    s=build()
    cmd=[os.environ['NANORENDER'],'render',str(s.write()),'--ray-tracing','quick']
    out=s.dir.parent
    if a.proof:
        for n in a.proof:
            subprocess.run(cmd+['--time',str(n/24),'--out',str(out/f'proof{n}.png'),
                            '--size','960x540','--samples','9'],check=True)
    else:
        subprocess.run(cmd+['--anim',str(out),'--fps','24','--frame-format','png',
                            '--size','1920x1080','--samples','20'],check=True)
