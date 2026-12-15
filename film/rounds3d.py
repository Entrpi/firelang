"""The postmaster's desk, the archive and the valley at night.

Film at the final frame cadence. Each pose in the workshop represents one frame.
"""
import argparse
from math import atan2, cos, degrees, pi, sin
import cv2 as cv
import numpy as np
from marionette import Stage
from night import card, parent, peak
from rounds import LANE, BRIDGE, journey as replay
from stage import HERE, dust, ease, nr

SCENES={'rounds-map':(297,136),'rounds-hills':(577,47),'rounds-stack':(624,45)}


def times(s):
    return (SCENES[s.name][0]+np.arange(s.frames))/24


def settings(s):
    s.cmd('settings_update',bloom=.11,ao=1.25,vignette=.18,ao_distance=.38)
    s.cmd('world_update',background='gradient',color_top='#364458',
          color_bottom='#140c10',env_intensity=.64,ground=False)
    s.material('Beacon','#e77622',emissive='#ff7014',emissive_strength=7)
    s.material('Core','#ffcb78',emissive='#ffb858',emissive_strength=14)
    s.material('Brass','#edb56d',.29,.74)
    s.material('Coal','#191926',.37,.32)
    s.material('Leather','#732716',texture=.25)
    s.material('Linen','#efcf98',texture=.18)


def box(s,name,mat,p,size,rot=(0,0,0),group=None,r=.012):
    return s.group(name,group,p,rot,material=mat,shape=dict(type='box',size=size,radius=r,segments=3))


def fixture(s,name,p,target,col,intensity,size):
    s.group(name,position=p,look_at=target,light=dict(type='area',size=size,intensity=intensity,color=col))


def sheet(s,name,x,y,z,a,b):
    """A nonplanar fold, with one UV at each vertex."""
    path=s.dir/(name+'.obj')
    m,n=x.shape
    i=np.arange(m*n).reshape(m,n)[:-1,:-1].ravel()+1
    with path.open('w') as f:
        np.savetxt(f,np.stack([x,y,z],axis=-1).reshape(-1,3),fmt='v %.6f %.6f %.6f')
        np.savetxt(f,np.stack([a,b],axis=-1).reshape(-1,2),fmt='vt %.6f %.6f')
        quads=np.column_stack((i,i+1,i+1+n,i+n))
        np.savetxt(f,np.repeat(quads,2,axis=1),fmt='f %d/%d %d/%d %d/%d %d/%d')
    return dict(type='file',path=str(path))


def height(x,y):
    crease=.052*np.abs(np.sin(x*1.51))+.041*np.abs(np.sin(y*1.04))
    return .066+crease+.085*(x/4.18)**16+.10*(y/3.05)**12+.009*np.sin(8*x+y)


def paper(s):
    x,y=np.meshgrid(np.linspace(-4.18,4.18,151),np.linspace(-3.04,3.04,111))
    x+=.012*np.sin(y*17)*(x/4.18)**16
    y+=.01*np.sin(12*x)*(y/3.04)**18
    shape=sheet(s,'Survey',x,y,height(x,y),.5+x/12,.5+y/6.75)
    s.material('Vellum','#fbead4',texture=.17,base_color_image=str(HERE/'art/map.png'))
    s.group('Survey',material='Vellum',shape=shape)


def desk(s):
    for i in range(3):
        s.material('Walnut'+str(i),('#603822','#593222','#512920')[i],.55,texture=.28,tile=1.7)
    for i in range(-8,9):
        box(s,'Plank'+str(i),'Walnut'+str(i%3),(0,i*1.43,-.171),(35,1.43,.34),r=.024)
    # A turned porcelain cup with a dark coffee surface and a gold rim.
    s.material('Coffee','#281409',.17)
    s.group('Mug',position=(5.185,1.76,.02),rotation=(90,0,0))
    s.oval('Mug','Linen',[(0,.01,.01,0),(.04,.42,.42,0),(.29,.62,.62,0),(.94,.675,.675,0),
                          (.985,.658,.658,0),(.935,.613,.613,0),(.6,.57,.57,0),(.55,.01,.01,0)])
    s.ball('Mug','Coffee',(0,.79,0),(.637,.024,.637))
    circle=np.linspace(0,2*pi,37)
    s.curve('Mug','Brass',[(.676*sin(a),.936,.676*cos(a)) for a in circle],.017,steps=76)
    s.curve('Mug','Linen',[(.66,.76,0),(1,.89,0),(1.11,.59,0),(.91,.31,0),(.58,.25,0)],.088)
    # Stacked ledger, gilt fittings and a fountain pen.
    s.group('Ledger',position=(-5.31,1.68,.032),rotation=(0,0,-13))
    box(s,'Leaves','Linen',(0,0,.26),(2.45,3.6,.42),group='Ledger')
    for i in range(2):
        box(s,'Binding'+str(i),'Leather',(0,0,.07+.42*i),(2.6,3.74,.115),group='Ledger',r=.043)
    for i in (-1,1):
        box(s,'Bracing'+str(i),'Brass',(1.08,i*1.64,.55),(.41,.39,.04),group='Ledger')
        s.ball('Ledger','Brass',(1.14,1.69*i,.57),(.048,.048,.026))
    s.group('Nib',position=(-4.93,-1.91,.13),rotation=(0,0,38))
    s.oval('Nib','Coal',[(-1.8,.01,.01,0),(-1.69,.114,.114,0),(1.14,.114,.114,0),(1.41,.072,.072,0)],rows=18)
    s.oval('Nib','Brass',[(1.28,.105,.105,0),(1.4,.111,.111,0),(1.6,.09,.052,0),(1.85,.004,.004,0)],rows=13)
    s.oval('Nib','Brass',[(-.73,.12,.12,0),(-.67,.12,.12,0)],rows=3)
    for i in range(3):
        box(s,'Letter'+str(i),'Linen',(5.51,-1.56,.036+i*.046),(2.37,1.45,.042),(0,0,13+7*i))
    s.ball(None,'Leather',(5.4,-1.68,.17),(.19,.19,.055))
    fixture(s,'Lamp',(-4,1,3),(-2,.5,0),'#ffd398',116,(2.4,2))
    fixture(s,'Window',(4,3,6),(0,0,0),'#b3cfff',305,(5,2))
    fixture(s,'Bounce',(4,-4,3),(3,0,0),'#ffbb7c',96,(4,1))


def thread(s,points,progress,r):
    """Extrude an emissive path from each knot to the next at its arrival time."""
    length=np.linalg.norm(np.diff(points,axis=0),axis=1)
    d=np.r_[0,np.cumsum(length)]
    progress=np.asarray(progress)*d[-1]
    for i,(p,q) in enumerate(zip(points,points[1:])):
        a,b,c=q-p
        # A unit strand points along local X, with its base at the origin.
        obj=s.group('Leg'+str(i),position=tuple(p),
                    rotation=(0,-degrees(atan2(c,np.hypot(a,b))),degrees(atan2(b,a))))
        box(s,'Line'+str(i),'Beacon',(.5,0,0),(1,2*r,2*r),group=obj,r=.003)
        lengths=np.clip(progress-d[i],0,length[i])
        for j,w in enumerate(lengths):
            if j and w==lengths[j-1] and (j==s.frames-1 or lengths[j+1]==w): continue
            s.keys.append(dict(target=obj,property='scale',time=j/12,value=[max(w,.0001),1 if w else .001,1 if w else .001],ease='linear'))
    tips=np.column_stack([np.interp(progress,d,axis) for axis in points.T])
    s.ball(None,'Core',tuple(tips[0]),(1,1,1),name='Bead',seg=24)
    s.track('Bead','position',tips)
    return tips


def map_set(s):
    desk(s)
    paper(s)
    ts=times(s)
    a=np.vstack([LANE,BRIDGE[1:-3]])
    x=(a[:,0]-360)/60
    y=(202.5-a[:,1])/60
    # Sample the ridges between knots so the thread follows every crease.
    x,y=[np.interp(np.arange(2*len(a)-1)/2,np.arange(len(a)),dim) for dim in (x,y)]
    points=np.column_stack((x,y,height(x,y)+.026))
    d=np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
    fork=d[2*len(LANE)-2]/d[-1]
    progress=[fork*ease(13.21,15.02,t)+(1-fork)*ease(15.32,17.94,t) for t in ts]
    tips=thread(s,points,progress,.016)
    s.track('Bead','scale',[(.001+.049*ease(12.78,13.32,t),)*3 for t in ts])
    s.group('Flame',position=tuple(tips[0]),light=dict(type='point',intensity=4.8,color='#ff8520'))
    s.track('Flame','position',tips+[0,0,.205])
    s.group('Focus')
    s.group('Swivel','Focus')
    s.group('Eye','Swivel',position=(0,0,10),camera=dict(fov=35))
    s.cmd('camera_set_active',camera='Eye')
    f=np.array([ease(12.37,14.5,t) for t in ts])
    s.track('Focus','position',[(k*(x+.38-.94*ease(16.48,17.96,t)),k*(y-.26),.1) for k,(x,y,_),t in zip(f,tips,ts)])
    s.track('Focus','rotation_euler',[(0,0,-9+19*ease(12.37,17.95,t)) for t in ts])
    s.track('Swivel','rotation_euler',[(23+18*k,0,0) for k in f])
    s.track('Eye','position',[(0,0,11.68-7.29*k-.67*ease(16.42,17.95,t)) for k,t in zip(f,ts)])


def summits(s):
    ts=times(s)
    rng=np.random.default_rng(111)
    s.cmd('world_update',background='gradient',color_top='#02121e',
          color_bottom='#183445',env_intensity=.63,ground=False)
    s.cmd('settings_update',bloom=.24)
    s.material('Felt','#253449',.91,texture=.79,tile=.51)
    s.material('Ridge','#182939',.92,texture=.7)
    s.material('Spruce','#1a4336',.97,texture=.48)
    s.material('Flag','#ef5425',.64,emissive='#ff5709',emissive_strength=.52)
    s.material('Twilight','#446788',emissive='#ffdb92',emissive_strength=.72)
    s.group('Land')
    s.oval('Low','Felt',[(-1,3.5,3.3,0),(.4,3.02,2.9,0),(1.46,2.4,2.15,0),
                          (2.07,1.76,1.66,0),(2.54,1.11,1,0),(2.79,.63,.59,0),(2.9,.005,.005,0)])
    s.group('Low',position=(-2.85,0,0))
    s.group('High',position=(2.74,0,-.91))
    s.oval('High','Felt',[(-1,4.4,3.9,0),(.72,3.23,3.52,0),(1.95,2.39,2.85,0),
                          (3.01,1.84,2.1,0),(4.55,.98,1.18,0),(5.11,.53,.54,0),(5.12,.003,.003,0)])
    s.ball('Land','Ridge',(0,-1.7,0),(18,2.97,12),seg=98)
    for i in range(18):
        s.ball('Land','Ridge',(-14+1.65*i,-.6,rng.uniform(-9,-5)),
               (2,rng.uniform(2.0,3.85),3),seg=52)
    for i in range(350):
        x=rng.uniform(-20,18)
        size=rng.uniform(.008,.031)
        s.ball('Land','Twilight',(x,rng.uniform(2,15),rng.uniform(-21,-11)),(size,)*3,seg=6)
    for i in range(77):
        x,z=rng.uniform(-6,6),rng.uniform(2.45,4.15)
        h=rng.uniform(.42,1.13)
        s.group('Tree'+str(i),position=(x,1.21-.012*z*z,z),scale=(h,h,h))
        s.oval('Tree'+str(i),'Spruce',[(-.23,.06,.06,0),(.1,.13,.14,0),(.17,.31,.32,0),
                  (.415,.14,.14,0),(.433,.262,.26,0),(.68,.09,.09,0),(.69,.185,.19,0),(1,.001,.001,0)],
                  sides=12,rows=20)
    s.group('House','High',position=(0,5.095,0),rotation=(0,-23,0))
    box(s,'Cottage','Linen',(0,.235,0),(.68,.49,.5),group='House')
    box(s,'Gable','Linen',(0,.403,0),(.48,.48,.5),(0,0,45),'House')
    for j in (-1,1):
        box(s,'Slate'+str(j),'Leather',(.217*j,.551,0),(.637,.078,.73),(0,0,-43*j),'House')
        box(s,'Window'+str(j),'Beacon',(.136*j,.265,.257),(.168,.193,.024),group='House')
        box(s,'Mullion'+str(j),'Coal',(.136*j,.265,.277),(.018,.2,.022),group='House')
    box(s,'Chimney','Leather',(.183,.718,-.147),(.107,.32,.11),group='House')
    s.group('Glow','House',(0,.28,.48),light=dict(type='point',color='#ffa538',intensity=3.6))
    s.curve('Low','Brass',[(0,2.87,0),(0,3.6,0)],.017)
    s.ball('Low','Brass',(0,3.612,0),(.036,)*3)
    s.group('Pennant','Low',(0,3.36,0))
    x,v=np.meshgrid(np.linspace(0,1,38),np.linspace(0,1,8))
    flag=sheet(s,'Banner',x*.48,v*.21*(1-x)+.102*x,.073*np.sin(8*x),x,v)
    s.group('Cloth','Pennant',shape=flag,material='Flag')
    s.track('Pennant','rotation_euler',[(3*sin(14*t),-20+23*sin(9*t),7*sin(13*t)) for t in ts])
    rim=s.mesh['Low','Felt'][0][17:,65].copy()
    rim[:,0]-=2.85
    rim[:,1]+=.033
    rim[:,2]+=.013
    path=rim
    thread(s,path,[ease(24.02,24.73,t) for t in ts],.018)
    s.track('Bead','scale',[(.051+.006*cos(t*17),)*3 for t in ts])
    fixture(s,'Rim',(-1,5,-4),(0,2,0),'#ffb464',1840,(7,1))
    fixture(s,'Moon',(-4,7,4),(-1,2,0),'#9cbeff',437,(5,4))
    fixture(s,'Rim2',(6,6,-1),(2,4,0),'#ffbc78',490,(2,1))
    s.group('Focus')
    s.group('Eye','Focus',position=(0,0,6),camera=dict(fov=31))
    s.cmd('camera_set_active',camera='Eye')
    f=np.array([ease(24.51,25.86,t) for t in ts])
    s.track('Focus','position',[(-3.66+3.57*k+.34*ease(24,24.68,t),2.68+.53*k,0) for k,t in zip(f,ts)])
    s.track('Focus','rotation_euler',[(-9+6*k,14-21*k,0) for k in f])
    s.track('Eye','position',[(0,0,4.83+7.63*k) for k in f])


def stack(s):
    from animated import typeset
    typeset()
    ts=times(s)
    desk(s)
    paper(s)
    x,y=np.meshgrid(np.linspace(0,1,29),np.linspace(0,1,18))
    shape=sheet(s,'Print',(x-.5)*4,(y-.5)*2.25,.027*(2*x-1)**4,x,y)
    # Prints lie on the desk. The paper curls at its short edges.
    stops=[(12,-2.14,-1,-18),(48,1.51,1.88,-6),(87,2.58,-1.38,-15),
           (149,-2.58,1.48,7),(peak,2.8,-1.2,6),(102,-1.92,-1.55,1),(parent,-1.8,-1.4,12)]
    for i,(n,cx,cy,angle) in enumerate(stops):
        path=s.dir/f'Round{n}.png'
        assert cv.imwrite(str(path),card(n)[:,:,:3])
        name=f'Tour{n}'
        s.material(name,'#b9a998',base_color_image=str(path),emissive_image=str(path),
                   emissive='#ffffff',emissive_strength=.47 if n==parent else .23)
        s.group('Print'+str(n),position=(cx,cy,.31+.04*i),rotation=(0,0,angle),material=name,shape=shape)
    # Lift a single route into the light. It banks left, then settles flat.
    f=np.array([ease(26.03,27.1,t) for t in ts])
    g=np.array([ease(27.28,27.84,t) for t in ts])
    obj='Print'+str(parent)
    s.track(obj,'position',[(-1.8*(1-a),-1.4*(1-a)+.25*a-.188*b,.55+3.32*a+2.37*b+.72*sin(a*pi))
                            for a,b in zip(f,g)])
    s.track(obj,'rotation_euler',[(11*sin(a*pi),-46*sin(a*pi),12-16*a+4*b)
                                  for a,b in zip(f,g)])
    s.group('Pivot')
    s.group('Eye','Pivot',(0,0,9.55),camera=dict(fov=34))
    s.cmd('camera_set_active',camera='Eye')
    s.track('Pivot','rotation_euler',[(27*(1-a),0,8*(1-a)) for a in f])


def journey(t):
    if t<18.03: name='rounds-map'
    elif 24.02<=t<25.98: name='rounds-hills'
    elif 25.98<=t<27.875: name='rounds-stack'
    else: return replay(t)
    start,count=SCENES[name]
    f=max(0,min(count-1,round(24*t)-start))
    im=nr(name,f)[:,:,:3].copy()
    dust(im,t,43)
    return im


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--scene',choices=['map','hills','stack'])
    parser.add_argument('--proof',type=int)
    parser.add_argument('--samples',type=int,default=16)
    args=parser.parse_args()
    for label,build,exposure in [('map',map_set,-.4),('hills',summits,.62),('stack',stack,.29)]:
        if args.scene and args.scene!=label: continue
        name='rounds-'+label
        s=Stage(name,SCENES[name][1],exposure)
        settings(s)
        build(s)
        s.shoot(args.proof,args.samples)
