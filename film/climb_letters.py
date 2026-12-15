"""Brass movable type on a midnight rail. The seventh tile slots in from above."""
import argparse
from math import atan2, degrees, hypot, pi
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from door3d import box, light, spindle
from marionette import Stage
from rounds3d import sheet
from stage import ease

NAME='climb-letters'
N=120
FPS=24
PITCH=.966


def plate(s, ch):
    w,h=640,1080
    hot=ch=='E'
    enamel=Image.new('RGB',(w,h),'#431506' if hot else '#082225')
    ink=Image.new('L',(w,h))
    brush=ImageDraw.Draw(ink)
    face=ImageFont.truetype('Baskerville.ttc',664,index=1)
    x,y,rx,by=brush.textbbox((0,0),ch,font=face)
    pos=((w-rx-x)//2,(h-by-y)//2-5)
    brush.text(pos,ch,255,font=face)
    shadow=ink.filter(ImageFilter.GaussianBlur(13))
    aura=ink.filter(ImageFilter.GaussianBlur(47))
    enamel.paste('#ff6700' if hot else '#e4b169',mask=aura.point(lambda a:a*.5 if hot else a*.13))
    enamel.paste('#000000',(0,13,w,h+13),shadow)
    p=ImageDraw.Draw(enamel)
    for dx,dy,col in [(0,10,'#5b2809'),(0,6,'#c57320'),(-1,-3,'#fff6c7'),
                      (0,0,'#ffbb56' if hot else '#ffdd9f')]:
        p.text((pos[0]+dx,pos[1]+dy),ch,col,font=face)
    for j in (23,39):
        p.rounded_rectangle((j,j,w-j,h-j),17,outline='#e9a341' if hot else '#bd8d56',width=4 if j==23 else 2)
    for y in (123,h-123):
        for side in (-1,1):
            p.line((w//2+side*45,y,w//2+side*167,y),fill='#bc8750',width=3)
        p.polygon([(w//2-24,y),(w//2,y-14),(w//2+24,y),(w//2,y+14)],fill='#f4b85c')
    path=s.dir/f'{ch}.png'
    enamel.save(path)
    aura=Image.blend(ink,aura,.19 if hot else .04)
    emit=s.dir/f'{ch}-inlay.png'
    aura.convert('RGB').save(emit)
    s.material('Type'+ch,'#ffffff',.395,.16,base_color_image=str(path),
               emissive_image=str(emit),emissive='#ff8a18' if hot else '#ffe1a8',
               emissive_strength=2.5 if hot else .6)
    u,v=np.meshgrid(np.linspace(0,1,7),np.linspace(0,1,9))
    return sheet(s,'Face'+ch,(u-.5)*.736,(v-.5)*1.227,.19+.009*np.sin(pi*u)*np.sin(pi*v),u,v)


def tile(s,index,ch,face):
    cap=s.group('Key'+str(index),'Entry')
    hot=ch=='E'
    for m,z,w,h,d,r in [
        ('Ink',-.067,.915,1.467,.228,.064),('Copper' if hot else 'Bronze',.014,.91,1.453,.205,.071),
        ('Brass',.067,.894,1.431,.171,.061),('Copper' if hot else 'Marine',.112,.838,1.38,.109,.043),
        ('Brass' if hot else 'Bronze',.142,.794,1.295,.076,.034),('Ink',.163,.762,1.25,.047,.019)]:
        box(s,m,(0,0,z),(w,h,d),r,cap)
    s.group('Inlay'+str(index),cap,material='Type'+ch,shape=face)
    for j in (-1,1):
        for k in (-1,1):
            p=j*.32,k*.651
            spindle(s,cap,'Bronze',(*p,.165),.034,.027,.005)
            spindle(s,cap,'Brass',(*p,.181),.023,.018,.006)
            box(s,'Ink',(*p,.19),(.038,.007,.004),.001,cap,(0,0,j*k*26))
        box(s,'Brass',(0,j*.675,.166),(.387,.013,.019),.004,cap)
        box(s,'Ink',(j*.259,-.76,-.02),(.105,.093,.182),.013,cap)
        spindle(s,cap,'Brass',(j*.259,-.756,.069),.042,.031,.007)
    positions=[]
    rotations=[]
    for n in range(N):
        if hot:
            t=max(0,min(1,(n-49)/17))
            bounce=max(n-66,0)
            # Two short rebounds under the same acceleration, then come to rest.
            dt,width=(bounce,5) if bounce<5 else (bounce-5,2)
            spring=max(0,dt*(width-dt))
            altitude=3.72*(1-t**1.6)+.018*spring
            positions.append((PITCH,altitude,.16*(1-t)))
            rotations.append((-24*(1-t)-.41*spring,-37*(1-t),1.4*(1-t)))
        else:
            side=-1 if index<4 else 1
            open_amount=ease(36,52,n)
            x=PITCH*(index-3-side*.5*(1-open_amount))
            positions.append((x,0,0))
            rotations.append((0,0,0))
    s.track(cap,'position',positions)
    if hot: s.track(cap,'rotation_euler',rotations)


def rail(s):
    for m,y,w,h,d,z in [
        ('Bronze',-.824,7.16,.063,.452,-.03),('Brass',-.802,7.19,.024,.476,-.035),
        ('Marine',-.894,7.13,.09,.381,-.072),('Ink',-.965,7.08,.082,.417,-.071),
        ('Brass',-.944,7.1,.025,.461,-.063),('Bronze',-1,6.92,.026,.331,-.088)]:
        box(s,m,(0,y,z),(w,h,d),min(.019,h*.34))
    for i in range(-35,36):
        box(s,'Bronze' if i%5 else 'Brass',(i*.097,-.893,.127),(.012,.038 if i%5 else .062,.018),.003)
    for side in [-1,1]:
        for off,r,h,m in [(0,.13,.115,'Bronze'),(.056,.136,.036,'Brass'),(.127,.088,.136,'Ink')]:
            spindle(s,'Entry',m,(side*(3.559+off),-.907,-.035),r,h,.008,(0,0,90))
        s.ball('Entry','Brass',(side*3.723,-.907,-.035),(.097,)*3,seg=24)


def set_up():
    s=Stage(NAME,N,.015)
    s.dir=s.dir/'geometry'
    s.dir.mkdir(exist_ok=True)
    s.cmd('settings_update',fps=FPS,duration=N/FPS,grain=.002,bloom=.067,ao_distance=.32,
          vignette=.38,shutter=.19,sharpen=.055)
    s.cmd('world_update',background='solid',color_top='#1b2532',color_bottom='#21150d',
          ground=False,env_intensity=.31)
    s.group('Entry')
    for name,col,r,m in [('Brass','#ffcc78',.27,.85),('Copper','#df641f',.31,.71),
                         ('Bronze','#a46731',.37,.76),('Ink','#10151a',.32,.55),
                         ('Marine','#104351',.29,.47),('Night','#090c11',.55,.03)]:
        s.material(name,col,r,m,texture=.075,tile=.21)
    box(s,'Night',(0,0,-4.68),(31,19,.29))
    s.material('Base','#060911',.79,.026)
    box(s,'Base',(0,-1.184,0),(40,.262,36))
    rail(s)
    plaques={ch:plate(s,ch) for ch in 'LANTER'}
    for i,ch in enumerate('LANTERN'): tile(s,i,ch,plaques[ch])
    for j,(p,col,power,size) in enumerate([
         ((-2.82,3.56,3.54),'#ffdba5',265,(3.08,1.3)),
         ((2.1,2.5,-1.62),'#ff9d4b',274,(2.5,.63)),
         ((4.7,1.93,2.49),'#98cdff',175,(.64,2.84)),
         ((-.56,-.72,3.43),'#ffdfb2',49,(2.72,.33))]):
        light(s,'Panel'+str(j),p,(0,0,.13),col,power,size)
    s.group('Lens',camera=dict(fov=28,aperture=4.8))
    eyes=[]
    turns=[]
    for n in range(N):
        t=n/(N-1)
        spread=ease(24,64,n)
        x,y,z=(-1.05+1.86*t,.76-.58*t,9.60+.82*spread-.26*t)
        eyes.append((x,y,z))
        turns.append((degrees(atan2(-y-.206,hypot(x,z))),degrees(atan2(x,z)),0))
    s.track('Lens','position',eyes)
    s.track('Lens','rotation_euler',turns)
    s.track('Lens','focus_distance',[hypot(x,y,z-.19) for x,y,z in eyes])
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(key['time']/2,7)
    return s


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--proof',type=int,nargs='+')
    args=parser.parse_args()
    stage=set_up()
    cmd=[os.environ['NANORENDER'],'render',str(stage.write()),'--ray-tracing','quick']
    out=stage.dir.parent
    if args.proof:
        for i in args.proof:
            subprocess.run(cmd+['--time',str(i/FPS),'--size','960x540','--samples','12',
                               '--out',str(out/f'proof{i}.png')],check=True)
    else:
        subprocess.run(cmd+['--anim',str(out),'--fps',str(FPS),'--frame-format','png',
                            '--size','1920x1080','--samples','18'],check=True)
