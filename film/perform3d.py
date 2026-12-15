"""Stage the portrait and the spoken line inside the sorting room."""
from math import atan2, degrees, hypot
import argparse
import os
import subprocess

import numpy as np
import soundfile as sf
from cast import perform, set_up, tween
from office3d import furnish
from town_voice import APPROVED, DRY, RATE


def lips(s):
    # The first vowel is open, the /w/ anticipates the second pulse. The
    # sustained vowel at the end is narrow and the jaw hinges with it.
    x,sr=sf.read(APPROVED if APPROVED.exists() else DRY)
    assert sr==RATE
    start=803*1000
    speech=x[start:start+2000*s.frames].reshape(s.frames,-1)
    envelope=np.sqrt(np.mean(speech**2,axis=1))
    energy=np.clip((envelope-.01)/np.percentile(envelope,92),0,1)
    widths=np.array([.93,.83,1.04,1.08,.96,.79,.51,.69,.93,.83,
                     .61,.49,.47,.56,.72,.84,.88,.89,.9,.93,.86,.82])
    jaw=.1+energy**.68*np.array([.0,.75,.94,.91,.59,.27,.46,.76,.49,.49,
                               .62,.79,.81,.64,.57,.31,0,0,0,0,0,0])
    s.keys=[a for a in s.keys if a['target'] not in ('Word','Jaw','Neck','Specs','BrowL','BrowR')]
    s.track('Word','scale',[(w,g,.54+.43*g) for w,g in zip(widths,jaw)])
    s.track('Word','position',[(0,-.548-.057*g,.835+.045*(1-w)) for w,g in zip(widths,jaw)])
    s.track('Jaw','rotation_euler',[(9.8*g,0,0) for g in jaw])
    s.track('Neck','rotation_euler',tween(s.frames,(0,(21,-18,-5)),(1,(17,-13,-3)),
            (4,(-4,5,3)),(6,(0,-2,0)),(9,(-4,-3,1)),(12,(6,2,-2)),
            (15,(1,1,-1)),(17,(0,0,0)),(18,(0,1,0)),(21,(-4,39,-6))))
    settle=tween(s.frames,(0,-.03),(2,-.066),(4,.034),(6,-.041),(8,.013),(11,.027),
                 (13,-.05),(15,.009),(17,0),(21,-.036))
    s.track('Specs','position',[(0,y,0) for y in settle])
    for side,sign in [('L',-1),('R',1)]:
        lift=tween(s.frames,(0,-.02),(4,.083),(8,.007),(12,-.033),(15,-.016),(18,.089),(21,.048))
        s.track('Brow'+side,'position',[(.364*sign,.371+y*(1+.37*sign),.819) for y in lift])
        s.track('Brow'+side,'rotation_euler',[(0,0,sign*(3-128*y)) for y in lift])


def shot(arthur):
    s=set_up(arthur)
    perform(s,arthur)
    if arthur:
        # Seat the rims just in front of the felt nose throughout the swing.
        bridge=s.mesh['Specs','Copper'][-1]
        bridge[:,:,2]+=.039*np.exp(-((abs(bridge[:,:,0])-.136)/.065)**2)
        bridge[:,:,1]+=.021*np.exp(-((abs(bridge[:,:,0])-.127)/.068)**2)
    else: lips(s)
    furnish(s,arthur)
    # Keep a second copy of each pose while the physical camera travels at 24 fps.
    count=79 if arthur else 43
    poses=s.keys
    s.keys=[dict(key,time=round(i/24,7)) for key in poses
            for i in (round(key['time']*24),round(key['time']*24)+1) if i<count]
    s.cmd('settings_update',fps=24,duration=count/24,exposure=.34,
          ao=1.25,ao_distance=.22,vignette=.08,shutter=0,bloom=.038)
    s.cmd('object_update',object='Lens',camera=dict(fov=27.7,aperture=.69))
    if arthur:
        path=tween(count,(0,(.68,.14,6.96)),(38,(.22,.02,7.66)),(78,(0,-.04,8.47)))
        target=tween(count,(0,(-.21,.057,0)),(55,(0,.022,0)),(78,(0,0,0)))
    else:
        path=tween(count,(0,(-.37,.10,8.84)),(19,(-.16,.03,8.04)),(42,(.064,-.024,7.51)))
        target=tween(count,(0,(-.095,-.031,0)),(18,(0,.025,0)),(36,(0,.028,0)),(42,(.13,.021,0)))
    def track24(prop,values):
        for i,v in enumerate(values):
            s.keys.append(dict(target='Lens',property=prop,time=round(i/24,7),
                           value=np.round(v,6).tolist(),ease='linear'))
    track24('position',path)
    track24('rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),0)
                               for x,y,z in target-path])
    track24('focus_distance',np.linalg.norm(path-target,axis=1)-.87)
    return s


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--proof',type=int)
    parser.add_argument('--samples',type=int,default=32)
    parser.add_argument('--actor',choices=('arthur','postmaster'))
    args=parser.parse_args()
    for name in ([args.actor] if args.actor else ['arthur','postmaster']):
        s=shot(name=='arthur')
        cli=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
        if args.proof is not None:
            cli+=['--time',str(args.proof/24),'--size','1280x720','--samples','12',
                  '--out',str(s.dir/f'check{args.proof}.png')]
        else:
            cli+=['--anim',str(s.dir),'--fps','24','--frame-format','png',
                  '--samples',str(args.samples),'--size','1920x1080']
        subprocess.run(cli,check=True)
