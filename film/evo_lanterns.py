"""Two lights on the bridge. Frosted etched glass, bronze castings, snow by moonlight."""
import argparse
from math import sin,cos,atan2,degrees,hypot,pi,exp
import os
import subprocess

import cv2 as cv
import numpy as np

from door3d import box,spindle,write
from marionette import Stage
from stage import ease

N,FPS=120,24
LIGHTS=(14,30)
TAU=2*pi


def glass(s):
    # A frosted chimney. Narrow highlights follow the hammer marks in the lens.
    rng=np.random.default_rng(942)
    y,x=np.mgrid[1:0:768j,0:1:1024j]
    a=x*TAU
    grain=cv.resize(rng.normal(size=(86,122)),(1024,768),interpolation=cv.INTER_CUBIC)
    mist=cv.resize(rng.normal(size=(22,26)),(1024,768),interpolation=cv.INTER_CUBIC)
    lines=.85+.139*np.sin(54*a+.3*mist)**6+.027*grain+.028*mist
    center=np.exp(-((y-.39)**2*13.61))
    hot=np.exp(-((y-.423)**2*42.7))
    flame=.5+.5*np.cos(a*3)
    shade=.36+.49*center+.14*flame+.066*mist
    frost=.91+.13*np.sin(47*a+.27*grain)**6
    core=np.stack((.125*shade+.59*hot,.561*shade+.37*center,.77+.23*hot),axis=-1)
    dye=np.stack((.88*shade+.08,.71*shade+.05,.59*shade),axis=-1)
    base=write(s,'cobalt',np.clip(138*dye*(lines*frost)[:,:,None],0,255))
    radiance=write(s,'filament',np.clip(253*core*lines[:,:,None],0,255))
    h,w=48,121
    v,u=np.mgrid[0:1:h*1j,0:1:w*1j]
    r=.264+.047*v+.029*np.sin(pi*v)+.0012*np.sin(30*TAU*u)
    xyz=np.stack((r*np.sin(TAU*u),v*.846-.43,r*np.cos(TAU*u)),axis=-1)
    path=s.dir/'chimney.obj'
    with path.open('w') as f:
        np.savetxt(f,xyz.reshape(-1,3),fmt='v %.7f %.7f %.7f')
        np.savetxt(f,np.stack((u,v),axis=-1).reshape(-1,2),fmt='vt %.7f %.7f')
        i=np.arange(h*w).reshape(h,w)[:-1,:-1].ravel()+1
        faces=np.column_stack((i,i+1,i+w+1,i+w))
        np.savetxt(f,faces.repeat(2,axis=1),fmt='f %d/%d %d/%d %d/%d %d/%d')
    for j in range(2):
        s.material('Milk'+str(j),'#ffffff',.23,texture=.137,tile=.128,clearcoat=.77,
                   base_color_image=base,emissive_image=radiance,
                   emissive='#ffdc9b',emissive_strength=.001)
    return dict(type='file',path=str(path))


def finish(s):
    s.material('Honey','#eab364',.26,.86,texture=.047,tile=.24)
    s.material('Bronze','#9a602f',.33,.75,texture=.117,tile=.32)
    s.material('Marine','#102b3b',.34,.45,texture=.14)
    s.material('Black','#151524',.34,.33)
    s.material('Frost','#c4d8fa',.86,texture=.68,tile=.34)
    s.material('Slate','#1c3358',.74)
    s.material('Pine','#132c3c',.82)
    s.material('Stone','#566284',.73)
    s.material('Brick','#77403e',.73)
    s.material('Paint','#581e21',.5,texture=.48)
    s.material('Leaf','#ffcf7c',.29,.82)
    for label,color,power in [('Blaze','#ffa353',1.18),('Pane','#ff9032',.77),
                              ('Cold','#bde8ff',.61),('Sleep','#ffa745',.37)]:
        s.material(label,'#33170f',emissive=color,emissive_strength=power)


def casting(s,name):
    def turned(m,points,**kw):
        s.oval(name,m,[(y,r,r,0) for y,r in points],**kw)
    def disc(m,y,r,h):
        spindle(s,name,m,(0,y,0),r,h,min(h*.21,.009),rot=(0,0,0))
    # Lower mounting rosette and fluted post.
    turned('Marine',[(-2.69,.14),(-1.2,.106),(-1.02,.135),(-.932,.127),(-.864,.109),
                      (-.75,.112),(-.669,.183),(-.64,.186),(-.593,.243),(-.512,.302)])
    for m,y,r,h in [('Honey',-.971,.134,.039),('Bronze',-.838,.127,.068),
                    ('Honey',-.796,.134,.016),('Honey',-.676,.189,.029),
                    ('Bronze',-.511,.343,.098),('Honey',-.557,.345,.022),
                    ('Marine',-.44,.321,.052),('Honey',-.417,.327,.021),
                    ('Honey',.417,.37,.043),('Bronze',.453,.396,.045),
                    ('Marine',.482,.451,.049),('Honey',.511,.455,.021),
                    ('Bronze',.528,.441,.021)]:
        disc(m,y,r,h)
    # Pierced lower gallery and the ornamental arches at the top of each pane.
    for j in range(24):
        a=TAU*j/24
        for y,r,m,w in [(-.5,.345,'Honey',.019),(.447,.397,'Black',.012)]:
            s.ball(name,m,(r*sin(a),y,r*cos(a)),(w,w,w),seg=10)
    for j in range(6):
        a=(j+.5)*TAU/6
        def pos(r,y,a=a):
            return r*sin(a),y,r*cos(a)
        for k,m,r in [(.012,'Bronze',.019),(.031,'Leaf',.006)]:
            s.curve(name,m,[pos(.263+k,-.441),pos(.306+k,-.209),pos(.321+k,.114),
                            pos(.322+k,.427)],r,10,19)
        for y,r in [(-.367,.297),(.315,.344)]:
            s.ball(name,'Honey',pos(r,y),(.036,.046,.036),seg=16)
        for k in (-1,1):
            s.curve(name,'Honey',[pos(.34,y,a+k*t) for t,y in
                [(0,.174),(.071,.274),(.18,.323),(.368,.346),(.5236,.413)]],.0096,7,21)
            s.curve(name,'Bronze',[pos(.313,y,a+k*t) for t,y in
                [(0,-.249),(.058,-.312),(.178,-.366),(.315,-.412)]],.012,7,15)
        s.curve(name,'Bronze',[pos(r,y) for r,y in
            [(.34,.451),(.43,.514),(.337,.558),(.236,.656),(.104,.799)]],.016)
    turned('Marine',[(.516,.414),(.549,.37),(.605,.298),(.692,.166),(.772,.116),(.801,.061)])
    # A ridge of fresh snow sits unevenly above the dark brass eaves.
    def snow(x,y,z,a):
        off=.014*np.sin(a*9+.2)+.011*np.sin(a*4)+.007*np.cos(a*14+.65)
        r=1+.026*np.cos(6*a)+.019*np.sin(11*a+.7)
        return x*r,y+off*np.clip((.825-y)*4,.12,1),z*r
    turned('Frost',[(.548,.382),(.552,.428),(.583,.423),(.613,.372),(.707,.22),
                    (.801,.127),(.818,.064)],sculpt=snow)
    disc('Bronze',.803,.122,.045)
    disc('Honey',.832,.091,.028)
    s.ball(name,'Honey',(0,.891,0),(.072,.077,.072),seg=28)
    s.ball(name,'Frost',(0,.948,0),(.058,.028,.061),seg=20)


def lightlevel(i,n):
    t=n-LIGHTS[i]
    if t<=0: return 0.
    return ease(0,4,t)*(1+.58*exp(-((t-3.9)/2.5)**2)+
                          .043*sin(.50*t+i)+.027*sin(.26*t+.6*i)+.014*sin(1.02*t))


def practical(s,i,shape):
    side=2*i-1
    x,z=1.388*side,.046*side
    root=s.group('Lantern'+str(i),position=(x,0,z),rotation=(0,4.5*side,0))
    casting(s,root)
    bulb='Milk'+str(i)
    s.group('Glass'+str(i),root,material=bulb,shape=shape)
    energy=np.array([lightlevel(i,n) for n in range(N)])
    s.track(bulb,'emissive_strength',3.36*energy+.0001)
    for k,(dx,dy,dz,p) in enumerate([(0,-.12,.033,8.1),(-.19*side,-.43,.448,5.91)]):
        lamp=s.group('LanternLight'+str(i)+str(k),position=(x+dx,dy,z+dz),
                   light=dict(type='point',color='#ff8622',intensity=.001,radius=.167,
                              casts_shadow=False))
        s.track(lamp,'light_intensity',p*energy+.001)


def town(s):
    rng=np.random.default_rng(361)
    s.group('Entry')
    # A snow-capped timber bridge over the dim river.
    for z in [0,-2.65]:
        for m,y,h,d,w in [('Paint',-1.23,.206,.208,.03),('Bronze',-1.149,.073,.219,.013),
                          ('Paint',-1.749,.088,.145,.021),('Frost',-1.062,.115,.237,.052)]:
            box(s,m,(0,y,z),(22,h,d),w)
        for j in range(-10,11):
            x=.692*j
            box(s,'Paint',(x,-1.78,z),(.168,1.096,.178),.026)
            box(s,'Bronze',(x,-1.463,z),(.202,.061,.19),.01)
            if abs(j)==2:
                box(s,'Marine',(x,-1.366,z),(.356,.945,.334),.024)
                box(s,'Honey',(x,-.933,z),(.372,.05,.348),.009)
                box(s,'Frost',(x,-.889,z),(.374,.066,.35),.026)
    box(s,'Slate',(0,-2.23,-1.316),(22,.141,3.02),.021)
    box(s,'Stone',(0,-2.9,-2),(52,.069,48))
    box(s,'Slate',(0,1,-23),(55,23,.25))
    for j in range(-5,6):
        x=j*2.78+.31
        z=rng.uniform(-10,-7)
        h=rng.uniform(2.6,4.96)
        w=rng.uniform(2.26,2.71)
        r=h-2.58
        box(s,rng.choice(['Slate','Stone','Brick']),(x,r-h/2,z-.82),(w,h,1.714),.023)
        for k in (-1,1):
            for m,off in [('Marine',0),('Frost',.142)]:
                box(s,m,(x+k*.674,r+.402+off,z-.658),(1.934,.131,2.156),.02,rot=(0,0,-32*k))
            for j in range(int(h/1.41)):
                y=r-.734-1.41*j
                a=x+k*.626
                if rng.random()<.22: continue
                box(s,'Marine',(a,y,z+.051),(.708,.971,.102),.023)
                box(s,rng.choice(['Pane','Sleep','Blaze']),(a,y,z+.117),(.576,.842,.043),.011)
                box(s,'Marine',(a,y,z+.147),(.045,.842,.04),.005)
                box(s,'Marine',(a,y+.117,z+.147),(.612,.054,.04),.005)
        box(s,'Brick',(x+.659,r+.81,z-.874),(.34,1.47,.499),.018)
    # Layers of drifting snow preserve the parallax of the close dolly.
    for j in range(5):
        star=s.group('Flurry'+str(j))
        for _ in range(103):
            x,y,z=rng.uniform((-6.1,-2.57,-5.5),(6.1,4.331,2.37))
            r=rng.uniform(.005,.016)
            s.ball(star,'Cold',(x,y,z),(r,.98*r,r),seg=7)
        s.track(star,'position',[(.12*sin(i*.058+j)+i*(.005+.00079*j),-i*(.012+.0024*j),0) for i in range(N)])


def setup():
    s=Stage('evo-lanterns',N,.01)
    s.dir=s.dir/'geometry'
    s.dir.mkdir(exist_ok=True)
    s.cmd('settings_update',fps=24,duration=N/24,bloom=.146,grain=.003,vignette=.27,
          ao_distance=.154,shutter=.21,sharpen=.077)
    s.cmd('world_update',background='solid',color_top='#415375',color_bottom='#262238',
          env_intensity=.25,ground=False)
    finish(s)
    town(s)
    shape=glass(s)
    for i in range(2): practical(s,i,shape)
    for i,(pos,col,power,size) in enumerate([
                ((-3.3,3.1,-2.38),'#80bdff',248,(1.441,2.72)),
                ((1.75,4.23,2.48),'#8bbdff',65,(3.21,1.55)),
                ((4.167,.846,1.17),'#ffc284',49,(.424,2.03)),
                ((-2.84,-1.07,2.06),'#b7ccff',21,(.55,1.74))]):
        s.group('Pool'+str(i),position=pos,look_at=(0,0,0),
                light=dict(type='area',size=size,color=col,intensity=power))
    s.group('Lens',camera=dict(fov=26,aperture=.32,far=110))
    eyes=[];angles=[];focus=[]
    for i in range(N):
        t=i/(N-1)
        f=t*.38+.62*ease(0,1,t)
        z=7.41-1.89*f
        x=-1.077+1.712*f
        y=.617-.551*f
        eye=(x,y,z)
        aim=(-.16+.29*f,-.221+.114*f,0)
        a,b,c=np.subtract(aim,eye)
        eyes.append(eye)
        angles.append((degrees(atan2(b,hypot(a,c))),degrees(atan2(-a,-c)),1.63-2.72*f))
        focus.append(np.linalg.norm(np.subtract(aim,eye))-.17)
    for prop,values in [('position',eyes),('rotation_euler',angles),('focus_distance',focus)]:
        s.track('Lens',prop,values)
    s.cmd('camera_set_active',camera='Lens')
    for k in s.keys:k['time']=round(k['time']/2,7)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',nargs='+',type=int)
    a=p.parse_args()
    s=setup()
    out=s.dir.parent
    cli=[os.environ['NANORENDER'],'render',str(s.write()),'--ray-tracing','quick']
    if a.proof:
        for i in a.proof:
            subprocess.run(cli+['--out',str(out/f'proof{i}.png'),'--size','960x540',
                                 '--samples','12','--time',str(i/FPS)],check=True)
    else:
        subprocess.run(cli+['--anim',str(out),'--fps','24','--frame-format','png',
                            '--samples','24','--size','1920x1080'],check=True)
