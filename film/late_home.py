"""At her kitchen table, a voice on the other side of the hall."""
from math import sin, cos, atan2, degrees, pi, hypot
import argparse
import os
import subprocess

import numpy as np
from cast import palette, face, hair, tween
from wardrobe import dress
from marionette import Stage
from office3d import Office
from door3d import box, light, hall, surfaces
from late_voice import FPS, CUT, HITS

READ,WARNING,DOOR,LISTEN=548,582,634,692


class Home(Stage):
    def material(self,name,color,rough=.76,metal=0,texture=0,tile=.52,**extra):
        palette={'Ash':'#794433','Grey':'#48262a','WCoat':'#164050','Braid':'#86372a',
                 'Clay':'#df996d','Fold':'#aa6753','Rouge':'#d98161','Lip':'#8b332d'}
        super().material(name,palette.get(name,color),rough,metal,texture,tile,**extra)


def finish(s,eyes,targets,roll,fov,near,stop):
    d=targets-eyes
    s.group('Lens',camera=dict(fov=fov,aperture=stop))
    s.track('Lens','position',eyes)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),
                                     degrees(atan2(-x,-z)),r)
                                     for (x,y,z),r in zip(d,roll)])
    s.track('Lens','focus_distance',np.linalg.norm(d,axis=1)-near)
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(key['time']/2,7)
    return s


def kitchen(s):
    room=Office(s)
    room.window(-1,True)
    b=room.box
    b('Paint',(0,0,-5.07),(19,11,.24))
    b('Walnut',(0,-1.32,-4.85),(18,.24,.31))
    for i in range(15):
        x=.62*i-2.97
        b('Emerald',(x,-2.8,-4.92),(.59,2.68,.2))
    # Window casings, sunlit bars and a pleated shade on the sideboard.
    b('Burl',(2.7,-2.03,-3.82),(3.62,1.01,.96))
    b('Walnut',(2.7,-1.46,-3.82),(3.82,.16,1.17))
    for i in range(4):
        b('Lacquer',(1.4+i*.85,-1.91,-3.32),(.79,.62,.07))
        room.ball('Brass',(1.4+i*.85,-1.91,-3.25),(.048,)*3,'Office')
    s.material('Silk','#ffa157',emissive='#ff9737',emissive_strength=1.35,texture=.32)
    s.material('Folded','#ed824b',emissive='#ff9237',emissive_strength=.88)
    lamp=s.group('ReadingLight','Office',(2.61,-1.36,-3.66))
    s.oval(lamp,'POBrass',[(0,.37,.37,0),(.11,.28,.28,0),(.23,.13,.13,0),
             (.29,.052,.052,0),(.86,.05,.05,0),(1.04,.112,.112,0),(1.34,.05,.05,0)])
    s.oval(lamp,'Silk',[(.92,.56,.56,0),(1.16,.49,.49,0),(1.60,.333,.333,0)])
    for i in range(36):
        a=2*pi*i/36
        s.curve(lamp,'Folded',[(r*sin(a),y,r*cos(a)) for r,y in
                 [(.56,.92),(.49,1.16),(.333,1.60)]],.009,6,7)
    for y,r in [(.92,.56),(1.6,.333)]:
        s.curve(lamp,'POBrass',[(r*sin(a),y,r*cos(a)) for a in np.linspace(0,2*pi,32)],.014,8,60)
    # Gilt frames around miniature botanical silhouettes.
    for i,(x,y,w,h) in enumerate([(1.21,1.12,1.03,1.56),(3.8,1.36,1.1,1.42),(-1.8,.37,.94,1.26)]):
        for z,mat,f in [(-4.8,'Lacquer',1),(-4.73,'Aged',.9),(-4.66,'Twine',.84),(-4.59,'Deep',.7)]:
            b(mat,(x,y,z),(w*f,h*f,.09))
        s.curve('Office','POGum',[(x-.06,y-.41,-4.514),(x+.03,y-.11,-4.514),
                      (x+.02,y+.26,-4.514)],.012)
        for k in range(5):
            s.ball('Office','POGum',(x+.014+.075*(-1)**k,y-.25+.125*k,-4.51),
                   (.056,.138,.012),(0,0,-38*(-1)**k))
    light(s,'Lamp',(2.5,-.25,-2.8),(1.7,0,-5),'#ff9447',39,(1.6,1.6))
    b('Lacquer',(0,-1.38,2.16),(11,.22,2.34),.04)
    b('Deep',(0,-1.26,2.13),(3.13,.025,2.19))
    from late_letter import folded_note
    s.group('Desk',position=(.04,-1.246,1.86),rotation=(0,180,0),scale=(2.74,)*3)
    folded_note(s)
    b('Paint',(1.25,-1.21,1.88),(.051,.058,1.04),.014,(0,20,0))
    b('Brass',(1.079,-1.21,1.408),(.05,.059,.143),.014,(0,20,0))
    for i in range(11):
        a=i*.32
        s.ball('Office','POWax',(-1.17+.102*cos(a),-1.23,1.42+.13*sin(a)),(.042,.026,.045))


def daughter(listen):
    n=CUT-LISTEN if listen else WARNING-READ
    s=Home('listen' if listen else 'read',n,.12)
    s.cmd('settings_update',fps=FPS,duration=n/FPS,ao=1.28,ao_distance=.19,
          bloom=.075,vignette=.17,shutter=.09)
    s.cmd('world_update',background='solid',color_top='#667081',color_bottom='#2f2534',
          env_intensity=.21,ground=False)
    palette(s)
    s.group('Torso')
    s.group('Neck','Torso',(0,-.84,0))
    s.group('Head','Neck',(0,.84,0))
    face(s,False)
    hair(s)
    dress(s,False)
    kitchen(s)
    for side in (-1,1):
        s.ball('Head','POBrass',(side*1.08,-.296,.17),(.04,.04,.03))
        s.ball('Head','Bone',(side*1.08,-.35,.17),(.052,.068,.044))
    for i,(pos,col,powr,size) in enumerate([
        ((-2.83,1.3,2.54),'#98cafa',172,(1.06,2.03)),
        ((1.78,-.97,2.04),'#ffbc74',60 if listen else 94,(1.9,1.05)),
        ((2.47,1.29,-1.21),'#ff9559',183,(1,2.25)),
        ((-2.32,2.12,-1.24),'#a4c5ff',215,(.84,1.91))]):
        light(s,'Room'+str(i),pos,(0,-.03,0),col,powr,size)
    pose=lambda *keys:tween(n,*keys)
    rot=lambda part,*keys:s.track(part,'rotation_euler',pose(*keys))
    rot('Torso',(0,(2,5,0)),(n-1,(1,-3 if listen else 5,-1)))
    if not listen:
        rot('Neck',(0,(16,2,1)),(7,(22,-7,-3)),(19,(22,3,-4)),(27,(18,2,-1)),(33,(17,1,0)))
        gaze=pose((0,(14,2)),(5,(17,-23)),(16,(18,15)),(17,(21,-14)),
                  (24,(22,16)),(27,(26,4)),(33,(26,4)))
        wide=pose((0,.77),(6,.67),(17,.8),(23,.75),(28,1.05),(33,1.05))
        brow=pose((0,.01),(8,-.041),(23,-.01),(28,.068),(33,.074))
        slip=pose((0,-.043),(6,-.052),(19,-.066),(24,-.035),(31,-.061))
        jaw=pose((0,.11),(20,.085),(29,.29),(33,.28))
        eye=pose((0,(-.51,-.69,7.72)),(33,(.25,-.87,6.24)))
        aim=pose((0,(.11,-.29,0)),(33,(.1,-.21,.06)))
        roll=pose((0,-2),(33,0))
    else:
        rot('Neck',(0,(16,1,0)),(3,(16,1,0)),(11,(-5,-29,4)),(16,(-2,-25,3)),
            (24,(-1,-25,2)),(30,(-3,-27,0)),(47,(-4,-28,-1)))
        gaze=pose((0,(12,-4)),(2,(-20,-36)),(7,(-9,-27)),(12,(1,-12)),
                  (20,(-5,-13)),(29,(-3,-13)),(32,(-5,-20)),(47,(-5,-19)))
        wide=pose((0,1),(5,.98),(6,.068),(7,.088),(8,.64),(10,1.04),(25,.94),(34,1.06),(47,1.05))
        brow=pose((0,.074),(7,.013),(13,.078),(31,.044),(37,.087),(47,.082))
        slip=pose((0,-.06),(8,-.035),(12,.006),(16,-.033),(24,-.021),(47,-.034))
        jaw=pose((0,.28),(9,.36),(20,.26),(33,.305),(47,.42))
        eye=pose((0,(-.38,-.16,5.93)),(16,(-1.43,-.08,5.36)),(47,(-1.57,.05,4.51)))
        aim=pose((0,(-.03,-.01,0)),(14,(-.34,.002,.16)),(47,(-.386,.04,.16)))
        roll=pose((0,0),(47,2.1))
    rot('Bun',(0,(0,0,0)),(10,(3,3,-2)),(16,(-1,-1,1)),(22,(0,0,0)))
    s.track('Specs','position',[(0,y,0) for y in slip])
    for side,k in [('L',-1),('R',1)]:
        s.track('Iris'+side,'rotation_euler',[(x,y-4.6*k,0) for x,y in gaze])
        s.track('Open'+side,'scale',[(1,x,.16 if x<.1 else 1) for x in wide])
        s.track('Lid'+side,'scale',[(1,)*3 if x<.1 else (.003,)*3 for x in wide])
        s.track('Brow'+side,'position',[(.364*k,.367+y*(1+.4*k),.824) for y in brow])
        s.track('Brow'+side,'rotation_euler',[(0,0,k*(-10-109*y)) for y in brow])
    s.track('Jaw','rotation_euler',[(11*g,0,0) for g in jaw])
    s.track('Word','position',[(0,-.54-.072*g,.844) for g in jaw])
    s.track('Word','scale',[(.94-.46*g,g,.58+.4*g) for g in jaw])
    return finish(s,eye,aim,roll,27,.79,.62)


def knocking():
    n=LISTEN-DOOR
    s=Stage('threshold',n,.22)
    s.cmd('settings_update',fps=24,duration=n/24,bloom=.095,grain=.003,ao_distance=.095)
    s.cmd('world_update',background='solid',color_top='#465469',color_bottom='#2e1b19',
          ground=False,env_intensity=.26)
    surfaces(s)
    hall(s)
    light(s,'Window',(1.31,2.32,2.26),(0,1,0),'#a7dcff',58,(.47,1.5))
    light(s,'Lamp',(-1.76,1.34,1.02),(0,.54,0),'#ff9148',17,(.46,.87))
    light(s,'Gap',(0,.048,.068),(0,0,.82),'#ff9331',.63,(1.76,.072))
    for k in (-1,1):
        box(s,'Leather',(.244*k,.02,.031),(.36,.052,.032),.015)
    swing=np.zeros(n)
    shake=np.zeros(n)
    for when,power in zip(HITS,[1,.71,1.23]):
        dt=np.maximum(0,(DOOR+np.arange(n)-when)/24)
        swing+=power*np.abs(np.sin(29*dt))*np.exp(-dt*8)
        shake+=power*np.sin(43*dt)*np.exp(-dt*13)
    s.track('Flap','rotation_euler',[(-88*x,0,0) for x in swing])
    s.track('Door','position',[(0,0,.016*x) for x in shake])
    eye=tween(n,(0,(-.129,.955,2.21)),(n-1,(.44,1.10,1.13)))
    aim=tween(n,(0,(.18,1.03,0)),(n-1,(.635,1.08,.087)))
    eye[:,1]+=.022*shake
    return finish(s,eye,aim,(-3*np.linspace(0,1,n)+1.24*shake),29,0,2.2)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--proof',action='store_true')
    parser.add_argument('--only',choices=['read','listen','threshold'])
    args=parser.parse_args()
    for name in ('read','listen','threshold'):
        if args.only and args.only!=name: continue
        s=knocking() if name=='threshold' else daughter(name=='listen')
        cli=[os.environ['NANORENDER'],'render',str(s.write()),'--ray-tracing','quick']
        if args.proof:
            for i in [0,s.frames//2,s.frames-1]:
                subprocess.run(cli+['--out',str(s.dir/f'p{i}.png'),'--time',str(i/24),
                                    '--size','960x540','--samples','10'],check=True)
        else:
            subprocess.run(cli+['--anim',str(s.dir),'--frame-format','png','--fps','24',
                                '--size','1920x1080','--samples','24'],check=True)
