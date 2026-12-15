"""The house on the hill. All three shots share one entrance hall and floor."""
from math import sin, cos, pi, exp, atan2, degrees, hypot
import os
import subprocess

import cv2 as cv
import numpy as np

from eleven import KNOCKS
from marionette import Stage, ZERO, unit
from stage import ease, nr, plate

CUTS = {'door-seal': (846,926), 'door-warning': (926,1025), 'door-knock': (1025,1088)}


def box(s, mat, p, size, r=.004, parent='Entry', rot=ZERO):
    s.count += 1
    return s.group('Block'+str(s.count), parent, p, rot, material=mat,
                   shape=dict(type='box', size=size, radius=r, segments=4))


def spindle(s, parent, mat, p, radius, length, bevel=.003, rot=(90,0,0)):
    s.count += 1
    s.group('Turn'+str(s.count), parent, p, rot, material=mat,
            shape=dict(type='cylinder', radius=radius, height=length, bevel=bevel, segments=60))


def write(s, name, data):
    path = s.dir/(name+'.png')
    assert cv.imwrite(str(path), np.uint8(np.clip(data,0,255)))
    return str(path)


def surfaces(s):
    # Hand-planed oak. Follow the grain around knots and cut the annual rings
    # into both the dye and the specular finish.
    rng = np.random.default_rng(29)
    for i in range(4):
        def noise(w,h):
            return cv.resize(rng.normal(size=(h,w)).astype('f'),(512,1024),interpolation=cv.INTER_CUBIC)
        y,x = np.mgrid[0:1:1024j,0:1:512j].astype('f')
        weave = x + .012*noise(4,3) + .002*noise(9,9)
        knot = np.hypot(x-.14-i*.19, 4.4*(y-.33-.135*i))
        wave = weave+.09*np.exp(-knot*8)
        rings = np.sin(226*wave+2.45*noise(4,2))
        grain = .1*rings+.135*noise(91,6)+.078*noise(342,7)+.041*noise(512,824)
        grain += .17*noise(7,4)-.54*np.exp(-knot*16)
        a = np.clip(.77+grain*.68, .2, 1)
        dy,dx = np.gradient(grain)
        normal = unit(np.stack([np.ones_like(dx),dy*.76,-dx*1.4],axis=-1))
        extra = dict(base_color_image=write(s,'oak'+str(i),255*a),
                     normal_image=write(s,'relief'+str(i),127.5*(normal+1)))
        s.material('Oak'+str(i),['#9d6140','#784125','#985237','#a0663e'][i],.42,**extra)
        s.material('Paint'+str(i),['#265553','#23514b','#254b44','#396456'][i],.52, **extra)
    s.material('Wall','#3b3e43',.87,texture=.43)
    s.material('Recess','#130e0c',.87)
    s.material('Frame','#563521',.44,texture=.32)
    s.material('Brass','#d19844',.32,.83,texture=.14,tile=.12)
    s.material('LightBrass','#f5b557',.24,.81,texture=.08,tile=.12)
    s.material('Patina','#684324',.43,.64,texture=.21,tile=.12)
    s.material('Leather','#09080b',.94)
    s.material('Sun','#ffbb4f',emissive='#ff9d35',emissive_strength=12)
    s.material('Paper','#f3d198',.79,texture=.46,tile=.18)
    s.material('Linen','#cd975e',.8,texture=.37,tile=.18)
    s.material('Wax','#9b1412',.34,texture=.12,tile=.12,clearcoat=.42)
    s.material('Emboss','#c93819',.36,texture=.14,tile=.12,clearcoat=.3)


def hall(s):
    s.group('Entry')
    box(s,'Recess',(0,-.052,1),(6,.046,6))
    for i in range(-10,11):
        box(s,'Oak'+str((i*i+i*3+11+i)%4),(.21*i-.056,-.023,1+i%3*.47),
            (.209,.046,4.2),.0024,rot=(0,180*(i%2),0))
        for k in (-1,1):
            spindle(s,'Entry','Patina',(.21*i-.056+k*.068,.0002,.13),.005,.0008,.0003,ZERO)
    for k in (-1,1):
        box(s,'Wall',(2.13*k,1.6,-.13),(2.23,3.2,.26))
        for i in range(9):
            box(s,'Frame',((1.19+.159*i)*k,.486,.012),(.157,.962,.052))
        for y in (.076,.97):
            box(s,'Oak1',(1.87*k,y,.066),(1.56,.144,.086),.012,rot=(0,0,90*2))
            box(s,'Frame',(1.87*k,y+.075,.061),(1.56,.036,.074),.014)
        for dx,d in [(.03,.14),(.074,.186),(.126,.13),(.164,.093)]:
            box(s,'Frame',((1.004+dx)*k,1.67,0),(.074,3.34,d),.013)
        box(s,'Oak2',(1.094*k,.156,.04),(.185,.302,.149),.014)
    s.group('Door')
    box(s,'Paint2',(0,1.6,-.054),(1.99,3.14,.083),.006,'Door')
    for k in (-1,1):
        box(s,'Paint0',(.874*k,1.589,-.004),(.237,3.114,.074),.006,'Door')
        for y,h in [(.575,.684),(1.777,1.026)]:
            x=.4*k
            box(s,'Paint1' if k<0 else 'Paint2',(x,y,-.006),(.64,h-.07,.04),.009,'Door')
            for j in (-1,1):
                box(s,'Paint3',(x+.338*j,y,.009),(.036,h+.016,.041),.011,'Door')
                box(s,'Paint0',(x,y+j*(h/2-.01),.009),(.64,.04,.041),.013,'Door')
        spindle(s,'Entry','Brass',(-1,.59+.43*k,.036),.016,.16,rot=ZERO)
        for i in range(2):
            s.ball('Entry','LightBrass',(-1,.59+.43*k+.087*(-1)**i,.036),(.016,)*3)
    box(s,'Paint1',(0,1.5,.004),(.096,2.86,.061),.007,'Door')
    for y,h in [(.132,.201),(1.09,.339),(2.43,.27)]:
        box(s,'Paint0',(0,y,.003),(h,1.514,.067),.006,'Door',(0,0,90))
    box(s,'Sun',(0,.015,.008),(2,.03,.012),.002)
    hardware(s)


def hardware(s):
    knob = s.group('Handle','Door',(.845,1.111,.041))
    for z,r,d,m in [(0,.147,.023,'Patina'),(.014,.125,.025,'Brass'),
                    (.026,.106,.022,'Patina'),(.057,.052,.088,'Brass'),
                    (.088,.069,.026,'LightBrass')]:
        spindle(s,knob,m,(0,0,z),r,d)
    for i in range(14):
        a = 2*pi*i/14
        x,y = .137*sin(a),.137*cos(a)
        s.ball(knob,'Brass',(x,y,.006),(.032,.038,.015),(0,0,-degrees(a)))
        s.ball(knob,'LightBrass',(x,y,.021),(.012,.012,.008))
    s.ball(knob,'Brass',(0,0,.168),(.096,.096,.082),seg=80)
    spindle(s,knob,'LightBrass',(0,0,.176),.097,.009,.003)
    spindle(s,knob,'Patina',(0,-.254,0),.052,.022)
    spindle(s,knob,'Brass',(0,-.254,.012),.046,.015)
    spindle(s,knob,'Recess',(0,-.242,.021),.012,.002,.0009)
    box(s,'Recess',(0,-.263,.021),(.014,.036,.002),.001,knob)
    face = s.group('Letterbox','Door',(0,1.091,.044))
    box(s,'Patina',(0,0,.003),(.636,.172,.018),.008,face)
    box(s,'Recess',(0,0,.012),(.49,.098,.01),.004,face)
    for k in (-1,1):
        box(s,'Brass',(0,.067*k,.018),(.553,.035,.026),.006,face)
        box(s,'LightBrass',(0,.074*k,.032),(.55,.006,.005),.002,face)
        box(s,'Brass',(.278*k,0,.015),(.061,.161,.028),.008,face)
        spindle(s,face,'Brass',(.308*k,0,.012),.052,.032)
        spindle(s,face,'Patina',(.308*k,0,.032),.022,.012)
        s.ball(face,'LightBrass',(.308*k,0,.039),(.014,.014,.008))
        box(s,'Recess',(.308*k,0,.047),(.02,.003,.002),.001,face,(0,0,k*25))
    s.group('Flap',face,(0,.046,.027))
    box(s,'Brass',(0,-.044,0),(.475,.087,.011),.004,'Flap')
    box(s,'LightBrass',(0,-.079,.005),(.47,.011,.009),.004,'Flap')
    spindle(s,face,'LightBrass',(0,.05,.028),.009,.49,.002,(0,0,90))


def stamp(s,parent):
    def rim(x,y,z,a):
        wav = 1+.035*np.sin(5*a+.4)+.055*np.sin(7*a)+.026*np.sin(12*a+1.7)
        return x*wav,y+.0013*np.sin(6*a)*x/.052,z*wav
    s.oval(parent,'Wax',[(0,.012,.012,0),(.001,.048,.047,0),(.004,.053,.053,0),
           (.011,.054,.054,0),(.015,.049,.05,0),(.016,.045,.045,0),(.011,.039,.039,0),
           (.01,.027,.027,0),(.01,.002,.002,0)],sculpt=rim)
    spindle(s,parent,'Wax',(0,.007,0),.039,.009,.002,ZERO)
    a = np.linspace(0,2*pi,48)
    s.curve(parent,'Emboss',np.stack([.037*np.sin(a),.012+0*a,.037*np.cos(a)],1),.0016,10,70)
    for k in (-1,1):
        s.curve(parent,'Emboss',[(.005*k,.012,.025),(.015*k,.012,.014),(.022*k,.012,.002),
                                  (.021*k,.012,-.017)],[.001,.002,.002,.0001])
        for i in range(4):
            s.ball(parent,'Emboss',((.014+.004*i)*k,.012,.016-i*.008),(.002,.002,.006),
                   (0,30*k,0),seg=11)
    for i in range(4):
        s.ball(parent,'Wax',(.061+.01*i,.001,.019-.014*i),(.004,.002,.004))


def envelope(s):
    group = s.group('Envelope','Entry',(0,.004,.7),(0,14,0))
    box(s,'Linen',(0,0,0),(.495,.008,.286),.003,group)
    # Each folded edge has thickness, with a narrow shadow under the free flap.
    path=s.dir/'folds.obj'
    points=[(-.247,-.143),(-.246,.142),(.246,.142),(.247,-.143)]
    with path.open('w') as f:
        for i in range(4):
            h = [.005,.006,.005,.009][i]
            for y in (h,h-.002):
                for x,z in (points[i],points[(i+1)%4],(0,.048 if i==3 else 0)):
                    f.write(f'v {x} {y} {z}\n')
            for corners in [(1,2,3),(6,5,4),(1,4,5,2),(2,5,6,3),(3,6,4,1)]:
                f.write('f '+' '.join(str(6*i+j) for j in corners)+'\n')
    s.group('Folds',group,material='Paper',shape=dict(type='file',path=str(path)))
    stamp(s,s.group('Seal',group,(0,.008,.03)))


def light(s, name, pos, aim, color, intensity, size):
    s.group(name, position=pos,look_at=aim,
            light=dict(type='area',intensity=intensity,color=color,size=size))


def knock(t):
    a = j = 0.
    for start,loud in zip(KNOCKS,(1,.77,1.4)):
        d=t-start
        if d>=0:
            a += 99*loud*abs(sin(31*d))*exp(-8*d)
            j += loud*cos(61*d)*exp(-15*d)
    return a,j


def warning(s):
    # Recover just the ink density from the supplied lettering. Damp paper,
    # curled corners and the crossed creases live on the physical mesh.
    ink = plate('warning')[155:870,304:1588,2].astype('f')
    level = cv.dilate(ink,cv.getStructuringElement(cv.MORPH_ELLIPSE,(83,83)))
    density = np.clip((.55-ink/(level+1))/.38,0,1)
    density *= np.clip((124-ink)/72,0,1)
    density = cv.morphologyEx(density, cv.MORPH_CLOSE, np.ones((3,3),'uint8'))
    density = cv.medianBlur(density,3)
    rng=np.random.default_rng(146)
    grain = rng.normal(.94,.052,density.shape)
    color = np.array([153,207,248])*grain[:,:,None]
    color = color*(1-density[:,:,None])+[18,15,23]*density[:,:,None]
    s.material('Warning','#ffffff',.85,texture=.61,tile=.24,
               base_color_image=write(s,'handwriting',color))
    rows,cols=85,147
    v,u=np.mgrid[0:1:85j,0:1:147j]
    x=(u-.5)*.672
    z=(v-.5)*.372
    waves = cv.resize(rng.normal(size=(8,13)),(cols,rows),interpolation=cv.INTER_CUBIC)
    h=.01+.001*waves+.007*np.exp(-abs(x)*116)-.004*np.exp(-abs(z)*127)
    h+=.037*np.maximum(0,abs(x)/.336+abs(z)/.186-1.19)**3
    h+=.003*np.cos(x*12)*np.sin(z*21)
    x+=rng.normal(0,.00067,x.shape)
    z+=rng.normal(0,.00072,x.shape)
    path=s.dir/'page.obj'
    with path.open('w') as f:
        np.savetxt(f,np.stack([x,h,z],2).reshape(-1,3),fmt='v %.6f %.6f %.6f')
        np.savetxt(f,np.stack([u,1-v],2).reshape(-1,2),fmt='vt %.6f %.6f')
        a=np.arange(1,rows*cols+1).reshape(rows,cols)[:-1,:-1].flatten()
        q=np.stack([a,a+cols,a+cols+1,a+1],1)
        np.savetxt(f,q.repeat(2,1),fmt='f %d/%d %d/%d %d/%d %d/%d')
    s.group('Page','Entry',(0,0,.7),(0,-2,0),material='Warning',
            shape=dict(type='file',path=str(path)))
    for i in range(9):
        a=i*.34+.08*rng.normal()
        s.ball('Entry','Wax',(.393+.037*sin(a),.006,.59+.035*cos(a)),
               (.014,.006,.012),(0,degrees(a),0),seg=16)
    for i in range(5):
        box(s,'Paper',(-.453,.004+i*.002,.56),(.148,.002,.072),.001,
            rot=(0,-14+6*i,0))
    light(s,'Candle',(-.544,.287,.573),(0,0,.7),'#ffb355',2.12,(.197,.14))


def compose(shot):
    start,end=CUTS[shot]
    s=Stage(shot,end-start,exposure=.25)
    s.cmd('world_update',background='solid',color_top='#506981',color_bottom='#503934',
          ground=False,env_intensity=.3)
    s.cmd('settings_update',bloom=.105,grain=.004,ao_distance=.086)
    surfaces(s)
    hall(s)
    ts=np.arange(start,end)/24
    light(s,'Window',(1.31,2.26,2.26),(0,1,0),'#a7ccf1',60,(.56,1.68))
    light(s,'Lamp',(-1.75,1.46,1.19),(0,.54,0),'#ff9a4b',13,(.46,.85))
    light(s,'Gap',(0,.048,.068),(0,0,.82),'#ff9331',.55 if shot=='door-knock' else 4.7,(1.76,.072))
    if shot=='door-seal':
        envelope(s)
        light(s,'Waxlight',(-.42,.5,.64),(0,0,.7),'#ffbc72',2.35,(.31,.21))
        def move(t):
            f=ease(35,38.82,t)
            return (.23-.31*f,.72-.31*f,3.41-2.02*f), (0,.443-.418*f,.2+.51*f)
        fov=31
    elif shot=='door-warning':
        warning(s)
        def move(t):
            f=ease(38.26,43.06,t)
            return (.019-.036*f,.91-.126*f,1.01+.016*f), (0,.011,.7)
        fov=30
    else:
        for i,(offset,goal) in enumerate([(42.74,.302),(43.07,-.26)]):
            g=s.group('Sole'+str(i))
            box(s,'Leather',ZERO,(.349,.052,.032),.018,g)
            s.track(g,'position',[(goal+(1-ease(offset,offset+.432,t))*(-1.36-goal),
                                  .019,.031) for t in ts])
        s.track('Flap','rotation_euler',[(-knock(t)[0],0,0) for t in ts])
        s.track('Door','position',[(0,0,.011*knock(t)[1]) for t in ts])
        def move(t):
            f=ease(43.43,45.46,t)
            j=knock(t)[1]
            return (.081-.23*f,.514+.152*f,2.78-1.21*f), (.05+.399*f+.006*j,.607+.452*f+.009*j,0)
        fov=29
    s.group('Lens',camera=dict(fov=fov,aperture=5.6))
    eye,aim=map(np.asarray,zip(*(move(t) for t in ts)))
    delta=aim-eye
    s.track('Lens','position',eye)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),0)
                                     for x,y,z in delta])
    s.track('Lens','focus_distance',np.linalg.norm(delta,axis=1))
    s.cmd('camera_set_active',camera='Lens')
    return s


def threshold(t):
    name='door-seal' if t<38.56 else 'door-warning' if t<42.68 else 'door-knock'
    start,end=CUTS[name]
    n=min(end-1,max(start,round(t*24)))
    return nr(name,n-start)[:,:,:3].copy()


if __name__=='__main__':
    import sys
    for name in (sys.argv[1:] or CUTS):
        s=compose(name)
        # The marionette workshop keys on twos. Preserve 24fps impacts in the scene.
        for key in s.keys:
            key['time']=round(key['time']*.5,7)
        s.cmd('settings_update',fps=24,duration=s.frames/24)
        subprocess.run([os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),
                        '--anim',str(s.dir),'--fps','24','--frame-format','png','--ray-tracing','quick',
                        '--samples','20','--size','1920x1080'],check=True)
