"""The two ways to the green door. World-space road and bridge share a fork and a finish."""
import argparse
from collections import defaultdict
from math import atan2, cos, degrees, hypot, pi, radians, sin, tan
import os
import subprocess

import cv2 as cv
import numpy as np
from scipy.interpolate import CubicSpline
from marionette import Stage
from loopset import Village

N,FOV=84,29
FOCAL=540/tan(radians(FOV)/2)
DOOR=5.31
LANE=1.42
SPAN=2.91


def lens(n):
    t=n/(N-1)
    f=.47*t+.53*t*t*(3-2*t)
    az=.08-.14*f
    alt=radians(46+6*f)
    d=20.71-2.13*f
    back=np.array([sin(az)*cos(alt),sin(alt),cos(az)*cos(alt)])
    right=np.array([cos(az),0,-sin(az)])
    up=np.cross(back,right)
    aim=np.array([0,.12,-.16+.18*f])
    return aim+back*d,np.array([right,up,-back]),(-degrees(alt),degrees(az),0),d


def deck(x):
    return .057+.307*np.maximum(0,1-(x/SPAN)**2)


def routes():
    # Catmull-like centripetal progress over the bank road.
    road=np.array([[-DOOR,LANE],[-4.45,LANE],[-3.93,1.36],[-3.57,1.11],[-3.16,.52],
                   [-2.99,-.53],[-2.55,-1.45],[-1.57,-2.14],[-.52,-2.36],[.86,-2.31],
                   [1.97,-1.9],[2.76,-1.04],[3.04,-.06],[3.28,.81],[3.87,1.32],
                   [4.46,LANE],[DOOR,LANE]])
    d=np.r_[0,np.cumsum(np.linalg.norm(np.diff(road,axis=0),axis=1))]
    a=CubicSpline(d,road,bc_type='natural')(np.linspace(0,d[-1],281))
    x=np.linspace(-DOOR,DOOR,221)
    return np.c_[a[:,0],np.full(len(a),.057),a[:,1]],np.c_[x,deck(x),np.full(len(x),LANE)]


ROAD,BRIDGE=routes()


def projection(n):
    """Both road centre lines in final pixels, from the post office to the house."""
    eye,view,_,_=lens(n)
    def pixels(pts):
        coords=(pts-eye)@view.T
        return coords[:,:2]/coords[:,2,None]*[FOCAL,-FOCAL]+[960,540]
    return pixels(ROAD),pixels(BRIDGE)


class Lake(Village):
    def __init__(self):
        s=self.s=Stage('eight-model',N,.12)
        s.dir=s.dir/'geometry'
        s.dir.mkdir(exist_ok=True)
        s.cmd('settings_update',fps=24,duration=N/24,ao_distance=.27,bloom=.126,
              vignette=.45,shutter=.12,ao=1.32)
        s.cmd('world_update',color_top='#668bcf',color_bottom='#22466e',ground=False,
              background='solid',env_intensity=.34)
        s.group('Board')
        self.r=np.random.default_rng(31055)
        self.polys=defaultdict(list)
        self.pose()
        for m,c in dict(snow='c5d5ed',drift='e1e9fe',rim='748fb4',ice='326691',
                        iron='182139',cedar='192f38',fir='20464b',spruce='12303a',
                        wood='664431',oak='986244',board='b37651',trim='ebce9b',
                        claret='a12a22',clay='c17858',roof='732c31',slate='263254',
                        patina='14815a',road='455674',grit='3a4a62',stone='67768c',
                        brass='bb8044',brick='963f33',post='c43627').items():
            s.material(m,'#'+c,rough=.25 if m=='ice' else .71,metal=.74 if m=='brass' else 0,
                       texture=.29 if m in ('snow','ice','trim') else 0,tile=.28)
        for m,col,power in [('sun','#ffc46a',4),('glow','#ff8930',2.15),('lit','#ffb352',6.1),
                            ('dim','#f89438',.92),('red','#ff2009',4.2)]:
            s.material(m,'#321e0a',emissive=col,emissive_strength=power)


def cap(g,m,pos,r,ry=None):
    x,y,z=pos
    a=np.arange(9)*pi*2/9
    points=np.c_[x+r*np.cos(a),y+g.r.uniform(-.08,.08,len(a))*r,z+r*np.sin(a)]
    top=[x,y+(ry or r*.38),z]
    g.faces(m,np.vstack([points,top]),[((i+1)%9,i,9) for i in range(9)])


def pinelight(g,x,z,h):
    r=g.r
    g.box('wood',x,h*.25,z,h*.054,h*.49,h*.055)
    m=r.choice(['cedar','fir','spruce'])
    for j in range(4):
        y=h*(.14+.153*j)
        w=h*(.23-.034*j)
        height=h*(.393-j*.008)
        cap(g,m,(x,y,z),w,height)
        cap(g,'snow',(x,y+.119*h,z),w*.774,height-.106*h)


def coast(a):
    rad=1+.044*sin(3*a+.51)+.038*sin(6*a)
    return 2.32*cos(a)*rad,.9+2.34*sin(a)*rad


def water(g):
    # Concentric, discontinuous strata of varnished ice, stone and fresh powder.
    g.box('snow',0,-.39,0,48,.37,48)
    g.box('ice',0,-.23,0,9,.117,9)
    ring=[coast(t) for t in np.arange(128)*pi/64]
    for i,(x,z) in enumerate(ring):
        p,q=ring[(i+1)%len(ring)]
        for m,r0,h0,r1,h1 in [('rim',1,-.18,1.013,-.101),('drift',1.013,-.101,1.047,-.038),
                              ('snow',1.047,-.038,1.106,.004),('snow',1.106,.004,2.2,.004),
                              ('snow',2.2,.004,14,.004)]:
            g.faces(m,[(x*r,h,.9+(z-.9)*r) for r,h,x,z in
                    ((r0,h0,x,z),(r0,h0,p,q),(r1,h1,p,q),(r1,h1,x,z))],[(0,1,2,3)])
        if i%3==1:
            cap(g,'snow',(x,-.164,z),g.r.uniform(.062,.176))
    for _ in range(60):
        x,z=coast(g.r.random()*2*pi)
        t=g.r.uniform(.69,.98)
        g.box('rim',x*t,-.168,(z-.9)*t+.9,g.r.uniform(.04,.265),.004,.012)


def curb(g,path,sidewalk=True):
    # Lay the cobbles in shallow overlapping bands. Each paving stone follows the curve.
    for i in range(0,len(path)-2,2):
        x,y,z=(path[i+2]+path[i])*.5
        dx,_,dz=path[i+2]-path[i]
        if not sidewalk and not SPAN<=abs(x)<=4.21: continue
        g.pose(x,0,z,atan2(-dz,dx))
        length=hypot(dx,dz)
        g.box('grit',0,.022,0,length*1.69,.036,.636)
        for j in (-1,0,1):
            g.box(g.r.choice(['road','grit']),0,.037,j*.193,length*1.01,.024,.189)
        for k in (-1,1):
            if (sidewalk and abs(x)>3.4 and k==1) or (not sidewalk and abs(x)>3.11 and k==-1): continue
            g.box('stone',0,.038,.333*k,length*.963,.068,.071)
            g.box('drift',0,.079,.334*k,length*.83,.016,.052)
    g.pose()


def lantern(g,x,z,y,h):
    b=g.box
    b('iron',x,y+h*.5,z,.053,h,.053)
    b('brass',x,y+.092,z,.11,.176,.11)
    b('iron',x,y+h,z,.21,.041,.21)
    b('lit',x,y+h+.135,z,.137,.217,.137)
    for j in (-.074,.074):
        for k in (-.074,.074):
            b('iron',x+j,y+h+.131,z+k,.016,.226,.016)
    b('iron',x,y+h+.26,z,.254,.04,.254)
    cap(g,'drift',(x,y+h+.279,z),.142,.08)
    g.s.group('Torch'+str(x)+str(z),position=(x,y+h+.11,z),
                light=dict(type='point',intensity=9.64,color='#ffa645',radius=.18,casts_shadow=False))


def bridge(g):
    b=g.box
    xs=np.linspace(-SPAN,SPAN,39)
    for i,(x,q) in enumerate(zip(xs[:-1],xs[1:])):
        mid=(q+x)*.5
        y=deck(mid)
        pitch=atan2(deck(q)-deck(x),q-x)
        b('board' if i%3 else 'oak',mid,y-.051,LANE,q-x-.004,.098,.925,pitch)
        for side in [-1,1]:
            z=LANE+.43*side
            b('wood',mid,y-.125,z,q-x+.021,.196,.127,pitch)
            for height,width,m in ((.111,.035,'wood'),(.292,.066,'claret'),(.332,.029,'snow')):
                b(m,mid,y+height,z,q-x+.009,width,.087,pitch)
            if i%2==0:
                b('claret',x,deck(x)+.148,z,.077,.385,.077)
                b('brass',x,deck(x)+.346,z,.088,.04,.088)
            if i%6==4:
                b('wood',x,deck(x)-.285,z,.153,.565,.159)
    for side in (-1,1):
        for x in (-SPAN,SPAN):
            lantern(g,x,LANE+side*.472,.043,.561)


def window(g,x,y,z,w,h,m='sun'):
    b=g.box
    b('wood',x,y,z,w+.116,h+.113,.081)
    b(m,x,y,z+.051,w,h,.044)
    b('wood',x,y,z+.083,.035,h,.031)
    b('wood',x,y+h*.136,z+.083,w,.031,.031)
    b('snow',x,y-h*.5-.051,z+.083,w+.123,.041,.13)


def building(g,sign):
    b=g.box
    x=sign*DOOR
    office=sign<0
    z=.061
    g.pose(x,0,z)
    l=1.138 if office else .919
    h=1.386
    wall='brick' if office else 'trim'
    eave='claret' if office else 'slate'
    b(wall,0,h/2,0,2*l,h,1.47)
    b('wood',0,.108,0,2*l+.09,.214,1.55)
    b('wood',0,h-.06,.75,2*l+.122,.103,.066)
    for k in (-1,1):
        window(g,l*.653*k,.768,.737,.338 if office else .295,.665)
        b('wood',k*(l-.045),h*.5,.751,.086,h,.076)
        b('dim',k*l,.77,.083,.031,.648,.35)
    if office:
        for mat,h,w in [('wood',1.437,.195),('brass',1.548,.046),('slate',1.627,.118),('snow',1.713,.092)]:
            b(mat,0,h,0,2*l+.189,w,1.765)
        # Miniature rooftop radio mast. A steady red light marks the post office.
        for j in range(4):
            a=.185-.034*j
            for k in (-1,1):
                for d in (-1,1):
                    g.rod('brass',(a*k,1.72+j*.24,a*d),((a-.034)*k,1.96+j*.24,(a-.034)*d),.023)
                    g.rod('iron',(a*k,1.72+j*.24,a*d),((.034-a)*k,1.96+j*.24,(a-.034)*d),.02)
        b('red',0,2.731,0,.109,.159,.109)
        # Brass envelope on the parapet.
        b('iron',0,1.571,.892,.958,.514,.036)
        b('trim',0,1.58,.918,.828,.422,.024)
        for k in (-1,1):
            g.rod('wood',(k*.398,1.773,.949),(0,1.515,.949),.019)
            g.rod('brass',(k*.392,1.392,.947),(.155*k,1.595,.947),.018)
        b('post',-1.39,.368,1.03,.291,.672,.266)
        b('iron',-1.39,.521,1.173,.213,.059,.026)
        b('snow',-1.39,.72,1.03,.322,.051,.286)
    else:
        g.faces(wall,[(-l,h,.735),(l,h,.735),(0,h+.83,.735),
                      (-l,h,-.735),(l,h,-.735),(0,h+.83,-.735)],[(0,1,2),(4,3,5)])
        for k in (-1,1):
            b(eave,k*.509,h+.39,0,1.55,.148,1.78,-k*.748)
            b('drift',k*.509,h+.493,0,1.55,.107,1.75,-k*.748)
            b('wood',k*.509,h+.39,.887,1.55,.106,.046,-k*.748)
        b('brick',.499,h+.628,-.228,.241,.801,.259)
        b('snow',.499,h+1.026,-.228,.29,.064,.31)
        window(g,0,1.637,.749,.275,.26,'glow')
    for j in range(3):
        b('stone',0,.056*(3-j),.891+j*.138,.816,.102,.163)
    b('wood',0,.682,.764,.655,1.068,.122)
    door='post' if office else 'patina'
    b(door,0,.694,.834,.565,.97,.051)
    for k in (-1,1):
        b('wood',k*.116,.914,.864,.201,.364,.031)
        b('glow' if office else door,k*.116,.912,.877,.156,.32,.024)
    b('brass',0,.626,.885,.254,.056,.044)
    b('brass',.206,.536,.902,.061,.061,.065)
    b('lit',0,1.261,.902,.127,.094,.133)
    g.pose()
    g.s.group('Porch'+str(sign),position=(x,1.047,1.628),
            light=dict(type='point',color='#ffad60',radius=.21,intensity=21.14,casts_shadow=False))


def fringe(g):
    trees=[]
    for _ in range(800):
        x,z=g.r.uniform(-11.53,11.51),g.r.uniform(-10,8)
        if -3.22<z<4.11 and abs(x)<7.29: continue
        if any(hypot(x-a,z-b)<.58 for a,b in trees): continue
        h=g.r.uniform(.85,2.76)*(.741 if z>0 else 1)
        pinelight(g,x,z,h)
        trees.append((x,z))
        if len(trees)>225: break
    for k in (-1,1):
        building(g,k)
        for x,z,h in [(3.82,-.36,1.18),(3.72,-1.61,1.57),(4.37,-1.96,2.1),
                      (5.42,-2.14,1.48),(6.59,-1.84,2.39),(6.92,-.53,1.36),
                      (3.73,2.33,.696),(4.18,2.57,1.11),(6.43,2.52,1.61),
                      (2.46,3.09,.86),(5.39,3.61,1.202),(6.416,3.52,1.17)]:
            pinelight(g,k*x, z+g.r.uniform(-.062,.062), h)
        for x,z in [(3.26,-1.214),(1.33,-2.686)]:
            lantern(g,k*x,z,0,.658)
        for j in range(7):
            g.box('wood',k*(3.84+j*.4),.158,2.121,.067,.329,.062)
        for y in (.083,.247):
            g.box('oak',k*5.037,y,2.121,2.47,.049,.052)
    for _ in range(372):
        x,z=g.r.uniform(-8,8),g.r.uniform(-6,5)
        if -2.91<z<1.99 and abs(x)<6.87 or abs(x)<3.13 and z<3.92: continue
        cap(g,'snow',(x,0,z),g.r.uniform(.069,.284))


def make():
    g=Lake()
    water(g)
    curb(g,ROAD)
    curb(g,BRIDGE,False)
    bridge(g)
    fringe(g)
    s=g.s
    for j,(pos,color,power,size) in enumerate([
          ((-3,7,-6),'#9dcaff',410,(4.57,2.97)),((6,6,4),'#abcbff',155,(3,2)),
          ((-6,4,3),'#94baff',131,(3,2))]):
        s.group('Moon'+str(j),position=pos,look_at=(0,0,0),
                light=dict(type='area',size=size,intensity=power,color=color))
    s.group('Crane',camera=dict(fov=FOV,aperture=.82,near=.036,far=115))
    for i in range(N):
        eye,_,angles,d=lens(i)
        for key,v in [('position',eye.tolist()),('rotation_euler',angles),('focus_distance',d-.32)]:
            s.keys.append(dict(target='Crane',property=key,time=round(i/24,7),value=v,ease='linear'))
    s.cmd('camera_set_active',camera='Crane')
    return g


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--proof',nargs='+',type=int)
    args=p.parse_args()
    g=make()
    cmd=[os.environ['NANORENDER'],'render',str(g.write()),'--ray-tracing','quick']
    out=g.s.dir.parent
    if args.proof:
        for i in args.proof:
            subprocess.run(cmd+['--time',str(i/24),'--size','960x540','--samples','12',
                            '--out',str(out/f'proof{i}.png')],check=True)
            im=cv.imread(str(out/f'proof{i}.png'))
            for path in projection(i):
                cv.polylines(im,[np.int32(np.rint(path/2))],False,(5,190,255),2,cv.LINE_AA)
            cv.imwrite(str(out/f'check{i}.png'),im)
    else:
        subprocess.run(cmd+['--anim',str(out),'--frame-format','png','--fps','24',
                        '--size','1920x1080','--samples','22'],check=True)
