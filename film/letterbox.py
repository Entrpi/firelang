"""Inside the letterbox. One camera, a hinged flap and a rotating glass eye."""
import argparse
from math import atan2, hypot, pi, degrees
import os
import subprocess

import cv2 as cv
import numpy as np

from door3d import box, hardware, light, surfaces, write
from marionette import Stage, ZERO
from rounds3d import sheet
from stage import ease

N=60
R=1.08
IRIS=.425


def paint(s):
    rng=np.random.default_rng(376)
    n=1536
    y,x=np.mgrid[-1:1:complex(n),-1:1:complex(n)].astype('f')
    angle=np.arctan2(y,x)
    r=np.hypot(y,x)/IRIS
    def cloud(w,h):
        return cv.resize(rng.standard_normal((h,w),dtype='f'),(n,n),interpolation=cv.INTER_CUBIC)
    def spokes(w,h,turb):
        a=(.5+(angle+.026*np.sin(11*angle+3*r)+turb)/(2*pi))*w
        b=r*h
        return cv.remap(rng.standard_normal((h+1,w),dtype='f'),a,b,cv.INTER_CUBIC,borderMode=cv.BORDER_WRAP)
    def bell(d):
        return np.exp(-d*d)
    ripple=.011*cloud(33,33)+.003*cloud(88,88)
    fibre=spokes(375,6,.14*ripple)*.137+spokes(920,12,.34*ripple)*.1+spokes(108,4,ripple)*.146
    band=.5+.044*spokes(34,3,.02*ripple)+ripple
    luma=(.82+fibre-.19*bell((r-.19)/.29)-.26*bell((r-band)/.06)
          +.12*bell((r-band-.063)/.022)-.73*bell((r-.95-ripple)/.082))
    iris=luma[:,:,None]*[216,225,199]+bell((r-band+.10)/.18)[:,:,None]*[-60,-17,25]
    blue=cloud(32,32)*.041+cloud(67,67)*.013
    blood=np.zeros((n,n),'f')
    for sign in (-1,1):
        for i in range(53):
            start=np.array((sign*rng.uniform(.6,.99),rng.uniform(-.67,.67)))
            end=np.array((sign*rng.uniform(.26,.59),rng.uniform(-.42,.42)))
            def capillary(a,b,depth):
                t=np.linspace(0,1,31)[:,None]
                path=a+(b-a)*t+np.cumsum(rng.normal(0,.008,(len(t),2)),axis=0)
                cv.polylines(blood,[np.int32((path+1)*(n/2))],False,rng.uniform(.2,.98),1+depth)
                if depth:
                    for index in (6,16):
                        capillary(path[index],path[index]+(b-a)*.32+rng.normal(0,.083,2),depth-1)
            capillary(start,end,i%2)
    red=.72*cv.GaussianBlur(blood,(5,5),.8)+.39*cv.GaussianBlur(blood,(41,41),6)
    tired=np.clip((np.abs(x)-.34)*1.8+np.abs(y)*.45+blue,0,1)
    sclera=(1+blue[:,:,None])*[193,199,217]-tired[:,:,None]*[134,143,75]-red[:,:,None]*[107,129,74]
    blend=np.clip((r-1-ripple)*24+.54,0,1)[:,:,None]
    surface=sclera*blend+iris*(1-blend)
    img=write(s,'marble',surface)
    s.material('Glass','#ffffff',.235,base_color_image=img,clearcoat=.67,
               emissive_image=img,emissive='#c0e1fc',emissive_strength=.205)
    s.material('Depth','#050409',.235,clearcoat=.67)
    s.material('Limbus','#853f39',.34,clearcoat=.55,texture=.17,emissive='#69170c',emissive_strength=.054)
    s.material('Lash','#130d10',.72)
    s.material('Water','#eaefe7',.23,emissive='#e0faff',emissive_strength=4)
    # Skin map is unwrapped along the rim and away from the eye.
    v=.5*(y+1)
    v=v+.067*cloud(7,6)*v+.006*cloud(41,17)
    lines=sum(bell((v-k)/size) for k,size in [(.11,.009),(.206,.027),(.294,.007),(.457,.022)])
    skin=(.81+.125*cloud(52,21)+.047*cloud(315,87)+.08*cloud(960,720)
          -.25*lines-.41*v-.27*bell((v-.053)/.031))
    color=skin[:,:,None]*[81,85,127]+bell((v-.11)/.08)[:,:,None]*[-21,-21,14]
    img=write(s,'fold',color)
    s.material('Socket','#ffe7d7',.57,texture=.74,tile=.18,base_color_image=img,
               emissive_image=img,emissive='#f0e0e0',emissive_strength=.043)


def rim(a):
    x=.921*np.cos(a)
    y=np.sin(a)*(.448+.065*np.sin(a))*(1-.29*np.cos(a)**2-.055*np.sin(3*a))-.037*x
    z=np.sqrt(R**2-x*x-y*y)+.032
    return x,y,z


def face(s):
    s.group('Head')
    s.group('Sight','Head')
    # A hemisphere, densely tessellated near the optical axis.
    r,a=np.meshgrid(np.linspace(.00001,1.04,108),np.linspace(0,2*pi,217))
    x,y=r*np.cos(a),r*np.sin(a)
    z=np.sqrt(R**2-r*r)+.039*np.exp(-(r/.40)**4)
    s.group('Globe','Sight',shape=sheet(s,'Globe',x,y,z,.5+x*.49,.5+y*.49),material='Glass')
    s.ball('Sight','Depth',(0,0,R+.005),(.221,.221,.086),name='Pupil',seg=86)
    for i,(a0,b0,size) in enumerate([(-.166,.187,.026),(-.125,.201,.012),(.261,-.153,.007)]):
        height=np.sqrt(R**2-a0*a0-b0*b0)+.039*np.exp(-(np.hypot(a0,b0)/.4)**4)
        s.ball('Head','Water',(a0,b0,height+.106),(size,size*.72,size*.44),(0,0,9))
    a=np.linspace(0,2*pi,231)[None,:]
    u=np.linspace(.0,1,111)[:,None]
    x,y,z=rim(a)
    h=u*(1+.054*np.sin(6*a)+.015*np.sin(31*a))
    z=z+.073*np.sin(20*h)*np.exp(-3*h)+.26*h-.063*np.exp(-((h-.259)/.024)**2)
    z+=.027*np.sin(97*h+a)*np.sin(7*a)*u+.006*np.sin(39*a)*np.cos(11*h)
    x=x+np.cos(a)*u*(1.43+3.3*u**4)
    y=y+np.sin(a)*u*(1.22+2.7*u**4)
    s.group('Face','Head',shape=sheet(s,'Face',x,y,z,a/(2*pi)+u*0,1-u+0*a),material='Socket')
    def border(a):
        return np.stack(rim(a),axis=-1)
    s.curve('Head','Limbus',border(a[0]),.023,10,215)
    rng=np.random.default_rng(5)
    for sign,n in [(1,80),(-1,38)]:
        for j in range(n):
            t=pi*sign*(.055+.89*(j+rng.random())/n)
            p=border(t)
            axis=np.array([np.cos(t)*.52+.18*rng.normal(),sign*rng.uniform(.42,.97),.79])
            length=rng.uniform(.072,.25)*(.66 if sign<0 else 1)
            s.curve('Head','Lash',[p,p+length*.55*(axis-[0,sign*.4,0]),p+axis*length],
                    [.006,.0036,.0003],5,6)
    s.track('Head','position',[(.33*(1-ease(33,39,i)),6.4*(1-ease(31,37,i))-.04*np.sin(i*.52)*(1-ease(38,50,i)),
                                -1.295-2.47*(1-ease(32,37,i))-.20*(1-ease(37,59,i))) for i in range(N)])
    s.track('Sight','rotation_euler',[(3*(1-ease(37,40,i)),15*(1-ease(37,40,i)),0) for i in range(N)])
    s.track('Pupil','scale',[(p,p,.086) for p in [.303-.19*ease(40,46,i)+.01*ease(47,59,i) for i in range(N)]])


def frame(s):
    surfaces(s)
    s.group('Door',position=(0,-13.092,-.756),scale=(12,12,12))
    hardware(s)
    # Remove the two plates across the opening for a continuous tunnel.
    s.lines=[c for c in s.lines if c['args'].get('parent')!='Letterbox' or
             c['args'].get('position') not in [[0,0,.003],[0,0,.012]]]
    for side in (-1,1):
        box(s,'Paint0',(0,side*1.852,-.32),(14,2.42,.366),.035,'Doorframe')
        box(s,'Paint2',(side*4.87,0,-.286),(3.99,1.31,.29),.02,'Doorframe')
        box(s,'Patina',(0,side*.697,-.083),(6.92,.228,.18),.025,'Doorframe')
        box(s,'Paint1',(0,side*2.35,-.213),(.85,1.15,.36),.047,'Doorframe')
        box(s,'Frame',(0,side*1.903,.027),(14,.18,.13),.04,'Doorframe')
    s.track('Flap','rotation_euler',[(-3-95*ease(4,23,i)-2.3*np.sin(i*1.14)*np.exp(-abs(i-24)/4),0,0)
                                    for i in range(N)])


def scene():
    s=Stage('visitor',N,.29)
    s.cmd('world_update',background='solid',color_top='#0d161d',color_bottom='#110909',
          env_intensity=.32,ground=False)
    s.cmd('settings_update',duration=N/24,fps=24,bloom=.058,grain=.006,vignette=.25,shutter=.12,
          ao=1.3,ao_distance=.36)
    s.group('Doorframe')
    frame(s)
    paint(s)
    face(s)
    light(s,'Hall',(-4.14,3.86,4.8),ZERO,'#99d6ff',152,(1.55,2.55))
    light(s,'Fire',(4.63,-2.04,2.93),ZERO,'#ffa156',62,(1.47,2.8))
    light(s,'Frost',(-2.4,.13,3.57),ZERO,'#b2e5fa',15,(.54,.38))
    s.group('Lens',camera=dict(fov=24,aperture=2.8))
    cam=[]
    aim=[]
    for i in range(N):
        f=.77*ease(-12,64,i)+.23*i/59
        cam.append((-.52*(1-f),-1.12*(1-f)-.019,10.95-6.25*f-1.77*ease(32,41,i)))
        aim.append((.18*(1-f),-.21*(1-f),-.1))
    d=np.subtract(aim,cam)
    s.track('Lens','position',cam)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),2.3*(1-i/59))
                                     for i,(x,y,z) in enumerate(d)])
    s.track('Lens','focus_distance',np.linalg.norm(d,axis=1)-.24+.30*np.array([ease(31,38,i) for i in range(N)]))
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys:
        key['time']=round(key['time']/2,7)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',type=int,nargs='+')
    args=p.parse_args()
    s=scene()
    cli=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    if args.proof:
        for i in args.proof:
            subprocess.run(cli+['--time',str(i/24),'--out',str(s.dir/f'view{i}.png'),
                '--size','960x540','--samples','7'],check=True)
    else:
        subprocess.run(cli+['--anim',str(s.dir),'--fps','24','--frame-format','png',
            '--size','1920x1080','--samples','24'],check=True)
