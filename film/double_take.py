"""A silent, looping two-shot for inspecting the two rigs outside the edit."""
import subprocess
import sys
import cv2 as cv
import numpy as np
from cast import set_up, tween
from wardrobe import dress
from stage import BUILD, H, W, paste, nr, soft, gain
from animated import DEST, office, vignette

N=72
OUT=DEST.with_name('Eleven-Minutes-Early-Cast.mp4')


def turn(arthur):
    s=set_up(arthur)
    actor='arthur' if arthur else 'postmaster'
    # Keep performance assets isolated, even when inspecting both at once.
    s.dir=(BUILD/(actor+'-turn')).resolve()
    s.dir.mkdir(parents=True,exist_ok=True)
    s.frames=N
    s.cmd('settings_update',duration=N/12)
    dress(s,arthur)
    k=1 if arthur else -1
    def pose(*keys):
        return tween(N,*[(a+(0 if arthur or a==0 or a==N else 3),v) for a,v in keys])
    def spin(target,values):
        s.track(target,'rotation_euler',np.array(values)*[1,k,k])
    spin('Torso',pose((0,(0,-7,0)),(12,(0,-23,2)),(18,(1,-21,1)),
                      (32,(0,22,-1)),(41,(1,24,-2)),(54,(0,4,2)),(61,(0,-1,-1)),(N,(0,-7,0))))
    spin('Neck',pose((0,(2,1,1)),(10,(-5,-32,4)),(16,(1,-30,0)),(21,(5,-6,-4)),
                     (29,(-4,38,-5)),(34,(-3,34,-2)),(40,(6 if arthur else -7,29,5)),
                     (43,(0,29,2)),(50,(-1,-8,-2)),(59,(2,1,0)),(N,(2,1,1))))
    spin('Scarf' if arthur else 'Bow',pose((0,(0,0,0)),(12,(0,3,-1)),(32,(0,-3,1.25)),
                                          (44,(0,-1,-.8)),(54,(0,1,0)),(N,(0,0,0))))
    spin('Cap' if arthur else 'Bun',pose((0,(0,0,0)),(11,(0,4,-2)),(16,(0,0,0)),(27,(0,-5,2)),
                                         (34,(0,0,0)),(48,(1,3,-1)),(55,(0,0,0)),(N,(0,0,0))))
    eye=pose((0,(0,6,0)),(3,(0,-22,0)),(16,(0,-9,0)),(18,(-7,31,0)),(27,(2,9,0)),(39,(-6,14,0)),
             (43,(-1,16,0)),(45,(0,-23,0)),(51,(0,4,0)),(59,(-3,1,0)),(N,(0,6,0)))
    brow=pose((0,0),(12,.042),(20,-.03),(29,.04),(40,.086),(46,-.014),(54,.08),(64,0),(N,0))
    blink=pose((0,1),(5,1),(6,.04),(7,.65),(8,1),(46,1),(47,.05),(48,.72),(49,1),(N,1))
    for sign,label in [(-1,'L'),(1,'R')]:
        spin('Iris'+label,eye-[0,sign*2.4*k,0])
        s.track('Open'+label,'scale',[(1,v,.16 if v<.1 else 1) for v in blink])
        s.track('Lid'+label,'scale',[(1,1,1) if v<.1 else (.005,.005,.005) for v in blink])
        s.track('Brow'+label,'position',[(.364*sign,.371+y*(1+.45*sign),.819) for y in brow])
    if not arthur:
        s.track('Word','scale',[(.91,.1,.6)]*N)
        s.track('Word','position',[(0,-.56,.831)]*N)
    s.shoot(samples=16)


def together(i):
    wall=gain(soft(office(False),29),.63)
    for label,dx in [('arthur',-470),('postmaster',470)]:
        paste(wall,nr(label+'-turn',i),dx,0)
    return cv.multiply(wall,vignette,scale=1/255)


def project():
    tmp=OUT.with_suffix('.tmp.mp4')
    with subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24',
            '-s',f'{W}x{H}','-r','12','-i','-','-vf','fps=24,scale=out_color_matrix=bt709,format=yuv420p',
            '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-c:v','libx264',
            '-crf','16','-movflags','+faststart',str(tmp)],stdin=subprocess.PIPE) as proc:
        for i in range(N): proc.stdin.write(together(i).tobytes())
    if proc.returncode: raise RuntimeError('Could not encode cast preview')
    tmp.replace(OUT)


if __name__=='__main__':
    if '--composite' not in sys.argv:
        for who in (True,False): turn(who)
    project()
