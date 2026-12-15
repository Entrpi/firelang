"""Arthur hears his name. A short, sharp head turn inside the sorting office."""
from math import atan2, degrees, hypot
import argparse
import os
import subprocess

import numpy as np
from cast import palette, face, cap, tween
from wardrobe import dress
from marionette import Stage
from office3d import furnish

N = 68


class Portrait(Stage):
    def material(self,name,color,rough=.76,metal=0,texture=0,tile=.52,**extra):
        colors={'Bone':'#110c16', 'Bead':'#08070c','Spark':'#dfe8ee',
                'Rouge':'#98807c','Clay':'#b9aaa2','White':'#bcb7b4',
                'Ear':'#674b45','Light':'#cec5bb','Wool':'#1c2839','Braid':'#461912',
                'WYarn':'#573638','WHank':'#594240','WLoop':'#5c3028'}
        if name=='Spark':
            extra.update(emissive='#ccefff',emissive_strength=3.1)
        if name=='Bone': rough=.48
        if name=='Bead': rough=.33
        if name.startswith('PO') and 'emissive_strength' in extra:
            extra.update(emissive='#587ca1',emissive_strength=.17)
        super().material(name,colors.get(name,color),rough,metal,texture,tile,**extra)

    def ball(self,parent,mat,pos,size,*a,**kw):
        if mat=='Spark':
            if pos[0]>0: return
            pos=(0,0,.189)
            size=(.009,)*3
        return super().ball(parent,mat,pos,size,*a,**kw)


def shot():
    s=Portrait('ghost',N)
    s.cmd('settings_update',fps=24,duration=N/24,exposure=-.33,
          shutter=.12,bloom=.1,ao=1.45,ao_distance=.27,vignette=.28,grain=.008)
    s.cmd('world_update',background='solid',color_top='#526a9a',
          color_bottom='#3e4248',env_intensity=.08,ground=False)
    palette(s)
    s.group('Torso',rotation=(0,-10,3))
    s.group('Neck','Torso',(0,-.84,0))
    s.group('Head','Neck',(0,.84,0))
    face(s,True)
    cap(s)
    dress(s,True)
    furnish(s,True)
    bridge=s.mesh['Specs','Copper'][-1]
    bridge[:,:,2]+=.039*np.exp(-((abs(bridge[:,:,0])-.136)/.065)**2)
    bridge[:,:,1]+=.021*np.exp(-((abs(bridge[:,:,0])-.127)/.068)**2)

    for i,(pos,energy,col,size) in enumerate([
        ((-4.1,.72,2.11),252,'#afdefd',(.61,2.7)),
        ((-2.15,2.95,-2.24),456,'#90ceff',(1.47,1.96)),
        ((3.41,1.2,-2.21),86,'#ffa665',(.61,2.3)),
        ((.98,-2.3,2.71),24,'#87bbd4',(1.2,.39))]):
        s.group('Practical'+str(i),position=pos,look_at=(0,0,0),
                light=dict(type='area',size=size,intensity=energy,color=col))

    def curve(*keys): return tween(N,*keys)
    def rotate(what,*keys): s.track(what,'rotation_euler',curve(*keys))
    # The body stays fixed throughout. The eyes and a small backwards motion
    # start the turn. His cap, spectacles and whiskers carry past the stop.
    rotate('Neck',(0,(16,-53,-8)),(46,(16,-53,-8)),(47,(18,-55,-12)),
           (49,(13,-48,-11)),(51,(6,-5,-1)),(52,(3,16,10)),(55,(5,10,6)),(67,(5,10,6)))
    rotate('Cap',(0,(0,0,0)),(47,(0,0,0)),(50,(2,-5,-4)),(53,(-1,4,2)),
           (56,(.7,-.6,-1)),(60,(0,0,0)))
    s.track('Specs','position',[(0,y,0) for y in curve((0,0),(47,0),(51,.024),(54,-.047),
                                                         (58,-.022),(62,-.031))])
    for k,side in [(-1,'L'),(1,'R')]:
        rotate('Whiskers'+str(k),(0,(0,0,0)),(48,(0,0,0)),(51,(0,-4,-4*k)),
               (53,(0,2.3,4*k)),(56,(0,-.5,-2*k)),(60,(0,0,0)))
        s.track('Lid'+side,'scale',[(.001,)*3]*N)
        rotate('Iris'+side,(0,(12,0,0)),(46,(12,0,0)),(47,(-10,30,0)),
               (50,(-10,32,0)),(51,(-9,11,0)),(52,(-4,-7-4*k,0)),
               (55,(-6,-1-4*k,0)),(67,(-6,-1-4*k,0)))
        rotate('Brow'+side,(0,(0,0,1*k)),(47,(0,0,1*k)),(51,(0,0,14*k)),(54,(0,0,8*k)))

    s.group('Lens',camera=dict(fov=28.1,aperture=.85))
    pos=curve((0,(-.67,.14,7.65)),(46,(-.23,-.07,6.53)),(50,(-.16,-.1,6.32)),
              (54,(-.031,-.12,5.04)),(67,(0,-.15,4.78)))
    target=curve((0,(-.55,.06,0)),(47,(-.42,-.025,0)),(52,(-.15,.054,0)),(67,(-.15,.054,0)))
    roll=curve((0,-5),(46,-2),(52,1.5),(57,0),(67,0))
    delta=target-pos
    s.track('Lens','position',pos)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),r)
            for (x,y,z),r in zip(delta,roll)])
    s.track('Lens','focus_distance',np.linalg.norm(delta,axis=1)-curve((0,.68),(47,.68),(52,.96)))
    s.cmd('camera_set_active',camera='Lens')
    for item in s.keys:
        item['time']=round(item['time']/2,7)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',type=int,nargs='+')
    args=p.parse_args()
    s=shot()
    render=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    if args.proof:
        for i in args.proof:
            subprocess.run(render+['--time',str(i/24),'--size','960x540','--samples','10',
                                  '--out',str(s.dir/f'proof{i}.png')],check=True)
    else:
        subprocess.run(render+['--anim',str(s.dir),'--fps','24','--size','1920x1080',
                               '--samples','24','--frame-format','png'],check=True)
