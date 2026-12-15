"""A quiet look into the lens. The postmaster addresses the audience."""
from math import atan2, degrees, hypot
import os
import subprocess
import sys

import numpy as np
from cast import palette, face, hair, tween
from wardrobe import dress
from marionette import Stage
from office3d import furnish
from visitor_voice import dry, CODA_TIME

COUNT = 48


def shot():
    s=Stage('whisper',COUNT,.06)
    s.cmd('settings_update',fps=24,duration=COUNT/24,ao=1.4,ao_distance=.21,
          bloom=.039,vignette=.19,shutter=0)
    s.cmd('world_update',background='solid',color_top='#354553',color_bottom='#171020',
          env_intensity=.18,ground=False)
    palette(s)
    s.group('Torso')
    s.group('Neck','Torso',(0,-.84,0))
    s.group('Head','Neck',(0,.84,0))
    face(s,False)
    hair(s)
    dress(s,False)
    furnish(s,False)
    for i,(pos,target,col,power,size) in enumerate([
        ((-2.85,.07,2.6),(0,-.14,.3),'#ffa75d',149,(1.05,1.9)),
        ((1.86,1.4,3.1),(0,.2,.2),'#84bae8',43,(1.6,2)),
        ((1.62,2.1,-1.58),(0,.45,0),'#91cbff',350,(1.2,2.1)),
        ((-2.52,.75,-.55),(0,0,0),'#ff522c',97,(.5,1.8))]):
        s.group('Practical'+str(i),position=pos,look_at=target,
                light=dict(type='area',intensity=power,color=col,size=size))
    pose=lambda *p:tween(COUNT,*p)
    rot=lambda part,*keys:s.track(part,'rotation_euler',pose(*keys))
    rot('Torso',(0,(1,7,-2)),(19,(1,0,0)),(47,(-2,0,0)))
    rot('Neck',(0,(11,-23,-3)),(5,(13,-22,-3)),(12,(-2,1,1)),(16,(0,-1,0)),
        (21,(2,-1,0)),(31,(3,1,-4)),(37,(1,0,-6)),(47,(2,0,-6.4)))
    rot('Bun',(0,(0,0,0)),(12,(2,-3,1)),(18,(-1,1,0)),(32,(0,0,0)),(47,(0,0,1)))
    rot('Bow',(0,(1,-3,0)),(22,(0,1,0)),(47,(0,0,0)))
    gaze=pose((0,(7,3)),(3,(8,4)),(5,(-14,21)),(12,(1,-3)),(16,(-1,0)),
              (22,(-3,.85)),(31,(-4,-1.3)),(38,(-2,0)),(47,(-3,0)))
    for k,side in [(-1,'L'),(1,'R')]:
        s.track('Iris'+side,'rotation_euler',[(x,y-4.8*k,0) for x,y in gaze])
        op=pose((0,.68),(4,.71),(6,.94),(11,1.04),(15,.96),(23,.97),(30,1),(47,1))
        s.track('Open'+side,'scale',[(1,x,1) for x in op])
        s.track('Lid'+side,'scale',[(.001,)*3]*COUNT)
        lift=pose((0,-.04),(6,.025),(11,.077),(16,.028),(26,.018),(34,.042),(47,.041))
        s.track('Brow'+side,'position',[(.364*k,.371+y*(1+.67*k),.819) for y in lift])
        s.track('Brow'+side,'rotation_euler',[(0,0,k*(6-115*y)) for y in lift])
    shift=pose((0,-.047),(6,-.056),(12,.02),(16,-.024),(20,-.01),(32,.004),(39,-.027),(47,-.024))
    s.track('Specs','position',[(0,y,0) for y in shift])

    # At 24 kHz each frame spans 1000 samples. Consonants need separate poses.
    samples=dry()[CODA_TIME*24000:(CODA_TIME+2)*24000].reshape(COUNT,-1)
    env=np.std(samples,axis=1)
    shape=pose((0,0),(11,0),(14,.57),(16,.42),(17,.12),(20,.6),(21,.13),
               (23,.93),(25,.84),(29,.56),(31,.46),(34,.08),(37,0),(47,0))
    width=pose((0,.87),(11,.84),(15,1.05),(17,.88),(20,.93),(21,.8),(23,.63),
               (27,.52),(31,.69),(34,.9),(39,.98),(47,.99))
    gap=.085+shape*(.56+.44*np.minimum(1,env/.12))
    s.track('Word','scale',[(w,g,.58+.4*g) for w,g in zip(width,gap)])
    s.track('Word','position',[(0,-.548-.057*g,.835+.045*(1-w)) for w,g in zip(width,gap)])
    s.track('Jaw','rotation_euler',[(10*g,0,0) for g in gap])

    s.group('Lens',camera=dict(fov=27,aperture=.8))
    eye=pose((0,(-.43,.07,6.9)),(17,(-.115,.06,5.94)),(36,(.084,.045,5.26)),(47,(.129,.035,5.04)))
    aim=pose((0,(-.17,-.02,.03)),(17,(0,-.033,.04)),(36,(.09,.003,.06)),(47,(.096,.017,.06)))
    s.track('Lens','position',eye)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),0)
                                    for x,y,z in aim-eye])
    s.track('Lens','focus_distance',np.linalg.norm(eye-aim,axis=1)-.88)
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(.5*key['time'],7)
    return s


if __name__=='__main__':
    s=shot()
    cli=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    if '--proof' in sys.argv:
        for i in (0,16,24,45):
            subprocess.run(cli+['--time',str(i/24),'--size','960x540','--samples','8',
                      '--out',str(s.dir/f'p{i}.png')],check=True)
    else:
        subprocess.run(cli+['--anim',str(s.dir),'--frame-format','png','--fps','24',
                     '--samples','28','--size','1920x1080'],check=True)
