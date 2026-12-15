"""A tracking shot down the frozen high street, 24 frames per second."""
from collections import defaultdict
from math import atan2, degrees, hypot, pi, sin, cos
import argparse
import os
import subprocess

import numpy as np
from cast import tween
from late_actor import arthur, run, SPEED
from marionette import Stage
from valley3d import Set

N=96


class Lane(Set):
    def __init__(self,s):
        self.s=s
        self.polys=defaultdict(list)
        self.r=np.random.default_rng(9234)
        self.pose()
        s.group('Lane')
        colors=dict(slate='293747',gutter='3e4554',cobble='545e77',iron='20252f',
            timber='402c31',clay='6d4240',plaster='7c798a',stone='50475a',
            pane='23384f',frost='d7e2ef',brick='55323a',pine='1e5348',roof='5c4244',
            ivory='dfb680',trim='ba8a57',mail='921d21',ice='abc4dd')
        for mat,c in colors.items():
            s.material(mat,'#'+c,rough=.48 if mat in ('cobble','iron','slate','gutter') else .8,
                       metal=.36 if mat=='iron' else 0,texture=.35,tile=.28)
        for m,c,k in [('lit','#ffb160',2.8),('dim','#f98331',1.08),
                      ('morning','#ffb246',.43),('gas','#ffc471',6.3)]:
            s.material(m,'#5a301b',emissive=c,emissive_strength=k)

    def write(self):
        for m,polys in self.polys.items():
            path=self.s.dir/(m+'.obj')
            with path.open('w') as f:
                np.savetxt(f,np.vstack(polys),fmt='v %.5f %.5f %.5f')
                n=1
                for p in polys:
                    f.write('f '+' '.join(str(i) for i in range(n,n+len(p)))+'\n')
                    n+=len(p)
            self.s.group('Lane.'+m,'Lane',material=m,shape=dict(type='file',path=str(path)))


def window(g,x,y,d,w,h,frame):
    b=g.box
    b('timber',x,y,d,w+.39,h+.45,.26)
    b(g.r.choice(['lit','dim','dim','morning','pane']),x,y,d+.161,w,h,.095)
    for a in (-.5,.5):
        b(frame,x+a*w,y,d+.234,.173,h+.271,.21)
        b(frame,x,y+a*h,d+.234,w+.35,.162,.218)
    for a in (-.24,.24):
        b('timber',x+a*w,y,d+.251,.069,h,.049)
    b('timber',x,y+h*.12,d+.268,w,.119,.076)
    b('stone',x,y-.5*h-.114,d+.337,w+.67,.179,.55)
    b('frost',x,y-.5*h+.012,d+.472,w+.55,.093,.355)
    b('stone',x,y+.5*h+.178,d+.144,w+.42,.24,.323)


def house(g,z):
    b,r=g.box,g.r
    g.pose(r.uniform(11.98,13.14),0,z,-pi/2)
    w,h,d=11.98,r.uniform(9.8,12.2),4.48
    m=r.choice(['clay','stone','plaster','brick'])
    trim=r.choice(['pine','timber','slate','mail'])
    b(m,0,h/2,0,w,h,d*2)
    l=w/2
    g.faces(m,[(-l,h,d),(l,h,d),(0,h+l*.68,d),
               (-l,h,-d),(l,h,-d),(0,h+l*.68,-d)],[(0,1,2),(4,3,5)])
    for k in (-1,1):
        b('roof',k*l*.5,h+l*.34,0,1.215*l+.23,.26,d*2+.81,-k*.598)
        b('frost',k*l*.5,h+l*.34+.22,0,1.215*l+.19,.19,d*2+.89,-k*.598)
        b('timber',k*5.876,h*.5,d,.22,h,.22)
        b('stone',0,.43,d,w,.86,.39)
        window(g,3.795*k,2.943,d,2.58,3.34,trim)
        window(g,3.79*k,7.617,d,2.18,3.04,trim)
        b('timber',0,5.68,d,w,.369,.365)
        b('frost',0,5.926,d+.192,w,.147,.254)
    window(g,0,7.617,d,2.12,3.04,trim)
    b('timber',0,2.824,d,3.572,5.624,.543)
    b(trim,0,2.731,d+.246,3.059,5.427,.216)
    b('lit',0,4.59,d+.401,2.079,.926,.082)
    for i in [-1,1]:
        b('timber',.437*i,4.589,d+.473,.084,.988,.115)
        b('timber',.689*i,2.131,d+.382,1.053,3.193,.108)
        b(trim,.689*i,2.131,d+.435,.911,2.946,.086)
    b('trim',-.869,2.49,d+.529,.199,.261,.133)
    b('trim',0,2.982,d+.532,1.103,.313,.112)
    b('timber',0,5.611,d+.584,3.79,.426,1.516)
    b('ice',0,5.845,d+.67,3.827,.175,1.438)
    b('stone',0,.354,d+.522,3.64,.354,1.176)
    b('stone',0,.221,d+.799,3.88,.213,1.745)
    b('clay',-3.47,h+2.1,-2.01,1.13,6.7,1.17)
    for k in [-1,1]:
        for i in range(10):
            b('stone',k*(5.769-.108*(i%2)),.82+i*.484,d+.119,.423+.216*(i%2),.46,.185)
    for i in range(5):
        b('timber',i*.365-.73,9.153,d+.109,.158,1.05,.196)
    g.pose()


def street(g):
    b,s,r=g.box,g.s,g.r
    b('slate',0,-.126,25,26,.218,144)
    for i in range(-7,8):
        for j in range(-24,62):
            z=j*1.54+(i%2)*.77
            b(r.choice(['slate','cobble','gutter','slate']),i*.779,-.076,z,.755,.149,1.517)
    for i in range(-4,8):
        house(g,i*12-1)
    for k in [-1,1]:
        b('gutter',k*8.53,.043,26,5.738,.17,138)
        for j in range(-25,62):
            b('cobble',k*5.586,.082,j*1.555,.366,.295,1.544)
            b('ice',k*5.586,.249,j*1.555,.379,.053,1.543)
            if k>0 and r.uniform()<.8:
                s.ball('Lane','frost',(k*r.uniform(5.86,6.3),.161,j*1.555),
                       (r.uniform(.28,.71),r.uniform(.173,.43),r.uniform(.67,1.69)),seg=12)
    for j in range(340):
        x=r.uniform(3.64,5.42)*r.choice([-1,1])
        w=r.uniform(.01,.138)
        b('frost',x,.003,r.uniform(-25,72),w,.007,w*.68)
    for n,z in enumerate([-17,-3.2,11,25,39,53,67]):
        lamp(g,5.89,z,n)
    for n,z in enumerate([16.4,45.8]):
        lamp(g,-8.79,z,8+n)
    # A low iron balustrade between the carriage and the kerb.
    for i in range(-8,50):
        z=i*1.672
        b('iron',-8.722,.331,z,.103,.666,.103)
    b('iron',-8.722,.546,24,.137,.108,106)
    b('ice',-8.722,.619,24,.132,.038,106)


def lamp(g,x,z,i):
    s=g.s
    root=s.group('Lamp'+str(i),position=(x,0,z))
    s.oval(root,'iron',[(0,.371,.371,0),(.254,.46,.46,0),(.41,.364,.364,0),
           (1.12,.291,.291,0),(1.323,.349,.349,0),(1.433,.21,.21,0),(1.614,.124,.124,0),
           (5.616,.121,.121,0),(5.751,.184,.184,0),(5.878,.167,.167,0),
           (6.222,.432,.432,0)],26,81)
    b=g.box
    b('gas',x,6.856,z,.833,1.288,.833)
    b('iron',x,6.209,z,1.048,.163,1.048)
    b('iron',x,7.56,z,1.296,.182,1.296)
    for a in (-1,1):
        for c in (-1,1):
            b('iron',x+.447*a,6.856,z+.447*c,.086,1.258,.086)
    s.oval(root,'frost',[(7.61,.751,.751,0),(7.764,.631,.631,0),(8.012,.151,.151,0)],8,13)
    s.ball(root,'iron',(0,8.067,0),(.126,)*3,seg=18)
    if -4<z<54:
        s.group('Spill'+str(i),position=(x-1.13,6.66,z),
                light=dict(type='point',color='#ffad54',intensity=224,radius=.86,casts_shadow=False))


def shot():
    s=Stage('running',N,.31)
    s.cmd('world_update',background='gradient',color_top='#4b85ca',color_bottom='#667b9f',
          env_intensity=.43,ground=False)
    s.cmd('settings_update',fps=24,duration=N/24,bloom=.084,ao=1.4,
          ao_distance=.39,shutter=.24,vignette=.11,grain=.006)
    g=Lane(s)
    street(g)
    g.write()
    arthur(s)
    run(s)
    s.group('Sun',position=(-13,17,9),look_at=(0,0,0),
            light=dict(type='sun',intensity=1.71,color='#82b4ff',radius=7))
    for i,(x,y,z,c,p,sz) in enumerate([(-6.3,8.15,6.3,'#cfdbff',743,(3.22,4.25)),
                                     (3.4,8.75,1.3,'#ffb15f',944,(1.61,4.1)),
                                     (-4.3,6.17,-3.7,'#98cbff',372,(2.013,2.73))]):
        name=s.group('Bounce'+str(i),position=(x,y,z),look_at=(0,4.1,0),
                   light=dict(type='area',size=sz,color=c,intensity=p))
        s.track(name,'position',[(x,y,z+j*SPEED) for j in range(N)])
    s.group('Lens',camera=dict(fov=31,aperture=1.12,far=180))
    pos=tween(N,(0,(-12.7,3.16,15.31)),(35,(-17.29,2.46,6.211)),
              (53,(-17.39,2.39,4.26)),(95,(-12.64,4.017,13.17)))
    aim=tween(N,(0,(0,3.455,2.203)),(42,(0,3.6,2.7)),(95,(0,3.72,1.58)))
    for i in range(N):
        pos[i,2]+=i*SPEED
        pos[i,1]+=.064*sin(i*.79)
        aim[i,2]+=i*SPEED
    delta=aim-pos
    s.track('Lens','position',pos)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),
            -.82*sin(i*.075)) for i,(x,y,z) in enumerate(delta)])
    s.track('Lens','focus_distance',np.linalg.norm(delta,axis=1)-.819)
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(key['time']/2,7)
    return s


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--proof',nargs='+',type=int)
    args=parser.parse_args()
    s=shot()
    cli=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    if args.proof:
        for i in args.proof:
            subprocess.run(cli+['--time',str(i/24),'--size','960x540','--samples','9',
                               '--out',str(s.dir/f'proof{i}.png')],check=True)
    else:
        subprocess.run(cli+['--anim',str(s.dir),'--fps','24','--frame-format','png',
                            '--size','1920x1080','--samples','24'],check=True)
