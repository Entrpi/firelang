"""Retarget the two hands of the station clock from 8:00 back to 7:49."""
import os
import subprocess
from stage import BUILD, HERE

src=(HERE/'clock.nr').read_text().splitlines()
scene=BUILD/'rewind.nr'
frames=BUILD/'rewind'
frames.mkdir(exist_ok=True,parents=True)
# Eleven detents at the same instants as the sound of the escapement.
steps='+'.join(f'smoothstep({.363*i:.4f},{.363*i+.17:.4f},t)' for i in range(11))
for i,line in enumerate(src):
    if line.startswith('settings_update'):
        src[i]=line.replace('duration:6','duration:4')
    for hand,angle,delta in [('hour',-240,.5),('minute',0,6)]:
        if line.startswith('animate({target:'+hand+'.id,'):
            src[i]=line.split('},')[0].replace('end:6','end:4')+'},[0,0,'+f'{angle}+{delta}*({steps})])'
scene.write_text('\n'.join(src)+'\n')
subprocess.run([os.environ.get('NANORENDER','nanorender'),'render',str(scene),'--anim',str(frames.resolve()),
                '--size','1920x1080','--samples','24','--fps','12','--ray-tracing','quick','--frame-format','png'],check=True)
