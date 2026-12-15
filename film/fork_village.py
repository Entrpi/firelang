"""Three workshops on a snowy hillside. The lights are independent of the camera."""
import argparse
from math import atan2, cos, degrees, exp, hypot, pi, radians, sin, tan
import os
import subprocess

import numpy as np
import cv2 as cv

from rounds3d import sheet

from door3d import box, light, spindle
from marionette import Stage
from stage import ease

N=144
FPS=24
NAME='fork-village'
TURN_ON=(13,52,96)
COTTAGES=[(-4.10,0,0,16),(4.10,.07,0,-22),(0,1.44,-5.7,-4)]
FOV=29


def lens(i):
    t=i/(N-1)
    u=.57*t+.43*ease(0,1,t)
    x=-1.1+2.2*u
    return np.array([x,6.3-.7*u,16.4-.8*u]),np.array([-.15*x,1.9,-.9])


def project(i,p):
    eye,aim=lens(i)
    f=aim-eye
    f/=np.linalg.norm(f)
    r=np.cross(f,[0,1,0])
    r/=np.linalg.norm(r)
    up=np.cross(r,f)
    delta=np.asarray(p)-eye
    return [360,202.5]+np.array([r@delta,-up@delta])*202.5/((f@delta)*tan(radians(FOV/2)))


def anchor(i,j,x=0,y=.93,z=1.24):
    a,b,c,v=COTTAGES[j]
    u=radians(v)
    return project(i,(a+x*cos(u)+z*sin(u),b+y,c-x*sin(u)+z*cos(u)))


def camera(s):
    s.group('Lens',camera=dict(fov=FOV,aperture=.51,far=100))
    eyes=[]
    angles=[]
    focus=[]
    for i in range(N):
        eye,aim=lens(i)
        x,y,z=aim-eye
        eyes.append(eye)
        angles.append((degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),0))
        focus.append(np.linalg.norm(aim-eye))
    s.track('Lens','position',eyes)
    s.track('Lens','rotation_euler',angles)
    s.track('Lens','focus_distance',focus)
    s.cmd('camera_set_active',camera='Lens')


def materials(s):
    for name,color,rough,metal in [
        ('Stone','#524956',.79,0),('Frame','#3f241b',.6,0),('Roof','#272836',.43,.13),
        ('Iron','#252134',.42,.44),('Copper','#d88039',.31,.64),('Ochre','#b3682f',.57,.11),
        ('Barn','#ac4033',.74,0),('Blue','#186272',.62,.04),('Cream','#e0b477',.74,0),
        ('Frost','#c1d5f4',.86,0),('Drift','#a3b9dc',.92,0),('Path','#7086ad',.83,0),
        ('Pine','#123239',.85,0),('Fir','#1d4749',.88,0),('Far','#192c48',.92,0),
        ('Cap','#a2bcd5',.89,0),('Shade','#4b719a',.87,0),('Night','#0d1328',.91,0)]:
        s.material(name,color,rough,metal,texture=.18 if metal<.01 else .084,tile=.2)
    s.material('Ice','#567ca2',.43,.1,emissive='#b7dfff',emissive_strength=.58)


def batch(s,name,root,mat,triangles):
    path=s.dir/(name+'.obj')
    pts=np.asarray(triangles).reshape(-1,3)
    with path.open('w') as f:
        np.savetxt(f,pts,fmt='v %.5f %.5f %.5f')
        np.savetxt(f,np.arange(1,len(pts)+1).reshape(-1,3),fmt='f %d %d %d')
    s.group(name,root,material=mat,shape=dict(type='file',path=str(path)))


def height(x,z):
    hill=1.478*np.exp(-(x/3.18)**4-((z+5.7)/3.34)**4)
    ridge=.104*np.maximum(-z-6,0)+.077*np.maximum(abs(x)-6.,0)
    texture=.03*np.sin(x*1.7+.4*z)*np.cos(z*1.2)+.022*np.sin(.3*x+1.74*z)
    return hill+ridge+texture+.07*np.clip(.5+x/5.,0,1)


def ground(s,rng):
    z,x=np.mgrid[-29:9:167j,-24:24:201j]
    xyz=np.stack([x,height(x,z),z],axis=2)
    path=s.dir/'Hillside.obj'
    with path.open('w') as f:
        np.savetxt(f,xyz.reshape(-1,3),fmt='v %.5f %.5f %.5f')
        i=np.arange(x.size).reshape(x.shape)[:-1,:-1].ravel()+1
        np.savetxt(f,np.column_stack([i,i+201,i+202,i+1]),fmt='f %d %d %d %d')
    s.group('Hillside','Entry',material='Drift',shape=dict(type='file',path=str(path)))
    box(s,'Night',(0,3,-27),(60,23,.5))
    # Uneven drifts in the garden. The middle is left clear for the suspended links.
    for _ in range(50):
        x,z=rng.uniform([-10,-6.8],[10,5.8])
        if abs(x)<3.33 and z>-3: continue
        s.ball('Entry','Drift',(x,height(x,z)-.066,z),
               (rng.uniform(.33,.86),rng.uniform(.11,.29),.4),seg=16)


def wood(s,rng):
    stands={m:[] for m in ['Fir','Pine','Far','Cap','Shade']}
    def spire(mat,x,y,z,h,r,phase):
        n=10
        ring=[]
        for i in range(n):
            a=i*2*pi/n+phase
            radius=r*(1+.058*sin(3*a))
            ring.append([x+radius*sin(a),y+.07*r*cos(4*a),z+radius*cos(a)])
        crown=[x+.031*r,y+h,z]
        for i in range(n):
            stands[mat].append((ring[i-1],ring[i],crown))
            stands[mat].append((ring[i],ring[i-1],(x,y,z)))
    def tree(x,z,h,far=False):
        base=height(x,z)-.085
        mat='Far' if far else rng.choice(['Pine','Fir'])
        for j in range(4):
            w=h*(.235-.038*j)
            level=base+(.043+.192*j)*h
            d=h*(.465-.025*j)
            phase=rng.uniform(0,pi/5)
            spire(mat,x,level,z,d,w,phase)
            spire('Shade' if far else 'Cap',x,level+w*.46,z,d-.31*w,.84*w,phase)
    for k in (-1,1):
        for x,z,h in [(6.56,.01,2.97),(5.85,-1.8,3.58),(7.2,-2.6,4.48),
                      (3.11,-3.37,1.91),(2.22,-5.56,1.82),(4.36,-5.24,2.58),
                      (7.53,2.76,3.57),(6.75,2.74,1.84),
                      (1.94,-6.91,1.55),(3.19,-7.73,3.21)]:
            tree(x*k,z+rng.uniform(-.29,.29),h*rng.uniform(.84,1.1))
    for z in (-8.6,-11.1,-14.6,-17.7):
        for x in np.arange(-17,18,1.26):
            h=rng.uniform(1.2,4.17)+min(1,.13*abs(x))
            tree(x+rng.uniform(-.5,.5),z+rng.uniform(-.61,.61),h,True)
    for material,tri in stands.items(): batch(s,'Grove'+material,'Entry',material,tri)


def glow(s):
    rng=np.random.default_rng(6721)
    y,x=np.mgrid[0:1:600j,0:1:480j]
    soft=np.exp(-((x-.51)**2*5.6+(y-.468)**2*5.24))
    ripples=.031*np.sin(x*53+y*4)+.018*np.cos(x*87+y*4)
    warm=soft+cv.resize(rng.normal(0,.084,(5,4)),(480,600),interpolation=cv.INTER_CUBIC)+ripples
    hot=1.11*np.exp(-((x-.58)**2*29+(y-.42)**2*42))
    pane=np.stack([.21+.44*warm+.27*hot,.37+.57*warm+.12*hot,.65+.35*warm],axis=-1)
    path=s.dir/'Amber.png'
    cv.imwrite(str(path),np.uint8(np.clip(pane*255,0,255)))
    return str(path)


def windows(s,j,root,texture):
    pane='Honey'+str(j)
    trim='Frame'
    s.material(pane,'#14192b',.32,.04,emissive='#ffb14b',emissive_strength=.0001,emissive_image=texture)
    def window(x,y,z,w,h,yaw,divisions=2):
        frame=s.group('Pane'+str(s.count),root,(x,y,z),(0,yaw,0))
        box(s,trim,(0,0,0),(w+.11,h+.11,.098),.018,frame)
        u,v=np.meshgrid(np.linspace(0,1,5),np.linspace(0,1,5))
        s.group('Glass'+frame,frame,material=pane,shape=sheet(s,frame,(u-.5)*w,(v-.5)*h,.07+u*0,u,v))
        if w>.6 and yaw==0:
            side=1 if x>0 else -1
            for k in range(4):
                a=side*(.243-k*.051)
                ht=.048+.077*(.5+.5*cos(k*1.52+j*3+side))
                box(s,'Frame',(a,-h/2+ht/2,.08),(.042,ht,.021),.004,frame)
            # A potted herb on the windowsill.
            box(s,'Frame',(-side*.158,-h*.5+.039,.083),(.115,.095,.027),.017,frame)
            for k in [-1,0,1]:
                s.ball(frame,'Pine',(-side*.158+k*.033,-h*.5+.117-(.018 if k else 0),.082),
                       (.022,.072,.018),(0,0,-k*39),seg=9)
        for k in range(1,divisions):
            box(s,trim,(w*(k/divisions-.5),0,.079),(.034,h,.042),.005,frame)
        box(s,trim,(0,h*.134,.079),(w,.035,.042),.005,frame)
        box(s,'Ochre',(0,-h*.5-.061,.034),(w+.2,.087,.212),.014,frame)
        box(s,'Frost',(0,-h*.5-.01,.065),(w+.213,.069,.206),.032,frame)
    for k in (-1,1):
        window(k*.82,.944,1.18,.611,.78,0)
        window(k*1.375,.917,.007,1.132,.744,90*k,3)
    if j==1:
        spindle(s,root,trim,(0,1.989,1.19),.302,.163,.021)
        spindle(s,root,'Copper',(0,1.989,1.279),.254,.077,.016)
        spindle(s,root,pane,(0,1.989,1.327),.212,.037,.012)
        for r in (0,90):
            box(s,trim,(0,1.989,1.353),(.44,.036,.03),.005,root,(0,0,r))
    else:
        window(0,1.954,1.17,.48 if j==0 else .684,.461,0)
    box(s,trim,(0,.683,1.18),(.727,1.331,.156),.025,root)
    box(s,['Blue','Barn','Barn'][j],(0,.69,1.26),(.573,1.182,.094),.015,root)
    box(s,pane,(0,.993,1.308),(.375,.413,.029),.011,root)
    for r in (0,90):
        box(s,trim,(0,.993,1.333),(.439,.032,.038),.005,root,(0,0,r))
    s.ball(root,'Copper',(.193,.58,1.343),(.053,)*3,seg=14)
    for k in range(3):
        box(s,'Stone',(0,.138-.059*k,1.39+k*.167),(.992+.12*k,.192,.28),.02,root)
        box(s,'Frost',(0,.246-.06*k,1.401+k*.167),(.999+.121*k,.042,.272),.019,root)
    a,b,c,v=COTTAGES[j]
    yaw=radians(v)
    levels=[]
    for i in range(N):
        d=i-TURN_ON[j]
        levels.append(ease(-2,2,d)*(1+.36*exp(-((d-2.45)/2.8)**2)+.034*sin(i*.28+j)+.016*sin(i*.49+j)))
    s.track(pane,'emissive_strength',np.asarray(levels)*3.31+.0001)
    for i,(dx,dz,power) in enumerate([(-.88,1.57,11.6),(.88,1.57,11.6),(0,2.12,9.3)]):
        pos=(a+dx*cos(yaw)+dz*sin(yaw),b+.74,c-dx*sin(yaw)+dz*cos(yaw))
        lamp=s.group('Light'+str(j)+str(i),position=pos,
                     light=dict(type='point',color='#ff8a2c',intensity=.001,radius=.367,casts_shadow=False))
        s.track(lamp,'light_intensity',np.asarray(levels)*power+.001)


def cottage(s,j,rng,texture):
    x,y,z,angle=COTTAGES[j]
    root=s.group('House'+str(j),'Entry',(x,y,z),(0,angle,0))
    wall=['Barn','Blue','Cream'][j]
    def b(m,p,d,r=.01,rot=0): box(s,m,p,d,r,root,(0,0,rot))
    b('Stone',(0,.008,0),(2.88,.482,2.465),.05)
    b(wall,(0,.917,0),(2.72,1.471,2.316),.033)
    pitch=[36,41,34][j]
    r=radians(pitch)
    rise=1.364*tan(r)
    h=1.617+rise
    for i in range(14):
        width=2.734*(1-i/14)
        b(wall,(0,1.611+rise*(i+.5)/14,0),(width,rise/14+.006,2.311),.003)
    for k in (-1,1):
        b('Frame',(1.326*k,.927,1.16),(.107,1.539,.101))
        b('Frame',(1.324*k,.927,-1.16),(.115,1.537,.121))
        b('Frame',(1.36*k,1.45,0),(.137,.142,2.768))
        b('Roof',(.81*k,h-.81*tan(r),0),(1.73/cos(r),.142,2.927),.04,-k*pitch)
        b('Frame',(.81*k,h-.81*tan(r)-.06,1.409),(1.73/cos(r),.175,.151),.023,-k*pitch)
        b('Ochre',(.81*k,h-.81*tan(r)-.079,1.49),(1.74/cos(r),.038,.027),.01,-k*pitch)
        b('Frost',(.81*k,h-.81*tan(r)+.141,0),(1.71/cos(r),.224,2.985),.105,-k*pitch)
        for i in range(4):
            lx=.185+.391*i
            s.ball(root,'Frost',(k*lx,h-lx*tan(r)+.15,1.443),
                   (.36,rng.uniform(.115,.165),.082),rot=(0,0,-k*pitch),seg=18)
    b('Frame',(0,1.518,1.18),(2.748,.103,.115))
    b('Frost',(0,h+.147,0),(.284,.204,2.958),.086)
    k=-1 if j!=1 else 1
    b('Barn',(k*.829,h-.219,-.391),(.448,1.113,.454),.023)
    b('Frame',(k*.829,h+.287,-.391),(.59,.157,.577),.022)
    b('Frost',(k*.829,h+.407,-.391),(.633,.132,.628),.062)
    windows(s,j,root,texture)


def flakes(s,rng):
    octa=np.array([(1,0,0),(0,0,1),(-1,0,0),(0,0,-1),(0,1,0),(0,-1,0)])
    faces=np.array([[j,(j+1)%4,5] for j in range(4)]+[[(j+1)%4,j,4] for j in range(4)])
    for i in range(4):
        root=s.group('Flurry'+str(i))
        positions=rng.uniform([-13,-.6,-9],[11,11,6.3],(242,3))
        sizes=rng.uniform(.008,.026,(len(positions),1,1))
        vertices=positions[:,None,:]+octa[None,:,:]*sizes
        batch(s,'Flakes'+str(i),root,'Ice',vertices[:,faces])
        s.track(root,'position',[(.145*sin(.052*t+i)+t*(.006+i*.00087),-t*(.018+i*.0047),0)
                                 for t in range(N)])


def scene():
    s=Stage(NAME,N,.076)
    s.dir=s.dir/'geometry'
    s.dir.mkdir(exist_ok=True)
    s.cmd('settings_update',fps=FPS,duration=N/FPS,grain=.002,bloom=.168,shutter=.18,
          vignette=.37,ao_distance=.41,sharpen=.057)
    s.cmd('world_update',background='solid',color_top='#172e53',color_bottom='#35405c',
          env_intensity=.26,ground=False)
    rng=np.random.default_rng(56147)
    s.group('Entry')
    materials(s)
    ground(s,rng)
    wood(s,rng)
    texture=glow(s)
    for j in range(3): cottage(s,j,rng,texture)
    flakes(s,rng)
    light(s,'Moon',(-5.6,8.61,-5.34),(0,0,0),'#8cbfff',544,(4.1,4.7))
    light(s,'Fill',(4.1,6.36,5.2),(0,1,0),'#a5bbff',191,(5.9,3.5))
    light(s,'Bounce',(0,2.16,6.62),(0,1,0),'#adc9ff',97,(6.8,2.1))
    light(s,'Backlight',(3.41,7.1,-8.74),(0,1.4,-5),'#81bfff',157,(2.8,2.1))
    camera(s)
    for key in s.keys: key['time']=round(key['time']/2,7)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',type=int,nargs='+')
    args=p.parse_args()
    s=scene()
    path=s.write()
    out=s.dir.parent
    cli=[os.environ['NANORENDER'],'render',str(path),'--ray-tracing','quick']
    if args.proof:
        for n in args.proof:
            subprocess.run(cli+['--size','960x540','--time',str(n/FPS),
                            '--samples','10','--out',str(out/f'proof{n}.png')],check=True)
    else:
        subprocess.run(cli+['--anim',str(out),'--fps',str(FPS),'--frame-format','png',
                        '--samples','18','--size','1920x1080'],check=True)
