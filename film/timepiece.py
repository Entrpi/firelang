"""Office regulator. Each detent starts at the same sample as the escapement."""
import os
import subprocess
import sys
from math import sin,cos,pi,degrees,atan2,hypot

import numpy as np
from PIL import Image, ImageDraw
from marionette import Stage
from stage import font,ease
from rounds3d import sheet

N=98


def enamel(s):
    n=2048
    surface=Image.new('RGB',(n,n),'#ffe8bf')
    pad=ImageDraw.Draw(surface)
    for r,color,w in [(1014,'#9c6636',8),(782,'#97643d',3),(536,'#b98956',3),
                      (525,'#b98956',2),(161,'#97643d',5)]:
        pad.ellipse((1024-r,1024-r,1024+r,1024+r),outline=color,width=w)
    for i in range(12):
        a=i*pi/6
        pad.text((1024+665*sin(a),1018-665*cos(a)),str(i or 12),
                 font=font('bold',70),anchor='mm',fill='#201a18')
    for y,label,h in [(701,'G. P. O.',27),(780,'1879',21),(1378,'REGULATOR',19)]:
        pad.text((1024,y),label,font=font('bold',h),anchor='mm',fill='#5b3a29')
    surface.save(s.dir/'Enamel.png')
    s.material('Enamel','#fff1e0',texture=.105,rough=.63,base_color_image=str(s.dir/'Enamel.png'),
               emissive_image=str(s.dir/'Enamel.png'),emissive='#ffdca4',emissive_strength=.185)
    r,a=np.meshgrid([.0001,1.92],np.linspace(0,2*pi,193))
    x,y=r*np.cos(a),r*np.sin(a)
    shape=sheet(s,'Enamel',x,y,np.full_like(x,.198),.5+x/3.85,.5+y/3.85)
    s.group('Face',material='Enamel',shape=shape)


def clock():
    s=Stage('regulator',N,.32)
    s.cmd('world_update',background='solid',color_top='#646275',color_bottom='#402a23',
          env_intensity=.6,ground=False)
    s.cmd('settings_update',duration=N/24,fps=24,vignette=.24,bloom=.06,shutter=.06)
    for name,color,roughness,metallic,grain in [
        ('Brass','#edba71',.3,.8,.09),('Patina','#926442',.48,.7,.28),
        ('Ink','#211520',.45,.22,.15),('Cherry','#ba3519',.37,.32,.11),
        ('Board','#20302f',.57,.06,.45),('Oak','#73402a',.49,.04,.43),
        ('Deep','#321a16',.53,0,.38),('Green','#34453b',.61,0,.42)]:
        s.material(name,color,roughness,metallic,grain)
    def box(mat,at,size,rot=(0,0,0),parent=None,r=.009):
        s.count+=1
        s.group('Fitting'+str(s.count),parent,at,rot,material=mat,
                shape=dict(type='box',size=size,radius=r,segments=3))
    def ring(mat,r,h,z):
        s.count+=1
        s.group('Ring'+str(s.count),position=(0,0,z),rotation=(90,0,0),material=mat,
                shape=dict(type='cylinder',radius=r,height=h,segments=192,bevel=min(.02,h/3)))
    # Lacquered wall panels behind a stepped, brass-bound walnut case.
    for i in range(-11,12):
        x=.748*i
        box('Board' if i%2 else 'Green',(x,0,-1.21),(.745,12,.27),r=.034)
        box('Deep',(x-.37,0,-1.119),(.095,12,.08))
        box('Patina',(x-.369,0,-1.066),(.019,12,.021))
    for side in (-1,1):
        x=3.27*side
        for z,w,mat in [(-.939,.66,'Deep'),(-.815,.54,'Oak'),(-.722,.419,'Deep')]:
            box(mat,(x,0,z),(w,12,.175),r=.042)
        for i in range(-3,4):
            box('Patina' if abs(i)==3 else 'Oak',(x+.061*i,0,-.612),(.044,12,.069),r=.018)
        for y in (-1.5,1.5):
            box('Patina',(x,y,-.76),(.72,.22,.51),r=.038)
            box('Brass',(x,y,-.494),(.65,.077,.045))
    for mat,r,h,z in [('Deep',2.57,.55,-.82),('Brass',2.521,.18,-.562),
              ('Oak',2.477,.26,-.43),('Patina',2.326,.095,-.291),('Ink',2.25,.42,-.141),
              ('Brass',2.207,.176,.014),('Ink',2.115,.106,.087),
              ('Brass',2.054,.119,.134),('Patina',1.963,.087,.14)]:
        ring(mat,r,h,z)
    enamel(s)
    for i in range(60):
        a=i*pi/30
        major=i%5==0
        radius=1.676 if major else 1.789
        box('Ink',(radius*sin(a),radius*cos(a),.214),
            (.071,.281,.025) if major else (.019,.089,.021),(0,0,-6*i),r=.004)
        if major:
            s.ball(None,'Brass',(2.157*sin(a),2.157*cos(a),.107),(.041,.041,.031),seg=18)
        s.ball(None,'Brass',(2.374*sin(a),2.374*cos(a),-.29),(.021,.021,.02),seg=14)
    for name,mat,z,length,width in [('Hour','Ink',.265,1.114,.12),('Minute','Cherry',.339,1.684,.069)]:
        s.group(name)
        box(mat,(0,(length-.309)*.5,z),(width,length+.309,.041),parent=name,r=.013)
        s.ball(name,mat,(0,-.31,z),(.093,.093,.026))
        box('Brass',(0,length*.54,z+.023),(.015,length*.73,.01),parent=name,r=.004)
        s.ball(name,'Brass',(0,-.31,z+.027),(.043,.043,.015))
        for i in range(N):
            t=i/24+.01
            ticks=sum(ease(.363*j,.363*j+.138,t) for j in range(11))
            value=6*ticks if name=='Minute' else -240+.5*ticks
            s.keys.append(dict(target=name,property='rotation_euler',time=round(i/24,7),
                               value=[0,0,value],ease='linear'))
    ring('Brass',.149,.21,.317)
    ring('Ink',.104,.056,.441)
    ring('Brass',.052,.025,.47)
    for i,(p,col,power,size) in enumerate([((-3.4,3.2,3.6),'#ffdab0',530,(2.15,2.62)),
             ((4.02,1.34,3.41),'#b7d4ff',284,(1.44,3.14)),((1.1,-3.31,1),'#ffac67',87,(2.77,.33))]):
        s.group('Lamp'+str(i),position=p,look_at=(0,0,0),light=dict(type='area',size=size,color=col,intensity=power))
    s.group('Lens',camera=dict(fov=26,aperture=.84))
    for i in range(N):
        u=i/(N-1)
        f=.65*ease(0,1,u)+.35*u
        x,y,z=-2.81*(1-f),.81*(1-f),12.42-2.03*f
        for prop,value in [('position',[x,y,z]),('rotation_euler',
                 [-degrees(atan2(y,hypot(x,z))),degrees(atan2(x,z)),3.2*(1-f)]),
                 ('focus_distance',hypot(x,y,z)-.25)]:
            s.keys.append(dict(target='Lens',property=prop,time=round(i/24,7),value=value,ease='linear'))
    s.cmd('camera_set_active',camera='Lens')
    return s


if __name__=='__main__':
    s=clock()
    cli=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    if '--proof' in sys.argv:
        for i in (0,97):
            subprocess.run(cli+['--time',str(i/24),'--size','1280x720','--samples','12','--out',str(s.dir/f'check{i}.png')],check=True)
    else:
        subprocess.run(cli+['--anim',str(s.dir),'--frame-format','png','--fps','24','--size','1920x1080','--samples','24'],check=True)
