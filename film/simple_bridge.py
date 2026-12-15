"""One continuous return to the bridge, matching the two chimes in the score."""
from math import atan2,degrees,exp,hypot,sin
import json
import os
import subprocess as sp
import argparse
from stage import BUILD,ease

FPS=24
START=726
END=985
ON=(162,174)
NAME='simple-bridge'


def shot():
    # Share the geometry, materials and lens of the original lantern shot.
    scene=json.loads((BUILD/'evo-lanterns'/'geometry.json').read_text())
    names={x['id']:x['name'] for x in scene['objects']+scene['materials']}
    out=BUILD/NAME
    out.mkdir(parents=True,exist_ok=True)
    count=END-START
    scene['settings']['duration']=count/FPS
    for tr in scene['tracks']:
        name=names[tr['target']]
        prop=tr['property']
        keys=[]
        for i in range(count):
            if name=='Lens':
                t=i/(count-1)
                f=.39*t+.61*ease(0,1,t)
                x,y,z=1.02-1.78*f,.41-.49*f,5.26+.99*f
                u,v,w=.18-.29*f,-.13-.11*f,0
                dx,dy,dz=u-x,v-y,w-z
                angle=(degrees(atan2(dy,hypot(dx,dz))),degrees(atan2(-dx,-dz)),.75-1.45*f)
                value={'position':[x,y,z],'rotation_euler':angle,
                       'focus_distance':hypot(dx,dy,dz)-.18}[prop]
            elif name.startswith('Flurry'):
                j=int(name[-1])
                value=[.12*sin(i*.044+j)+i*(.003+.00042*j),-i*(.008+.0011*j),0]
            else:
                assert name.startswith(('Milk','LanternLight'))
                index=int(name[4] if name.startswith('Milk') else name[-2])
                t=i-ON[index]
                energy=ease(0,4,t)*(1+.53*exp(-((t-4)/2.45)**2)+.04*sin(.5*t+index)+.026*sin(.26*t+.6*index))
                if prop=='emissive_strength': value=.0001+3.36*energy
                else: value=.001+energy*(8.1 if name[-1]=='0' else 5.91)
            keys.append(dict(time=round(i/FPS,7),value=value,ease='linear'))
        tr['keys']=keys
    path=out/'bridge.json'
    path.write_text(json.dumps(scene,separators=(',',':')))
    return path


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',action='store_true')
    args=p.parse_args()
    path=shot()
    cmd=[os.environ['NANORENDER'],'render',str(path),'--ray-tracing','quick']
    if args.proof:
        for n in (0,109,169,229):
            sp.run([*cmd,'--time',str(n/FPS),'--samples','8','--size','960x540',
                    '--out',str(path.parent/f'proof{n}.png')],check=True)
    else:
        sp.run([*cmd,'--anim',str(path.parent),'--samples','18','--fps','24','--frame-format','png',
                '--size','1920x1080'],check=True)
