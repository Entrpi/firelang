"""Eight cottages around one delivery loop. The last camera pose supplies the pin coordinates."""
import argparse
from math import sin, cos, pi, radians, degrees, tan, atan2, hypot
import os
import subprocess
import numpy as np
from valley3d import Set, fir
from marionette import Stage
from collections import defaultdict

N, FOV, ALT = 48, 32, 19.72
STOPS = ((0,-2.17), (3.61,-1.77), (5.21,0), (3.61,1.77),
         (0,2.17), (-3.61,1.77), (-5.21,0), (-3.61,-1.77))
FOCAL = 540/tan(radians(FOV)/2)
PINS = tuple((round(960+x*FOCAL/(ALT-.046)),round(540+z*FOCAL/(ALT-.046))) for x,z in STOPS)
LOTS = ((0,-3.91,-5),(4.47,-3.17,-36),(6.88,0,-86),(4.51,3.15,-143),
        (0,3.89,-176),(-4.41,3.22,150),(-6.88,-.05,94),(-4.48,-3.24,29))


class Village(Set):
    def __init__(self):
        s=self.s=Stage('loopset',N,.46)
        s.dir=s.dir/'meshes'
        s.dir.mkdir(exist_ok=True)
        s.cmd('settings_update',fps=24,duration=N/24,ao_distance=.3,bloom=.104,
              vignette=.23,shutter=.06,ao=1.3)
        s.cmd('world_update',color_top='#283956',color_bottom='#40353b',ground=False,
              background='solid',env_intensity=.55)
        s.group('Board')
        self.r=np.random.default_rng(1733)
        self.polys=defaultdict(list)
        self.pose()
        for name,col in dict(cream='edc692',stone='b89478',lime='e1bba0',rose='c57958',
                brick='873a24',iron='202430',coal='13151a',bark='483023',eaves='372329',
                red='b74224',russet='843720',gold='b86a2a',blue='244b61',green='22635b',
                slate='384c6a',pine='1e493e',fir='193830',spruce='1b4446',snow='f9ecda',
                pavement='817665',wood='8c5632',lip='583c2f',frost='507780',pillar='907659',
                ink='101c26',board='202b33',felt='29373d',rim='423029',grain='121c25').items():
            s.material(name,'#'+col,rough=.72,texture=.24 if name in ('board','felt','cream') else 0)
        s.material('brass','#d59649',rough=.31,metal=.75)
        s.material('edge','#ac7746',rough=.49,metal=.67)
        for name,col,power in [('window','#ff9d3d',3.9),('fire','#ffb752',5.6),
                              ('ivory','#ffd284',3.6),('dusk','#ff7729',1.86)]:
            s.material(name,'#281608',emissive=col,emissive_strength=power)

    def write(self):
        for mat,polys in self.polys.items():
            path=self.s.dir/(mat+'.obj')
            with path.open('w') as out:
                np.savetxt(out,np.vstack(polys),fmt='v %.6f %.6f %.6f')
                i=1
                for face in polys:
                    out.write('f '+' '.join(str(j) for j in range(i,i+len(face)))+'\n')
                    i+=len(face)
            self.s.group('Geometry.'+mat,'Board',material=mat,shape=dict(type='file',path=str(path)))
        return self.s.write()


def cottage(g,i):
    x,z,yaw=LOTS[i]
    g.pose(x,0,z,radians(yaw))
    b=g.box
    w,h,d=((1.58,1.23,1.32),(1.36,1.25,1.16),(1.63,1.09,1.31),(1.42,1.29,1.17),
           (1.58,1.22,1.28),(1.34,.99,1.11),(1.55,1.24,1.3),(1.43,1.17,1.19))[i]
    wall=('cream','lime','rose','stone','lime','cream','stone','cream')[i]
    roof=('red','blue','green','russet','slate','green','red','gold')[i]
    pane=('window','ivory','window','fire')[i%4]
    pitch=.82+sin(i*2.8)*.05
    rise=tan(pitch)*w*.5
    b('lip',0,.062,0,w+.07,.125,d+.07)
    b(wall,0,h*.5+.05,0,w,h-.1,d)
    # Thick gables facing the route with tall mullioned windows.
    g.faces(wall,[(-w*.5,h,d*.5),(w*.5,h,d*.5),(0,h+rise,d*.5),
                  (-w*.5,h,-d*.5),(w*.5,h,-d*.5),(0,h+rise,-d*.5)],[(0,1,2),(4,3,5)])
    for k in (-1,1):
        b('eaves',k*(w*.5-.025),h*.5,d*.5,.052,h,.045)
        b('wood',0,h-.04,k*d*.5,w,.07,.04)
        # Staggered shingling in rows on each roof plane.
        length=(w*.5+.12)/cos(pitch)
        a=-k*pitch
        b('eaves',k*(w*.25+.06),h+rise*.5-.04,0,length,.091,d+.2,a)
        for r in range(7):
            off=(r+.49)*length/7
            b(roof,off*cos(pitch)*k,h+rise-off*sin(pitch)+.098,0,length/7+.012,.08,d+.18,a-k*.113)
            for j in range(7):
                zz=(j-3.22+.5*(r%2))*(d+.16)/7
                b('eaves',(off*cos(pitch)+.029)*k,h+rise-off*sin(pitch)+.128,zz,
                  length/7-.018,.003,.009,a-k*.113)
        b('wood',k*(w*.25+.057),h+rise*.5-.035,d*.5+.105,length,.087,.039,a)
        b('brass',k*(w*.25+.062),h+rise*.5-.035,d*.5+.126,length,.017,.018,a)
        wx=w*.305*k
        for y in [.58]:
            b('eaves',wx,y,d*.5+.017,.325,.506,.051)
            b(pane,wx,y,d*.5+.048,.265,.445,.021)
            b('wood',wx,y,d*.5+.062,.029,.452,.018)
            b('wood',wx,y+.057,d*.5+.063,.274,.028,.018)
            b('cream',wx,y-.251,d*.5+.053,.368,.034,.123)
        for dz in (-.265,.265):
            b('eaves',k*w*.5,.572,dz,.052,.45,.32)
            b('dusk',k*(w*.5+.026),.572,dz,.018,.39,.27)
            b('wood',k*(w*.5+.039),.572,dz,.02,.419,.025)
        # A bright dormer window on the roof, readable even from directly overhead.
        m=.55*length
        for mat,lift,width,height,depth in [('eaves',.108,.402,.075,.34),
                ('brass',.154,.365,.032,.304),(pane,.173,.328,.018,.255),
                ('eaves',.187,.335,.012,.014),('eaves',.189,.013,.011,.26)]:
            b(mat,k*(m*cos(pitch)+lift*sin(pitch)),h+rise-m*sin(pitch)+.064+lift*cos(pitch),
              .112,width,height,depth,a)
    b('lip',0,h+rise+.091,0,.106,.092,d+.26)
    b('brass',0,h+rise+.14,0,.041,.009,d+.277)
    b('eaves',0,.45,d*.5+.026,.38,.79,.065)
    b('green' if i%3!=2 else 'red',0,.44,d*.5+.065,.31,.733,.019)
    b('brass',0,.53,d*.5+.085,.14,.03,.022)
    b('coal',0,.53,d*.5+.101,.12,.012,.012)
    b('brass',.108,.389,d*.5+.101,.031,.042,.043)
    b('eaves',0,h+.204,d*.5+.022,.258,.307,.048)
    b('ivory',0,h+.204,d*.5+.051,.204,.254,.018)
    b('wood',0,h+.204,d*.5+.071,.022,.271,.02)
    b('wood',0,h+.224,d*.5+.073,.218,.022,.021)
    b('pavement',0,.065,d*.5+.132,.494,.13,.236)
    b('stone',0,.032,d*.5+.277,.586,.063,.19)
    for j in range(3):
        b('pavement',0,.012,d*.5+.455+j*.118,.32,.026,.096)
    cx=(-1 if i%2 else 1)*.226*w
    for j in range(6):
        b('brick',cx,h+rise-.418+.123*j,-.318,.23,.117,.21)
    b('stone',cx,h+rise+.283,-.318,.277,.096,.257)
    b('coal',cx,h+rise+.331,-.318,.177,.01,.157)
    # Garden fence with a gate, letterbox and warm porch lamp.
    for side in (-1,1):
        for j in range(6):
            b('pillar',side*(w*.5+.181),.142,j*.26-.54,.051,.286,.062)
        for rail in (.08,.211):
            b('wood',side*(w*.5+.181),rail,.11,.031,.048,1.394)
    b('coal',.475,.256,.951,.046,.508,.046)
    b('red',.475,.492,.951,.155,.128,.169)
    b('brass',.475,.512,1.039,.116,.026,.009)
    b('eaves',0,.878,d*.5+.08,.19,.045,.16)
    b('fire',0,.819,d*.5+.128,.089,.077,.05)
    g.pose()
    a=radians(yaw)
    g.s.group('Lamp'+str(i),position=(x+sin(a)*1.019,.801,z+cos(a)*1.019),
              light=dict(type='point',intensity=2.67,color='#ff922f',radius=.21,casts_shadow=False))


def terrain(g):
    g.box('grain',0,-.45,0,80,.32,80)
    for j,(mat,w,d,top) in enumerate([('rim',18.97,11.24,-.139),('edge',18.93,11.18,-.098),
                                      ('ink',18.89,11.14,-.065),('board',18.72,11,0)]):
        g.s.group('Base'+str(j),'Board',(0,top-.128,0),material=mat,
                  shape=dict(type='box',size=(w,.256,d),radius=.076,segments=4))
    for sign in (-1,1):
        g.box('edge',sign*9.122,.004,0,.028,.007,10.618)
        g.box('edge',0,.004,sign*5.297,18.268,.007,.026)
    for i,(x,z) in enumerate(STOPS):
        for j,(r,h,m) in enumerate([(.347,.024,'edge'),(.303,.033,'ink'),(.271,.039,'brass'),(.245,.046,'ink')]):
            g.s.group('Pin%d_%d'%(i,j),'Board',(x,h*.5,z),material=m,
                      shape=dict(type='cylinder',radius=r,height=h,segments=64,bevel=.003))
        # Narrow inlaid lane on the open ground.
        x2,z2=STOPS[(i+1)%8]
        a=atan2(z2-z,x2-x)
        for j in range(2):
            d=(-.097,.097)[j]
            g.rod('edge',(x-d*sin(a),.003,z+d*cos(a)),(x2-d*sin(a),.003,z2+d*cos(a)),.006)
        length=hypot(x2-x,z2-z)
        for t in np.arange(.36,length-.32,.101):
            g.pose(x+t*cos(a),0,z+t*sin(a),-a)
            g.box('felt' if g.r.random()<.5 else 'ink',0,.003,0,.093,.008,.167)
            g.pose()
    for i in range(8):
        cottage(g,i)
    trees=[]
    for _ in range(1400):
        x,z=g.r.uniform(-8.8,8.8),g.r.uniform(-5.03,5.03)
        if (x/6.13)**2+(z/2.87)**2<1: continue
        if any(hypot(x-a,z-b)<1.49 for a,b,c in LOTS): continue
        if any(hypot(x-a,z-b)<.57 for a,b in trees): continue
        trees.append((x,z))
        fir(g,x,0,z,g.r.uniform(.38,1.57))
        if len(trees)>147: break


def make():
    g=Village()
    terrain(g)
    s=g.s
    for i,(pos,col,power,size) in enumerate([
          ((-6,6,-5),'#a5caff',1550,(5.5,2.9)),
          ((5,4,2),'#ffae65',685,(2,3.8)),
          ((2.5,6,7),'#9cbaff',670,(4,2))]):
        s.group('Softbox'+str(i),position=pos,look_at=(0,0,0),
                light=dict(type='area',size=size,intensity=power,color=col))
    s.group('Crane',camera=dict(fov=FOV,aperture=.7,near=.035,far=170))
    for i in range(N):
        t=i/(N-1)
        u=.27*t*(1-t)**2+t*t*(3-2*t)
        v=1-u
        p=(-1.57*v*v,1.04+(ALT-1.04)*u**1.43,-.24*v+3.16*sin(pi*u))
        target=(0,.928*v,-3.69*v)
        x,y,z=np.subtract(p,target)
        rot=(-degrees(atan2(y,hypot(x,z))),degrees(atan2(x,z)) if i<N-1 else 0,2.8*v)
        for name,value in [('position',p),('rotation_euler',rot),('focus_distance',hypot(x,y,z)-.4*v)]:
            s.keys.append(dict(target='Crane',property=name,time=round(i/24,7),value=value,ease='linear'))
    s.cmd('camera_set_active',camera='Crane')
    return g


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--proof',nargs='+',type=int)
    args=cli.parse_args()
    g=make()
    path=g.write()
    folder=g.s.dir.parent
    cmd=[os.environ.get('NANORENDER','nanorender'),'render',str(path),'--ray-tracing','quick']
    if args.proof:
        for i in args.proof:
            subprocess.run(cmd+['--time',str(i/24),'--samples','6','--size','960x540',
                               '--out',str(folder/f'view{i}.png')],check=True)
    else:
        subprocess.run(cmd+['--anim',str(folder),'--fps','24','--frame-format','png',
                            '--samples','24','--size','1920x1080'],check=True)
