"""The post office's miniature press. Four strokes and four sheets per loop."""
from math import sin,cos,pi,degrees,atan2
import argparse
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from marionette import Stage
from door3d import box,spindle,light
from rounds3d import sheet
from late_bike import ring
from stage import ease

N=108
T=np.arange(N)
ANGLE=T*2*pi/27


def plaque(s,inscribe=None):
    w,h=1200,626
    a=Image.new('RGB',(w,h),'#09191d')
    d=ImageDraw.Draw(a)
    if inscribe:
        inscribe(a)
    else:
        face=ImageFont.truetype('Baskerville.ttc',523,index=3)
        for offset,color in [((6,8),'#070903'),((1,-3),'#ffcd74'),((0,0),'#ff7427')]:
            x,y=offset
            lo,t,hi,b=face.getbbox('fire')
            d.text(((w-hi-lo)*.5+x-17,(h-b-t)*.5+y),'fire',font=face,fill=color)
    for inset in [12,24]:
        d.rounded_rectangle((inset,inset,w-inset,h-inset),radius=32,
                            outline='#d48a3b',width=5 if inset<20 else 2)
    for x in [79,1121]:
        d.polygon([(x-26,h//2),(x,h//2-46),(x+26,h//2),(x,h//2+46)],'#da8936')
        d.ellipse((x-8,h//2-8,x+8,h//2+8),fill='#562509')
    path=s.dir/'plate.png'
    a.save(path)
    s.material('Inscription','#ffffff',.38,.05,base_color_image=str(path),
               emissive='#ff713c',emissive_strength=.01)
    for z,x,y,m in [(1.037,1.67,.927,'Coal'),(1.103,1.63,.889,'Gold'),(1.167,1.58,.844,'Coal')]:
        box(s,m,(0,1.07,z),(x,y,.111),.047)
    u,v=np.meshgrid(np.linspace(0,1,3),np.linspace(0,1,3))
    s.group('Nameplate','Entry',(0,1.07,1.224),material='Inscription',
            shape=sheet(s,'Plaque',(u-.5)*1.51,(v-.5)*.788,0*u,u,v))


def gear(s,name,x,y,z,r,teeth,motion,finish):
    root=s.group(name,'Entry',(x,y,z))
    s.track(root,'rotation_euler',[(0,0,degrees(a)) for a in motion])
    spindle(s,root,'Black',(0,0,-.161),.123,.328)
    for ra,len_,zz,m in [(.291,.18,0,finish),(.212,.105,.107,'Black'),
                         (.147,.083,.143,'Gold'),(.08,.03,.19,'Copper')]:
        spindle(s,root,m,(0,0,zz),r*ra,len_,.009)
    for t in np.linspace(0,2*pi,teeth,endpoint=False):
        p=r*cos(t),r*sin(t),0
        box(s,finish,p,(.087,.057,.122),.011,root,(0,0,degrees(t)))
    for k in range(6):
        a=2*pi*k/6
        p=.541*r*cos(a),.541*r*sin(a),0
        box(s,finish,p,(r*.627,r*.13,.095),.023,root,(0,0,degrees(a)))
        s.ball(root,'Gold',(.71*r*cos(a),.71*r*sin(a),.044),(.019,)*3,seg=14)
    for m,zz,rr,th in [(finish,0,.891,.11),('Gold',.041,.91,.027),('Black',.035,.811,.015)]:
        ring(s,root,m,(0,0,zz),r*rr,r*th,steps=76)
    return root


def conveyor(s):
    for mat,y,z,w,h in [('Black',-.089,.03,1.13,.16),('Teal',-.114,.576,.12,.161),
                        ('Bronze',-.053,.619,.071,.027),('Burnish',-.183,.619,.061,.021),
                        ('Leather',-.017,.05,1.091,.031)]:
        box(s,mat,(0,y,z),(11,h,w),min(.013,h/3))
    for j in range(29):
        x=(j-14)*.361
        spindle(s,'Entry','Burnish',(x,-.117,.652),.032,.017)
    # The feed dogs stop for a few frames around each impression.
    advance=np.floor(T/27)+[ease(3,24,i%27) for i in T]
    line=s.group('Feed','Entry')
    s.track(line,'position',[(1.79*k,0,0) for k in advance])
    for i in range(-7,4):
        x=i*1.79
        box(s,'Vellum',(x,.009,.11),(1.55,.015,.879),.004,line)
        for k in [0,1]:
            box(s,'Stripe',(x+.656,.018,.111),(.009,.002,.722-.078*k),.0005,line)
            x-=.046
    for k in (-1,1):
        x=k*1.379
        spindle(s,'Entry','Black',(x,.157,.114),.147,.908,.013)
        for z,mat,rad,L in [(.504,'Copper',.151,.068),(.61,'Burnish',.094,.168),
                            (.712,'Gold',.08,.061)]:
            spindle(s,'Entry',mat,(x,.157,z),rad,L,.006)
        s.group('Drive'+str(k),'Entry',(x,.157,.75))
        box(s,'Black',(0,0,.001),(.094,.014,.023),.003,'Drive'+str(k))
        s.track('Drive'+str(k),'rotation_euler',[(0,0,-q*720) for q in advance])


def frame(s):
    for mat,y,w,h,d in [('Black',-1.337,3.16,.142,1.775),('Gold',-1.251,3.118,.036,1.72),
                            ('Teal',-1.174,2.978,.132,1.63),('Teal',-.687,2.745,.937,1.09),
                            ('Black',-.684,2.47,.823,1.185),('Teal',-.265,2.987,.186,1.31),
                            ('Burnish',-.176,3.026,.038,1.337)]:
        box(s,mat,(0,y,0),(w,h,d),min(h/3,.06))
    for k in (-1,1):
        x=k*1.12
        box(s,'Teal',(x,.644,-.71),(.381,1.71,.533),.061)
        for j in range(4):
            y=-.43-.162*j
            box(s,'Bronze',(k*1.322,y,.552),(.124,.062,.088),.023)
        for y,r,L,m in [(.583,.123,.834,'Copper'),(.295,.149,.101,'Bronze'),
                        (1.13,.123,.6,'Black'),(1.44,.143,.076,'Gold'),
                        (1.52,.116,.091,'Teal'),(1.599,.068,.088,'Burnish')]:
            spindle(s,'Entry',m,(x,y,-.13),r,L,.012,(0,0,0))
        x=k*.999
        s.curve('Entry','Copper',[(x,1.36,-.36),(x*1.412,1.37,-.38),(x*1.566,1.18,-.41),
                    (x*1.566,.78,-.41),(x*1.564,.64,-.41),(x*1.34,.55,-.41)],.052,steps=42)
        s.curve('Entry','Gold',[(x,1.22,-.29),(x*1.33,1.21,-.31),(x*1.425,1.09,-.32),
                    (x*1.425,.836,-.31),(x*1.33,.697,-.31)],.024)
    for y,w,h,z,d,mat in [(1.277,2.536,.296,.073,.81,'Teal'),(1.421,2.607,.058,.096,.87,'Gold'),
                    (1.499,2.599,.105,.092,.891,'Black'),(1.562,2.33,.043,.072,.82,'Bronze')]:
        box(s,mat,(0,y,z),(w,h,d),min(.036,h*.36))


def printing(s,inscribe=None):
    # Two matching eccentric pins drive the die from the sides.
    root=s.group('Slider','Entry')
    pin=.119
    throw=.665
    travel=pin*(1-np.cos(ANGLE))+throw-np.sqrt(throw**2-(np.sin(ANGLE)*pin)**2)
    s.track(root,'position',[(0,v,0) for v in travel])
    for y,w,h,d,m in [(.045,1.56,.049,1.009,'Black'),(.086,1.71,.048,1.061,'Gold'),
                       (.153,1.802,.101,1.062,'Copper'),(.226,1.86,.052,1.091,'Burnish')]:
        box(s,m,(0,y,.106),(w,h,d),min(.019,h/3),root)
    for k in (-1,1):
        spindle(s,root,'Black',(.44*k,.53,.212),.128,.64,.006,(0,0,0))
        for j in range(6):
            spindle(s,root,'Gold',(.44*k,.28+.074*j,.212),.142,.025,.008,(0,0,0))
        x=1.076*k
        gear(s,'Crank'+str(k),x,1.048,.531,.383,17,ANGLE,'Copper')
        for mat,r,h,y in [('Teal',.109,.429,.729),('Burnish',.126,.059,.505),
                          ('Gold',.123,.038,.669)]:
            spindle(s,'Entry',mat,(x,y,0),r,h,.006,(0,0,0))
        # Connecting rod pivots about the piston pin.
        cyl=s.group('Rod'+str(k),'Entry')
        box(s,'Gold',(0,throw/2,0),(.083,throw,.063),.021,cyl)
        box(s,'Bronze',(0,throw/2,.031),(.025,throw-.162,.012),.005,cyl)
        for end in (0,throw):
            for mat,r,z in [('Bronze',.075,0),('Gold',.051,.038),('Black',.026,.063)]:
                spindle(s,cyl,mat,(0,end,z),r,.048,.006)
        low=1.048-pin-throw
        box(s,'Gold',(x*.882,.229,.57),(.373,.054,.146),.014,root)
        spindle(s,root,'Burnish',(x,low,.704),.052,.312)
        s.track(cyl,'position',[(x,low+v,.833) for v in travel])
        s.track(cyl,'rotation_euler',[(0,0,-degrees(np.arcsin(pin*sin(a)/throw))) for a in ANGLE])
    for x in (-.889,.889):
        gear(s,'Fly'+str(x),x,-.704,.78,.531,24,-ANGLE,'Burnish')
    gear(s,'Wheel',0,-.704,.78,.354,16,ANGLE*1.5+pi/16,'Copper')
    plaque(s,inscribe)


def build(brand=False):
    s=Stage('evo-press' if brand else 'compiler-press',N,.01)
    s.dir=s.dir/'geometry'
    s.dir.mkdir(exist_ok=True)
    s.cmd('settings_update',fps=24,duration=N/24,grain=.003,bloom=.072,ao_distance=.32,
           vignette=.335,shutter=.203,sharpen=.06)
    s.cmd('world_update',background='solid',color_top='#2d3541',color_bottom='#12141a',
          ground=False,env_intensity=.32)
    s.group('Entry')
    for m,col,rough,metal in [
        ('Gold','#ffcc78',.32,.86),('Burnish','#de9b47',.29,.78),('Bronze','#784626',.43,.75),
        ('Copper','#cb5921',.31,.72),('Black','#131a1f',.37,.68),('Coal','#09161a',.28,.32),
        ('Teal','#147882',.34,.36),('Leather','#211510',.78,0),('Vellum','#d6aa74',.84,0),
        ('Stripe','#97532c',.39,.28),('Floor','#0d1119',.46,.039)]:
        s.material(m,col,rough,metal,texture=.08,tile=.16)
    box(s,'Floor',(0,-1.535,0),(45,.25,45))
    box(s,'Floor',(0,5,-4.51),(45,18,.25))
    conveyor(s)
    frame(s)
    if brand:
        from evo_identity import inscribe
        printing(s,inscribe)
    else:
        printing(s)
    for i,(pos,col,power,size) in enumerate([
           ((-2.6,3.44,3.94),'#ffdeaa',335,(2.42,2.01)),((1.67,2.89,-2.02),'#ff973e',324,(1.63,.71)),
           ((3.63,1.66,2.66),'#a2c7ff',246,(.68,3)),((-.4,-.49,3.3),'#ffedbd',57,(2.71,.31))]):
        light(s,'Card'+str(i),pos,(0,.174,.355),col,power,size)
    s.group('Lens',camera=dict(fov=28,aperture=4.1))
    s.track('Lens','position',[(.12*sin(t/2),1.296,11.73-.28*(1-cos(t/2))) for t in ANGLE])
    s.track('Lens','rotation_euler',[(degrees(atan2(-.023-1.296,11.34-.28*(1-cos(t/2)))),
                          degrees(atan2(.12*sin(t/2),11.34-.28*(1-cos(t/2)))),0) for t in ANGLE])
    s.track('Lens','focus_distance',[10.91-.28*(1-cos(t/2)) for t in ANGLE])
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(key['time']/2,7)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',type=int,nargs='+')
    p.add_argument("--site-brand",action="store_true")
    a=p.parse_args()
    s=build(a.site_brand)
    cmd=[os.environ['NANORENDER'],'render',str(s.write()),'--ray-tracing','quick']
    out=s.dir.parent
    if a.proof:
        for i in a.proof:
            subprocess.run(cmd+['--time',str(i/24),'--size','960x540','--samples','12',
                            '--out',str(out/f'proof{i}.png')],check=True)
    else:
        subprocess.run(cmd+['--anim',str(out),'--frame-format','png','--fps','24',
                        '--size','1920x1080','--samples','18'],check=True)
