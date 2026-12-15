"""Eleven Minutes Late • The unattended bicycle, 4½ seconds at 24 fps."""
from collections import defaultdict
from math import sin, cos, radians, degrees, atan2, hypot, pi, tan
import os
import sys
import subprocess
from pathlib import Path

import cv2 as cv
import numpy as np

from stage import BUILD, H, W, ease, soft
from marionette import Stage
from valley3d import Set, fir

COUNT=108
FPS=24
WORK='bicycle-set'
OUTPUT=BUILD/'bicycle'
ROOT='Winter'
FOV=35
TAU=pi*2


class Street(Set):
    """Static village batched by material, with separate bicycle and wheel rigs."""
    def __init__(self):
        self.s=Stage(WORK,COUNT//2,.42)
        self.s.lines[0]['args'].update(fps=FPS,shutter=.42,bloom=.03,
                                       ao=1.62,ao_distance=.19,sharpen=.08)
        self.s.lines[1]['args'].update(color_top='#94baf4',color_bottom='#82788c',
                                      env_intensity=.62)
        self.polys=defaultdict(list)
        self.r=np.random.default_rng(9743)
        self.pose()
        s=self.s
        s.group(ROOT,position=(-.326,0,0))
        for m,v in dict(bark='492e2b',iron='211f25',wall='bda283',stone='826b63',
                        rose='975848',roof='773b32',tile='445065',shutters='153132',
                        slate='2f3951',spruce='142b30',pine='173730',fir='1b3840',
                        road='364055',edge='647287',lichen='878063',straw='79523c',
                        saddle='6f2f20',grip='865038',rubber='39313b',cream='ffefce',
                        weave='ae6940',willow='dda059',teal='38b8b4',rosebud='f44b64',
                        silk='fdb794',frost='bdd0dc',ice='dde6ef',marks='ad9b88').items():
            s.material(m,'#'+v,texture=.8 if m in ['saddle','cream','ice'] else 0,tile=.065)
        s.material('red','#db1721',rough=.25,metal=.19,clearcoat=.47)
        s.material('brass','#d69a56',rough=.28,metal=.62)
        s.material('chrome','#c7cfdf',rough=.22,metal=.81)
        s.material('spoke','#47465b',rough=.31,metal=.55)
        for m,col,k in [('lit','#ffa44c',2.7),('gold','#ff7d16',1.5),
                        ('dim','#f78239',.48),('bulb','#ffc17c',6.2)]:
            s.material(m,'#432413',emissive=col,emissive_strength=k)

    def write(self):
        for m,polys in self.polys.items():
            path=self.s.dir/(m+'.obj')
            with path.open('w') as f:
                np.savetxt(f,np.vstack(polys),fmt='v %.6f %.6f %.6f')
                n=1
                for p in polys:
                    f.write('f '+' '.join(str(i) for i in range(n,n+len(p)))+'\n')
                    n+=len(p)
            self.s.group(m+'.mesh',ROOT,material=m,shape=dict(type='file',path=str(path)))
        return self.s.write()


def wood(g,x,z,a):
    b,r=g.box,g.r
    g.pose(x,0,z,a)
    w,h,d=r.uniform(2.25,3.2),r.uniform(1.6,2.7),r.uniform(2.,3.)
    m=r.choice(['wall','stone','rose'])
    roof=r.choice(['roof','tile','slate'])
    b(m,0,h*.5-.15,0,w,h+.3,d)
    l=.5*w
    g.faces(m,[(-l,h,d*.5),(l,h,d*.5),(0,h+l*.72,d*.5),
               (-l,h,-d*.5),(l,h,-d*.5),(0,h+l*.72,-d*.5)],[(0,1,2),(4,3,5)])
    for i in [-1,1]:
        b(roof,i*l*.5,h+l*.36,0,1.235*l+.23,.13,d+.45,-i*.624)
        b('frost',i*l*.5,h+l*.36+.079,0,1.235*l+.18,.067,d+.39,-i*.624)
        x=i*l*.61
        b('shutters',x,1,d*.5,.78,.96,.1)
        b(r.choice(['lit','gold','dim']),x,1,d*.5+.053,.58,.76,.049)
        b('iron',x,1,d*.5+.085,.046,.76,.03)
        b('iron',x,1,d*.5+.085,.58,.042,.03)
        b('lit',i*l,1.13,.25,.047,.46,.49)
    b('shutters',0,.61,d*.5,.56,1.28,.12)
    b('dim',0,h+.26,d*.5,.28,.34,.045)
    b('rose',-.55*l,h+.45*l,-.42,.33,1.29,.36)
    g.pose()


def lamp(g,x,z):
    b=g.box
    b('iron',x,1.31,z,.087,2.62,.087)
    b('iron',x,.23,z,.19,.5,.19)
    b('brass',x,.51,z,.144,.055,.144)
    b('iron',x,2.54,z,.35,.06,.35)
    b('bulb',x,2.78,z,.227,.42,.227)
    for a in (-.134,.134):
        for c in (-.134,.134):
            b('iron',x+a,2.78,z+c,.031,.42,.031)
    b('iron',x,3,z,.46,.086,.46)
    b('frost',x,3.06,z,.371,.054,.371)
    b('iron',x,3.14,z,.1,.17,.1)
    if z>-13:
        g.s.group(f'Gas.{x}.{z}',position=(x*.83-.326,2.6,z+.3),
                  light=dict(type='point',color='#ffa553',radius=.33,intensity=43,casts_shadow=False))


def village(g):
    b,r=g.box,g.r
    b('road',0,-.112,-20,75,.2,80)
    for d in [-1,1]:
        b('edge',d*12,-.068,-20,21.4,.13,60)
        for i in range(88):
            z=4-i*.55
            b('stone',d*1.37,.008,z,.16,.109,.529)
            b('frost',d*1.37,.064,z,.157,.023,.519)
        for i in range(10):
            z=-2.66-i*4.53+.4*d
            lamp(g,1.78*d,z)
            wood(g,d*r.uniform(4.4,5.2),z-1.25,-d*r.uniform(.34,1.2))
            fir(g,d*2.96,0,z+1.16,r.uniform(2.6,4.4))
        for i in range(180):
            x,z=d*r.uniform(1.53,3),r.uniform(-12,2)
            g.s.ball(ROOT,'frost',(x,-.045,z),(r.uniform(.08,.46),r.uniform(.08,.29),.28),seg=9)
    for i in range(95):
        x,z=r.uniform(-32,32),r.uniform(-49,-42)
        fir(g,x,0,z,r.uniform(3.,9.))
    # Dry reeds between the snow and the stones.
    for i in range(25):
        z=r.uniform(-2.,1.4)
        x=r.uniform(1.51,1.78)
        for j in range(9):
            h=r.uniform(.11,.38)
            bend=r.uniform(-.15,.089)
            g.rod('lichen' if j%2 else 'straw',(x,.015,z),(x+bend,h,z+r.uniform(-.08,.08)),.0037)
    # Granular frost on the tarmac. Leave a lane free between the kerbs.
    for n in range(940):
        x,z=r.uniform(-2,2),r.uniform(-3,1.5)
        if r.random()>.115+.32*abs(x): continue
        w=r.uniform(.003,.021)
        b(r.choice(['edge','frost','iron']),x,-.012,z,w,.0026,w*.58,r.uniform(-.2,.2))


def ring(s,parent,m,center,r,t,a=0,b=TAU,angle='z',steps=120,sides=13):
    pts=[]
    for phi in np.linspace(a,b,steps):
        x,y,z=r*cos(phi),r*sin(phi),0.
        if angle=='y': x,y,z=x,0.,y
        pts.append(np.add(center,(x,y,z)))
    s.curve(parent,m,pts,t,sides=sides,steps=steps)


def spoke_wheel(s,x):
    side='Front' if x>0 else 'Rear'
    bracket=s.group('Fork'+side,'Ruby',(x,0,0),(0,1.4 if x>0 else 0,0))
    parent=s.group(side,bracket)
    def line(m,a,b,r=.003):
        s.curve(parent,m,[a,b],r,sides=8,steps=2)
    ring(s,parent,'cream',(0,0,0),.248,.023,sides=25)
    for d in [-1,1]:
        ring(s,parent,'red',(0,0,d*.019),.241,.0029)
        ring(s,parent,'rubber',(0,0,d*.008),.269,.0028)
        ring(s,parent,'chrome',(0,0,d*.006),.221,.008)
        ring(s,parent,'brass',(0,0,d*.027),.033,.006,steps=48)
    line('chrome',(0,0,-.054),(0,0,.054),.024)
    s.ball(parent,'brass',(0,0,.055),(.017,.017,.011),seg=18)
    for j in range(24):
        a=j*TAU/24
        d=1 if j%2==0 else -1
        start=a+(.38 if j%4<2 else -.38)
        line('spoke',(.032*cos(start),.032*sin(start),d*.027),
             (.22*cos(a),.22*sin(a),0),.00163)
        line('chrome',(.204*cos(a),.204*sin(a),.003),(.218*cos(a),.218*sin(a),0),.0033)
    # A clustered reflector and a single spoke bead make the freewheel legible.
    s.ball(parent,'gold',(.164,.015,.014),(.019,.049,.009),seg=27)
    for j in range(3):
        s.ball(parent,'teal',(-.152+j*.016,0,.006),(.009,.009,.009),seg=14)
    ring(s,bracket,'red',(0,0,0),.292,.012,.29*pi,.975*pi,steps=55)
    for d in [-1,1]:
        s.curve(bracket,'chrome',[(0,0,d*.04),(-.256,.108,d*.027)],.004,steps=2)


def bicycle(s):
    body=s.group('Ruby',position=(0,.112,0),rotation=(-74,-6,3.8))
    spoke_wheel(s,-.47)
    spoke_wheel(s,.47)
    def pipe(m,r,*pts):
        s.curve(body,m,pts,r,sides=16,steps=21 if len(pts)>2 else 2)
    for d in [-1,1]:
        z=.044*d
        pipe('red',.012,(-.47,0,z),(-.255,-.008,z),(-.088,-.04,0))
        pipe('red',.012,(-.47,0,z),(-.295,.222,z),(-.176,.308,0))
        pipe('red',.016,(.47,0,z),(.423,.107,z),(.361,.252,z),(.34,.312,0))
    pipe('red',.024,(-.089,-.039,0),(-.187,.353,0))
    pipe('red',.029,(-.089,-.039,0),(.058,.018,0),(.192,.139,0),(.356,.299,0))
    pipe('red',.021,(-.134,.14,0),(.019,.145,0),(.195,.234,0),(.322,.374,0))
    pipe('red',.029,(.35,.266,0),(.303,.424,0))
    pipe('chrome',.015,(.31,.4,0),(.278,.502,0))
    pipe('chrome',.016,(-.177,.305,0),(-.213,.426,0))
    s.ball(body,'saddle',(-.213,.424,0),(.125,.04,.077),(0,0,-4))
    s.ball(body,'cream',(-.234,.444,.001),(.095,.026,.079))
    s.ball(body,'red',(-.234,.457,.001),(.095,.021,.079))
    # Bell, grips, handbrake, and ribbons caught on the high bar.
    pipe('chrome',.013,(.201,.53,-.306),(.259,.518,-.155),(.28,.5,0),
                         (.259,.518,.155),(.201,.53,.306))
    for d in [-1,1]:
        pipe('grip',.021,(.247,.53,d*.19),(.191,.53,d*.31))
        s.ball(body,'brass',(.19,.53,d*.311),(.021,.021,.019))
    s.ball(body,'brass',(.246,.547,.162),(.038,.031,.036))
    pipe('spoke',.004,(.272,.541,.164),(.405,.543,.14),(.45,.43,.12),(.344,.283,.018))
    for j,m in enumerate(['rosebud','silk','teal']):
        end=.107*j
        pipe(m,.0065,(.193,.533,.312),(.158,.57,.18),(.11+end,.588,.07),
             (.086+end,.65,-.096),(.104+end,.714,-.313))
    # Chain, sprocket and the small rubber pedals.
    crank=(-.089,-.039,.064)
    pipe('chrome',.031,(-.089,-.039,-.08),(-.089,-.039,.082))
    s.ball(body,'brass',(-.089,-.039,.082),(.019,.019,.012))
    s.ball(body,'chrome',(.183,.533,.294),(.022,.023,.019))
    ring(s,body,'chrome',crank,.094,.009)
    for u in np.arange(5)*TAU/5:
        pipe('chrome',.008,crank,(-.089+.087*cos(u),-.039+.087*sin(u),.064))
    ring(s,body,'spoke',(-.47,0,.063),.043,.006,steps=31)
    pipe('spoke',.006,(-.47,.043,.063),(-.089,.057,.064))
    pipe('spoke',.006,(-.47,-.043,.063),(-.089,-.134,.064))
    for d in [-1,1]:
        x,y=-.089-d*.089,-.039-d*.084
        pipe('chrome',.012,(-.089,-.039,d*.075),(x,y,d*.075))
        length=.166 if d>0 else .115
        pipe('rubber',.023,(x,y,d*.072),(x,y,d*length))
        s.ball(body,'brass',(x,y,d*.076),(.016,.016,.011),seg=16)
        pipe('gold',.007,(x,y-.019,d*.096),(x,y-.019,d*(length-.005)))
    # Wicker basket around a flared oval. The base sits on a chrome rack.
    for i in range(14):
        q=i/13
        center=(.506,.314+.185*q,0)
        ring(s,body,'willow' if i%2 else 'weave',center,.081+.029*q,.0068,angle='y',steps=44)
    for j in range(26):
        u=TAU*j/26
        pipe('willow',.004,(.506+.087*cos(u),.312,.087*sin(u)),(.506+.116*cos(u),.506,.116*sin(u)))
    pipe('chrome',.007,(.35,.319,0),(.61,.319,0))
    s.ball(body,'weave',(.506,.315,0),(.082,.007,.082))


def camera(t):
    k=.47*t/4.5+.53*ease(0,4.43,t)
    x,y,z=-.29+.92*k,.767+.474*k,2.23-.807*k
    dx,dy=x-.192*k,y-(.322-.122*k)
    return (x,y,z),(degrees(atan2(-dy,hypot(dx,z))),degrees(atan2(dx,z)),0),hypot(x,y-.135,z)


def make():
    g=Street()
    s=g.s
    village(g)
    bicycle(s)
    s.group('East',position=(5,9,-4),look_at=(0,0,0),
            light=dict(type='sun',color='#89aee9',intensity=.82,radius=7))
    for i,(p,c,power,size) in enumerate([
        ((-1.6,2,-1.72),'#ffac6e',85,(1.3,1.4)),((1.2,2.,1.4),'#a4cafa',42,(2.,1.1))]):
        s.group('K'+str(i),position=p,look_at=(0,0,0),
                light=dict(type='area',intensity=power,color=c,size=size))
    s.group('Lens',camera=dict(fov=FOV,near=.02,far=85,aperture=2.8,focus_distance=2))
    s.cmd('camera_set_active',camera='Lens')
    for n in range(COUNT):
        t=n/FPS
        pos,rot,focus=camera(t)
        q=1-max(0,1-t/3.94)**2.1
        for target,prop,value in [('Lens','position',pos),('Lens','rotation_euler',rot),
                                  ('Lens','focus_distance',focus),('Front','rotation_euler',[0,0,-1263*q])]:
            s.keys.append(dict(target=target,property=prop,time=t,value=value,ease='linear'))
    return g.write()


def depths(path):
    for n in range(COUNT):
        dest=BUILD/WORK/f'range_{n:05}.png'
        subprocess.run([os.environ['NANORENDER'],'render',str(path),'--pass','depth',
                        '--size','960x540','--samples','1','--out',str(dest),
                        '--time',str(n/FPS)],check=True,stdout=subprocess.DEVNULL)


def snowfall(im,n,depth,flakes):
    # Fixed world-space crystals drift past the moving lens. Respect the
    # depth of the model, including the wire spokes and shadowed pavement.
    t=n/FPS
    eye,(pitch,yaw,_),_=camera(t)
    a,b=radians(pitch),radians(yaw)
    rotation=np.array([[cos(b),sin(a)*sin(b),-cos(a)*sin(b)],
                       [0,cos(a),sin(a)],[-sin(b),sin(a)*cos(b),-cos(a)*cos(b)]])
    points=flakes[:,:3].copy()
    points[:,0]+=t*.126+.044*np.sin(flakes[:,3]*11+t*2.2)
    points[:,1]-=t*(.15+.19*flakes[:,3])
    points[:,2]+=.106*t
    p=(points-eye)@rotation
    p=p[p[:,2]>.45]
    f=H*.5/tan(radians(FOV)*.5)
    screen=p[:,:2]*np.array([f,-f])/p[:,2:]+[W/2,H/2]
    light=np.zeros((H,W),np.uint8)
    visible=(screen[:,0]>=0)&(screen[:,1]>=0)&(screen[:,0]<W)&(screen[:,1]<H)
    for (x,y),(_,height,z) in zip(screen[visible],p[visible]):
        if z>depth[int(y/2),int(x/2)]+.06: continue
        radius=1.26/z+.34
        amp=min(82.,82.*z)
        cv.circle(light,(round(x*16),round(y*16)),round(16*radius),amp,-1,cv.LINE_AA,4)
    light=cv.GaussianBlur(light,(5,5),.89)
    cv.add(im,cv.merge([light]*3),dst=im)


def finish():
    OUTPUT.mkdir(exist_ok=True,parents=True)
    r=np.random.default_rng(1122)
    flakes=r.uniform((-4,.01,-8,0),(4,4,1.4,1),(1630,4))
    for n in range(COUNT):
        t=n/FPS
        base=cv.imread(str(BUILD/WORK/f'frame_{n:05}.png'),cv.IMREAD_COLOR)
        depth=cv.imread(str(BUILD/WORK/f'range_{n:05}.png'))
        assert base.shape==(H,W,3) and depth.shape==(H//2,W//2,3)
        # Invert NanoRender's depth legend. Extinction increases with
        # distance through the cold air, with a little more haze at dawn.
        q=depth.astype('f')
        delta=np.where(q[:,:,2]>48,(48-q[:,:,2])/207,(169-q[:,:,1])/147)
        delta=np.minimum(.996,delta)
        z=(1+.12*delta/(1-np.abs(delta)))*camera(t)[-1]
        trans=np.exp(-np.maximum(0,z-2.54)*.096)
        far=cv.GaussianBlur(trans,(0,0),7.5)
        trans=cv.resize(cv.GaussianBlur(trans*.14+.86*far,(5,5),1.3),(W,H))
        sky=np.empty_like(base[:,:,:3])
        sky[:]=(121,101,62)
        out=cv.blendLinear(base[:,:,:3],sky,trans,1-trans)
        bright=cv.subtract(base,(175,165,128,0))
        glow=cv.subtract(out,(148,130,105,0))
        glare=cv.transform(bright,np.float32([[.27,0,0],[0,.58,0],[0,0,.87]]))
        for sigma,weight in [(7,.28),(28,.45),(60,.27)]:
            cv.addWeighted(out,1,soft(glare,sigma),weight,0,dst=out)
        for blur,weight in [(6,.24),(32,.25),(74,.14)]:
            cv.addWeighted(out,1,soft(glow,blur),weight,0,dst=out)
        out=cv.transform(out,np.float32([[1.0,.026,.017],[.045,.95,.029],[.013,.012,.93]]))
        snowfall(out,n,z,flakes)
        assert cv.imwrite(str(OUTPUT/f'frame_{n:05}.png'),out,[cv.IMWRITE_PNG_COMPRESSION,1])
        if n%24==0: print(n,'/ 108',flush=True)


if __name__=='__main__':
    path=make()
    cli=[os.environ['NANORENDER'],'render',str(path),'--ray-tracing','quick']
    if '--proof' in sys.argv:
        for n in [0,54,107]:
            subprocess.run(cli+['--time',str(n/FPS),'--size','1280x720','--samples','10',
                                '--out',str(BUILD/f'bicycle-proof{n}.png')],check=True)
    else:
        subprocess.run(cli+['--anim',str(BUILD/WORK),'--fps','24','--frame-format','png',
                             '--size','1920x1080','--samples','24'],check=True)
        depths(path)
        finish()
