"""Radio Hill. Procedural clay village and one continuous, 24 Hz tracking shot."""
from collections import defaultdict
from functools import lru_cache
from math import sin, cos, pi, atan2, hypot, degrees, radians, tan
import os, subprocess, sys

import cv2 as cv
import numpy as np
from marionette import Stage
from stage import BUILD, H, W, ease, gain, soft

NAME = 'valley3d'
FPS = 24
FOV = 34
ROOT = 'Valley'
N = 5*FPS


def lens(t):
    u = t/5
    a = .58*u+.42*ease(0,1,u)
    x,y,z = 6.1-8*a, 5.8-2.0*a, 29.-11.8*a
    pitch = atan2(3.56-y,hypot(z,x))
    return (x,y,z), (degrees(pitch),degrees(atan2(x,z)),0)


# Static objects become one indexed geometry batch per finish.
class Set:
    def __init__(self):
        self.s = Stage(NAME,60,.4)
        self.s.lines[0]['args'].update(fps=FPS, exposure=.49, shutter=.3,
                                      ao=1.12, ao_distance=.38, bloom=.085)
        self.s.lines[1]['args'].update(color_top='#7daae4', color_bottom='#8f6952',env_intensity=.92)
        self.s.group(ROOT)
        self.r = np.random.default_rng(1979)
        self.polys = defaultdict(list)
        self.pose()
        colors = dict(moss='34352a', heath='414036', peak='162532', fir='172f2b',
                      pine='244239', spruce='192d34', bark='493326', paving='856750',
                      cream='d7ac78', stone='907a66', lime='c1a488', rose='aa7159',
                      brick='733c32', iron='32303a', coal='151724', blue='30414e',
                      slate='455464', rust='883e31', copper='bd7545', mail='943027',
                      paint='174442', eaves='392b2b', post='c5a76a')
        for k,v in colors.items():
            self.s.material(k,'#'+v,rough=.55 if k in ['iron','slate','copper'] else .8,
                            metal=.48 if k in ['iron','copper'] else 0)
        for mat,col,mag in [('honey','#ff9a33',1.5),('lamp','#ffb047',3.6),
                            ('amber','#ec7223',.66), ('desk','#ff932d',2.6),
                            ('signal','#ff0802',7), ('tv1','#53cafe',.88), ('tv2','#47cfef',.85)]:
            self.s.material(mat,'#19110a',emissive=col,emissive_strength=mag)

    def pose(self,x=0,y=0,z=0,a=0):
        self.origin = np.array([x,y,z])
        self.basis = np.array([[cos(a),0,-sin(a)],[0,1,0],[sin(a),0,cos(a)]])

    def faces(self,m,p,indices):
        v = np.array(p)@self.basis+self.origin
        for f in indices:
            self.polys[m].append(v[list(f)])

    def box(self,m,x,y,z,w,h,d,roll=0):
        p = corners*[w,h,d]
        if roll:
            c,s = cos(roll),sin(roll)
            p = p@np.array([[c,s,0],[-s,c,0],[0,0,1]])
        self.faces(m,p+[x,y,z],sides)

    def rod(self,m,p,q,r):
        delta=np.subtract(q,p)
        v=delta/np.linalg.norm(delta)
        a=np.cross(v,[0,0,1] if abs(v[2])<.9 else [0,1,0])
        a=a*r/np.linalg.norm(a)
        b=np.cross(a,v)
        self.faces(m,corners@np.array([2*a,delta,2*b])+(np.add(p,q)*.5),sides)

    def write(self):
        for mat,shapes in self.polys.items():
            path=self.s.dir/(mat+'.obj')
            with path.open('w') as f:
                np.savetxt(f,np.vstack(shapes),fmt='v %.5f %.5f %.5f')
                i=1
                for poly in shapes:
                    f.write('f '+' '.join(str(j) for j in range(i,i+len(poly)))+'\n')
                    i+=len(poly)
            self.s.group('Mesh.'+mat,ROOT,material=mat,shape=dict(type='file',path=str(path)))
        for i in range(N):
            t=i/FPS
            pos,rot=lens(t)
            for target,prop,value in [('Dolly','position',pos),('Dolly','rotation_euler',rot),
                    ('Dolly','focus_distance',np.linalg.norm(pos)),
                    ('tv1','emissive_strength',.65+.32*sin(t*7)+.17*cos(t*16)),
                    ('tv2','emissive_strength',.78+.29*sin(t*9)+.21*cos(t*13)),
                    ('signal','emissive_strength',1.66+3*(.5+.5*cos(t*pi))**2)]:
                self.s.keys.append(dict(target=target,property=prop,time=t,value=value,ease='linear'))
        self.s.group('Dolly',camera=dict(fov=FOV,near=.05,far=158,aperture=.42,focus_distance=28))
        self.s.cmd('camera_set_active',camera='Dolly')
        return self.s.write()


corners=np.array([[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1],
                  [-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1]])*.5
sides=[(0,1,2,3),(5,4,7,6),(4,0,3,7),(1,5,6,2),(3,2,6,7),(0,4,5,1)]


def land(x,z):
    return (-1.25 + 1.25*np.exp(-(x/6.7)**4-(z/5.6)**4)
            + .149*max(0,-z-5) + .067*max(0,abs(x)-5)
            + .45*sin(.42*x+.3*z)*sin(.36*z) + .25*sin(z*.24+x*.17))


def ground(g):
    r=g.r
    pts=[]
    for z in range(-52,24):
        for x in range(-54,55):
            pts.append((x,land(x,z)+r.uniform(-.07,.07),z))
    g.faces('moss',pts,[(i,i+109,i+110,i+1) for i in range(len(pts)-109) if i%109!=108])
    for d in [31,44,65]:
        for x in range(-70,72,7):
            y = 4.1+.072*abs(x)+.082*d+1.2*sin(x*.19+d)+r.uniform(-.55,.55)
            g.s.ball(ROOT,'peak' if d>32 else 'spruce',(x,-5,-d),(13,y+5,6),seg=17)


def fir(g,x,y,z,h):
    r=g.r
    m=r.choice(['pine','fir','spruce'])
    g.box('bark',x,y+h*.22,z,h*.06,h*.57,h*.06)
    a=np.arange(8)*pi/4+r.random()
    for j in range(3):
        w=h*(.2-.033*j)
        py=y+h*(.21+.19*j)
        ring=[(x+w*sin(u),py+r.uniform(-.04,.04)*h,z+w*cos(u)) for u in a]
        apex=(x,py+(.43-.015*j)*h,z)
        g.faces(m,ring+[apex],[(k,(k+1)%8,8) for k in range(8)])


def cottage(g,x,z,tv=False):
    r,b=g.r,g.box
    y=land(x,z)
    g.pose(x,y,z,r.uniform(-.59,.59))
    wall=r.choice(['cream','lime','rose','stone'])
    roof=r.choice(['brick','rust','slate','blue','iron'])
    w,h,d=r.uniform(1.7,2.6),r.uniform(1.24,1.87),r.uniform(1.6,2.23)
    b(wall,0,h*.5-.32,0,w,h+.64,d)
    pitch=r.uniform(.47,.72)
    rise=tan(pitch)*w*.5
    g.faces(wall,[(-w*.5,h,d*.5),(w*.5,h,d*.5),(0,h+rise,d*.5),
                  (-w*.5,h,-d*.5),(w*.5,h,-d*.5),(0,h+rise,-d*.5)],
            [(0,1,2),(4,3,5)])
    for di in (-1,1):
        b(roof,di*(w*.25+.043),h+.5*rise,0,(w*.52+.17)/cos(pitch),.135,d+.34,-di*pitch)
        pane = r.choice(['amber','amber','honey','coal','honey'])
        if tv and di==1: pane=r.choice(['tv1','tv2'])
        wx=di*w*.296
        b('eaves',wx,.81,d/2+.02,.48,.59,.06)
        b(pane,wx,.81,d/2+.06,.39,.5,.032)
        b('eaves',wx,.81,d/2+.081,.032,.51,.04)
        b('eaves',wx,.84,d/2+.083,.41,.035,.04)
        b(r.choice(['amber','coal','honey']),di*(w*.5+.01),.8,0,.04,.43,.36)
    b('eaves',0,.46,d*.5+.03,.45,1,.08)
    b('amber' if x%4>1.4 else 'eaves',0,h+.19,d*.5+.017,.26,.27,.041)
    b('eaves',0,h+.19,d*.5+.048,.021,.29,.03)
    b('brick',-.30*w,h+rise-.06,-.36,.25,1.1,.25)
    b('stone',-.30*w,h+rise+.5,-.36,.32,.09,.32)
    if z>0:
        b('iron',.24,h+rise+.48,.07,.025,1.03,.025)
        b('iron',.24,h+rise+.9,.07,.97,.025,.025)
        for i in range(6):
            b('iron',-.16+.16*i,h+rise+.9,.07,.024,.025,.42)
    g.pose()


def town(g):
    r=g.r
    for i in range(8):
        for k in range(-6,7):
            x=4.48*k+r.uniform(-1.1,1.1)
            z=-5.7-i*4.2+r.uniform(-1.1,1.1)
            cottage(g,x,z,(i+k)%12==3)
            fir(g,x+1.77,land(x+1.77,z),z,r.uniform(1.92,4.4))
    for i in range(300):
        x,z=r.uniform(-46,46),r.uniform(-27,-24)
        fir(g,x,land(x,z),z,r.uniform(3,7.1))
    for di in [-1,1]:
        for i in range(4):
            for k in range(4):
                x,z=di*(7+4*k+r.uniform(-.7,.7)),4.22*i+r.uniform(-1.1,1.)
                cottage(g,x,z,k==0 or i==0)
                fir(g,x+1.78,land(x+1.78,z),z,r.uniform(2.1,4.62))
    for x,z in [(-3.75,9),(4.65,8.8),(.8,15.75),(-3.65,14),(5.,13)]:
        cottage(g,x,z,True)


def office(g):
    b=g.box
    b('stone',0,-.24,0,7,.98,3.92)
    b('mail',0,1.32,-.1,6.8,2.15,3.32)
    b('coal',0,2.4,0,7.42,.23,3.91)
    b('copper',0,2.48,0,7.45,.043,3.94)
    b('slate',0,2.56,0,7.2,.15,3.68)
    b('post',0,1.18,1.59,6.79,1.98,.13)
    b('paint',-1.84,1.18,1.72,1.03,2,.12)
    b('amber',-1.84,1.6,1.8,.74,.73,.04)
    for j in range(5):
        x=-.72+j*.86
        b('eaves',x,1.4,1.66,.85,1.47,.1)
        b('desk' if j%2 else 'honey',x,1.4,1.72,.76,1.35,.032)
        b('eaves',x,1.79,1.764,.8,.05,.06)
        b('eaves',x,1.4,1.758,.039,1.36,.052)
    for j in range(4):
        b('iron',-1.8,.16-.113*j,1.92+.25*j,1.76,.19,.26)
    b('iron',0,.69,1.9,6.89,.079,.4)
    b('honey',-2.92,1.38,1.68,.52,1.18,.052)
    # Sorting desk in the warm bay windows.
    for j in range(29):
        x=g.r.uniform(-.97,2.71)
        h=g.r.uniform(.04,.32)
        b('eaves',x,.71+h/2,1.78,.16,h,.1)
    b('blue',1.6,2.87,-.7,1.07,.64,.63)
    for j in range(6):
        b('iron',1.6,2.71+j*.059,-.37,.86,.021,.048)
    for x in [-3.13,3.13]:
        b('copper',x,2.21,1.89,.2,.05,.26)
        b('lamp',x,2.12,1.89,.13,.12,.15)
    b('mail',-3.34,.72,2.22,.38,.97,.44)
    b('coal',-3.34,1,2.45,.27,.06,.042)
    b('iron',-3.34,.25,2.22,.43,.21,.5)
    # Four-leg tapered lattice and pilot light.
    x,z=-.53,-.68
    for j in range(8):
        y=2.65+.64*j
        a=.43-.043*j
        c=a-.043
        for d in [-1,1]:
            for e in [-1,1]:
                p=(x+d*a,y,z+e*a)
                g.rod('copper',p,(x+d*c,y+.64,z+e*c),.024)
                g.rod('iron',p,(x-d*c,y+.64,z+e*c),.012)
                g.rod('iron',p,(x+d*c,y+.64,z-e*c),.012)
            b('copper',x,y,z+d*a,2*a,.038,.038)
            b('copper',x+d*a,y,z,.038,.038,2*a)
    b('iron',x,7.96,z,.053,.59,.053)
    g.s.ball(ROOT,'signal',(x,8.26,z),(.104,.126,.104),seg=20)
    g.s.ball(ROOT,'cream',(x+.36,6.31,z),(.088,.34,.34),(0,-32,-14),seg=24)
    g.rod('iron',(x,6.14,z),(x+.36,6.31,z),.052)


def garden(g):
    r,b=g.r,g.box
    for i in range(48):
        z=2.95+i*.254
        x=-1.97+.39*(z-3)-.44*sin((z-3)*.87)
        for k in [-1,0,1]:
            tx=x+k*.53
            b('paving' if r.random()<.66 else 'stone',tx,land(tx,z)-.075,z,.515,.35,.24)
    for x in np.arange(-4.37,4.41,.27):
        if abs(x+1.88)<.81: continue
        y=land(x,3.46)
        b('bark',x,y+.34,3.46,.089,.89,.093)
        b('stone',x,y+.796,3.46,.1,.056,.11)
        for ly in [.23,.63]:
            b('bark',x,y+ly,3.39,.29,.071,.093)
    for d in [-1,1]:
        x=3.85*d
        b('iron',x,.84,3.56,.08,2.4,.08)
        b('lamp',x,1.96,3.56,.20,.33,.2)
        b('iron',x,2.15,3.56,.39,.08,.39)
        b('copper',x,2.22,3.56,.23,.091,.23)
        b('iron',x,1.76,3.56,.27,.11,.27)
        for k in range(5):
            x=d*(4.6+.31*k)
            z=-2.1+1.35*k
            fir(g,x,land(x,z),z,r.uniform(2.61,4.2))
    # Bundles of phone wire sagging from turned wooden poles.
    for d in [-1,1]:
        pts=[]
        for i in range(4):
            x,z=d*(5.1+.39*i),-4+i*4.3
            y=land(x,z)+3.15
            pts.append([x,y,z])
            b('bark',x,y-1.7,z,.122,3.75,.122)
            b('copper',x,y,z,1.59,.09,.099)
            for j in [-1,0,1]:
                b('post',x+j*.68,y+.117,z,.077,.14,.1)
        for j in [-1,0,1]:
            path=[]
            for i,p in enumerate(pts):
                path.append(np.array(p)+[j*.68,.167,0])
                if i<3: path.append((np.add(p,pts[i+1]))*.5+[j*.68,-.36,0])
            g.s.curve(ROOT,'iron',path,.012,steps=34,sides=5)
    for i in range(62):
        x,z=r.uniform(-5,5),r.uniform(3.68,5.78)
        if abs(x+1.97-.39*(z-3)+.44*sin((z-3)*.87))<1.22: continue
        g.s.ball(ROOT,r.choice(['fir','pine','moss']),(x,land(x,z),z),
                 (r.uniform(.11,.51),r.uniform(.18,.52),.28),seg=9)
    b('iron',-2.92,1.35,1.74,.031,1.2,.063)
    b('iron',-2.92,1.58,1.74,.54,.043,.063)
    b('iron',-1.84,1.61,1.84,.041,.75,.058)
    b('iron',-1.84,1.57,1.84,.79,.042,.058)
    b('copper',-1.51,1,1.86,.09,.213,.061)
    b('copper',-1.51,.6,1.86,.094,.043,.061)
    for x in [-2.92,-.537,1.09]:
        b('iron',x,1.01,1.84,.061,.49,.05)
        b('iron',x,1.25,1.84,.35,.12,.13)
        b('lamp',x,1.17,1.84,.22,.04,.062)


def make():
    g=Set()
    ground(g)
    town(g)
    office(g)
    garden(g)
    g.s.group('Dawn',position=(5,13,16),look_at=(0,0,0),
              light=dict(type='sun',intensity=.21,color='#b3b8d6',radius=10,casts_shadow=False))
    g.s.group('Moon',position=(-15,24,-9),look_at=(0,0,0),
              light=dict(type='sun',intensity=1.18,color='#8abaff',radius=5))
    for j,pos in enumerate([(-3.12,1.92,2.19),(3.12,1.92,2.19),(-.46,6.15,.42),(-3.85,1.84,3.56),(3.85,1.84,3.56)]):
        g.s.group('Lamp'+str(j), position=pos,
                  light=dict(type='point',color='#ff9e49',intensity=[75,91,32,43,46][j],radius=.44))
    return g.write()


def depths(path):
    for i in range(N):
        subprocess.run([os.environ['NANORENDER'],'render',str(path),'--pass','depth',
                        '--size','960x540','--samples','1','--out',str(path.parent/NAME/f'depth{i:03}.png'),
                        '--time',str(i/FPS)],check=True,stdout=subprocess.DEVNULL)


if __name__=='__main__':
    path=make()
    cli=[os.environ['NANORENDER'],'render',str(path),'--ray-tracing','quick']
    if '--proof' in sys.argv:
        for sec in [1,4.4]:
            subprocess.run(cli+['--time',str(sec),'--size','1280x720','--samples','6',
                                '--out',str(BUILD/f'valley-proof{sec}.png')],check=True)
    else:
        subprocess.run(cli+['--anim',str(BUILD/NAME),'--fps',str(FPS),'--frame-format','png',
                             '--size','1920x1080','--samples','20'],check=True)
        depths(path)


@lru_cache(1)
def atmosphere():
    rng=np.random.default_rng(816)
    field=sum(cv.resize(rng.normal(size=(n,n)).astype('f'),(512,512),interpolation=cv.INTER_CUBIC)*w
              for n,w in [(7,.49),(18,.24),(42,.16),(90,.11)])
    stars=rng.uniform([-.96,.019,-1],[.96,.36,-1],(654,3))
    strength=rng.random(len(stars))**3
    return np.clip(field+.8,.04,1.95),stars, strength


def air(image,zbuf,t):
    position,(pitch,yaw,_)=lens(t)
    a,b=radians(pitch),radians(yaw)
    right=np.array((cos(b),0,-sin(b)))
    up=np.array((sin(b)*sin(a),cos(a),cos(b)*sin(a)))
    front=np.array((-sin(b)*cos(a),sin(a),-cos(b)*cos(a)))
    f=H*.5/tan(radians(FOV)*.5)
    field,stars,s=atmosphere()
    # Place the stars at infinity. Their directions remain fixed as the lens turns.
    sky=np.zeros((H,W,3),np.uint8)
    glow=np.clip(.5+(np.arange(H)-H*.5)/H-front[1]*1.53,0,1)
    sky[:]=np.array([18,10,3])+np.array([46,30,11])*glow[:,None,None]
    px=np.array([W/2,H/2])+(stars@np.stack((right,-up)).T)*f/(stars@front)[:,None]
    for i,(x,y) in enumerate(px):
        if 0<x<W and 0<y<H:
            k=42+124*s[i]
            cv.circle(sky,(round(16*x),round(16*y)),round(6+8*s[i]),(k,k*.9,k*.72),-1,cv.LINE_AA,4)
    alpha=image[:,:,3].astype('f')/255
    base=cv.blendLinear(image[:,:,:3],sky,alpha,1-alpha)
    # Decode the teal focus plane to axial metres. Integrate the fog up to
    # the first surface, leaving the lit post-office windows unobscured.
    q=cv.resize(zbuf,(W//4,H//4),interpolation=cv.INTER_NEAREST).astype('f')
    delta=np.where(q[:,:,2]>48,(48-q[:,:,2])/207,(169-q[:,:,1])/147)
    delta=np.minimum(.96,delta)
    depth=(1+.12*delta/(1-np.abs(delta)))*np.linalg.norm(position)
    depth=cv.GaussianBlur(depth.astype('f'),(3,3),.8)
    v,u=np.mgrid[:H//4,:W//4].astype('f')
    u,v=(4*u+2-W*.5)/f,(H*.5-4*v-2)/f
    dx,dy,dz=[u*float(right[i])+v*float(up[i])+float(front[i]) for i in range(3)]
    haze=np.zeros_like(u)
    for d in range(6,77,4):
        x=position[0]+dx*d
        y=position[1]+dy*d
        z=position[2]+dz*d
        m=cv.remap(field,(x-1.16*t)*10+256,(z+y*4)*10+256,cv.INTER_LINEAR,borderMode=cv.BORDER_WRAP)
        level=-.22+.092*np.maximum(-z,0)
        low=np.exp(-((y-level)/1.06)**2)
        high=np.exp(-((y-.143*np.maximum(-z,0)-1.0)/1.75)**2)
        haze+=np.clip((depth-d+2)/4,0,1)*m*(.09*low+.041*high)
    haze+=np.clip((depth-22)/115,0,.19)
    haze=cv.resize(np.clip(haze,0,.63),(W,H))
    fog=np.full_like(base,(98,67,40))
    base=cv.blendLinear(fog,base,haze,1-haze)
    # Optical bloom and falloff away from the desk.
    coc=cv.resize(np.clip(np.abs(delta)-.56,0,.39).astype('f')*1.9,(W,H))
    base=cv.blendLinear(soft(base,3.4),base,coc,1-coc)
    glow=cv.subtract(base,(92,96,106,0))
    for sigma,power in [(7,.28),(31,.27),(73,.15)]:
        cv.addWeighted(base,1,soft(glow,sigma),power,0,dst=base)
    # Halation from the red glass, centred on its actual projected position.
    ray=np.subtract((-.53,8.26,-.68),position)
    x,y=np.array((W*.5,H*.5))+np.array((ray@right,-ray@up))*f/(ray@front)
    r=8.6*f/(ray@front)*.019
    ys,xs=np.mgrid[-93:94,-93:94]
    d=((xs+round(x)-x)**2+(ys+round(y)-y)**2)/r**2
    e=.49+.51*(.5+.5*cos(pi*t))**2
    halo=e*(84*np.exp(-d*.33)+33*np.exp(-d*.041))
    y0,x0=round(y)-93,round(x)-93
    patch=base[max(0,y0):y0+187,x0:x0+187]
    patch[:]=np.minimum(255,patch+halo[max(0,-y0):,:,None]*[.019,.035,1])
    return base


def village(t):
    i=min(N-1,max(0,round(t*FPS)))
    scene=cv.imread(str(BUILD/NAME/f'frame_{i:05}.png'),cv.IMREAD_UNCHANGED)
    depth=cv.imread(str(BUILD/NAME/f'depth{i:03}.png'))
    if scene is None or depth is None:
        raise RuntimeError('Run film/valley3d.py to render Radio Hill before the edit.')
    return gain(air(scene,depth,i/FPS),ease(0,.53,t)*(1-ease(4.4,4.98,t)))
