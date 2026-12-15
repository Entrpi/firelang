"""Eleven Minutes Late. The house takes delivery, then a warning in a hurried hand."""
import argparse
from math import atan2, cos, degrees, hypot, pi, sin
import os
import subprocess

import cv2 as cv
import numpy as np
from scipy.interpolate import CubicSpline

from door3d import box, envelope, hall, light, spindle, surfaces, write
from marionette import Stage, ZERO
from stage import ease, u


def workshop(name, frames):
    s = Stage(name, frames, exposure=.18)
    s.cmd('world_update', background='solid', color_top='#4d698a', color_bottom='#382c26',
          env_intensity=.28, ground=False)
    s.cmd('settings_update', bloom=.076, grain=.006, ao_distance=.086, vignette=.19,
          fps=24, duration=frames/24, shutter=.21 if name=='delivery' else .08)
    surfaces(s)
    hall(s)
    light(s,'Window',(1.3,2.23,2.2),(0,1,0),'#a7ccf1',58,(.56,1.68))
    light(s,'Lamp',(-1.75,1.46,1.19),(0,.54,0),'#ff9a4b',13,(.46,.85))
    return s


def camera(s, frames, fov, stop):
    s.group('Lens',camera=dict(fov=fov,aperture=stop))
    eye,aim,focus = map(np.asarray,zip(*frames))
    delta = aim-eye
    s.track('Lens','position',eye)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),0)
                                     for x,y,z in delta])
    s.track('Lens','focus_distance',np.sum((focus-eye)*delta,axis=1)/np.linalg.norm(delta,axis=1))
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys:
        key['time'] = round(key['time']/2,7)


def delivery():
    s = workshop('delivery',60)
    # Lay the slit of sunlight flat on the sill so the letter masks it on its
    # way through. The seal clears the door by just over a millimetre.
    for c in s.lines:
        a = c['args']
        if a.get('material') == 'Sun':
            a.update(position=(0,.00009,-.022),
                     shape=dict(type='box',size=(1.985,.00014,.121),radius=.00005))
    envelope(s)
    light(s,'Gap',(0,.047,.06),(0,0,.82),'#ff9331',4.2,(1.76,.072))
    light(s,'Waxlight',(-.45,.54,.78),(0,0,.7),'#ffbe77',2.27,(.24,.24))
    path, rot, lens = [], [], []
    for i in range(s.frames):
        # Push to clear the sill, then a friction-limited coast. A corner
        # catches a nail, spinning the letter as it comes to a stop.
        if i<12:
            q = u(4,12,i)
            z = -.245+.385*q*q
        else:
            z = .706-.566*(1-u(12,24,i))**2
        turn = ease(12,31,i)
        x = -.096+.105*turn+.016*sin(turn*pi)
        angle = -3+20*turn+1.8*sin(turn*pi*2)
        tip = .91*sin(pi*u(13,17,i))-.32*sin(pi*u(17,21,i))
        bank = -.65*sin(pi*u(14,20,i))
        height = .0043+.00255*abs(tip)+.0044*abs(bank)
        path.append((x,height,z))
        rot.append((tip,angle,bank))
        dolly = ease(-3,63,i)
        pickup = ease(1,24,i)
        p = .72*dolly+.28*pickup
        eye = (.214-.265*p,.602-.182*p,2.96-1.53*p)
        aim = (.02-.02*p,.602-.477*pickup-.108*dolly,.036+.654*p)
        target = np.array((x,.025,z+.026))
        # Focus stays on the crack until the letter is committed to its path.
        f = ease(8,28,i)
        focus = (1-f)*np.array([0,.034,0])+f*target
        lens.append((eye,aim,focus))
    s.track('Envelope','position',path)
    s.track('Envelope','rotation_euler',rot)
    camera(s,lens,30,3.4)
    return s


# Centre lines for a single urgent note. The macro lens sees ink bleeding
# sideways into the rag paper, nib pressure and a few dry streaks.
HAND = {
    'D': (.68, [[(.04,0),(.02,.38),(.04,1.04)],
                [(-.035,.035),(.32,0),(.59,.16),(.66,.44),(.56,.72),(.23,.94),(-.025,1.)]]),
    'O': (.7, [[(.43,.02),(.16,.07),(.014,.43),(.049,.86),(.27,1.01),
                (.59,.82),(.71,.42),(.62,.1),(.4,-.02),(.24,.039)]]),
    'N': (.64, [[(.018,1.03),(.045,.5),(0,-.015)],[(0,-.015),(.34,.58),(.626,1.0)],
                [(.626,1),(.64,.45),(.637,-.05)]]),
    '’': (.13, [[(.091,-.057),(.113,.015),(.012,.205)]]),
    'T': (.74, [[(-.027,.055),(.42,.02),(.763,-.003)],[(.37,.045),(.347,.47),(.333,1.016)]]),
    'L': (.61, [[(.024,-.015),(.013,.443),(0,1.01)],[(0,1.01),(.26,.97),(.635,.96)]]),
    'E': (.615, [[(.029,.034),(.02,.53),(.013,1.025)],[(-.017,.048),(.28,.017),(.65,-.024)],
                 [(.018,.533),(.221,.49),(.491,.475)],[(-.003,1.02),(.266,.984),(.66,.949)]]),
    'A': (.78, [[(-.018,1.034),(.155,.47),(.352,-.02)],[(.352,-.02),(.519,.458),(.78,.996)],
                [(-.016,.674),(.39,.595),(.78,.54)]]),
    'I': (.445, [[(.228,.04),(.21,.61),(.204,1.01)],[(-.012,.013),(.42,.002)],
                 [(-.003,1.02),(.47,.984)]]),
    '.': (.12, [[(.03,.93),(.062,.99),(.097,.939),(.03,.932)]]),
}


def message(s):
    shape=(1152,2048)
    ink=np.zeros(shape,np.uint8)
    rng=np.random.default_rng(169)
    def stroke(points,weight):
        co=np.asarray(points)
        t=np.r_[0,np.cumsum(np.linalg.norm(np.diff(co,axis=0),axis=1))]
        u=np.linspace(0,1,round(t[-1]/1.6)+2)
        path=CubicSpline(t/t[-1],co,bc_type='natural')(u)
        rough=rng.normal(0,1.4,(max(3,round(t[-1]/29)),2))
        path+=CubicSpline(np.linspace(0,1,len(rough)),rough)(u)
        power=.9+.12*np.sin(u*8+rng.uniform(0,5))+.10*rng.normal(size=len(u))
        power*=np.minimum(1,.4+np.minimum(u*6,(1-u)*8))
        for p,w in zip(path,power):
            nib=(round(weight*w*1.09),round(weight*w*.72))
            cv.ellipse(ink,tuple(np.rint(p).astype(int)),nib,-37,0,360,255,-1,cv.LINE_AA)
    for line,top,height in [('DON’T LET',144,303),('DAD IN.',586,341)]:
        x=0.
        copies=[]
        for letter in line:
            if letter==' ':
                x+=.367
                continue
            width,outlines=HAND[letter]
            h=rng.uniform(.927,1.055)
            offset=rng.uniform(-.052,.051)
            lean=rng.uniform(.034,.164)
            for outline in outlines:
                a,b=np.asarray(outline).T
                copies.append(np.stack((x+a+lean*(1-b), b*h+offset),axis=1))
            x+=width+.262
        scale=min(324,1672/(x-.262))
        origin=1024-scale*(x-.14)/2
        for points in copies:
            p=points*np.array([scale,height])+[origin,top]
            p[:,1]-=(p[:,0]-1024)*(.035 if line[0:2]=='DO' else .012)
            stroke(p,rng.uniform(19,24))
        if line.startswith('DAD'):
            stroke([(origin-46,1026),(origin+143,1007),(origin+650,998),(origin+902,984)],10)
            stroke([(origin+23,1050),(origin+156,1031),(origin+817,1001)],5)
    fiber=rng.normal(0,1,shape).astype('f')
    body=cv.resize(rng.normal(size=(16,25)),shape[::-1],interpolation=cv.INTER_CUBIC)
    grain=.95+.045*fiber+.027*body
    stain=ink.astype('f')/255
    stain=np.clip(stain+.31*cv.GaussianBlur(stain,(13,13),2.2)+.019*fiber,0,1)[:,:,None]
    color=grain[:,:,None]*(1-stain)*[162,210,245]
    color+=stain*(np.array([20,14,24])+8*fiber[:,:,None])
    s.material('Warning','#ffffff',.86,texture=.49,tile=.236,
               base_color_image=write(s,'warning-ink',color))


def folded_note(s):
    message(s)
    rng = np.random.default_rng(459)
    rows,cols = 96,156
    v,u = np.mgrid[0:1:96j,0:1:156j]
    x,z = (u-.5)*.672,(v-.5)*.376
    fiber = cv.resize(rng.normal(size=(10,12)),(cols,rows),interpolation=cv.INTER_CUBIC)
    height = .001*fiber+.006*np.exp(-abs(x)*102)-.0037*np.exp(-abs(z)*133)
    height += .003*np.cos(x*15+.2)*np.sin(z*22)
    height += .016*np.maximum(0,abs(x)/.336+abs(z)/.188-1.19)**3
    height += .034*np.exp(-((u-.99)/.13)**2-(v/.135)**2)
    height -= height.min()-.0003
    x += rng.normal(0,.0006,x.shape)
    z += rng.normal(0,.00062,z.shape)
    path=s.dir/'page.obj'
    with path.open('w') as f:
        np.savetxt(f,np.stack([x,height,z],2).reshape(-1,3),fmt='v %.6f %.6f %.6f')
        np.savetxt(f,np.stack([u,1-v],2).reshape(-1,2),fmt='vt %.6f %.6f')
        a=np.arange(1,rows*cols+1).reshape(rows,cols)[:-1,:-1].flatten()
        q=np.stack([a,a+cols,a+cols+1,a+1],1)
        np.savetxt(f,q.repeat(2,1),fmt='f %d/%d %d/%d %d/%d %d/%d')
    s.group('Page','Desk',rotation=(0,1.3,0),material='Warning',shape=dict(type='file',path=str(path)))
    breath = [.51*sin(i*.28)*np.exp(-((i-43)/12)**2)+.14*sin(i*.19) for i in range(s.frames)]
    s.track('Page','scale',[(1,1+a,1) for a in breath])


def warning():
    s=workshop('warning',72)
    s.group('Desk','Entry',(0,.345,.7))
    box(s,'Oak1', (0,-.031,0),(.84,.06,1.46),.009,'Desk',(0,90,0))
    box(s,'Leather',(0,-.004,0),(1.135,.008,.49),.004,'Desk')
    for z in [-.222,.222]:
        box(s,'Patina',(0,.0001,z),(.95,.0003,.002),.0001,'Desk')
        box(s,'Brass',(0,.0001,z*1.023),(.95,.0003,.0008),.0001,'Desk')
    # Torn envelope and broken pieces of the seal still on the blotter.
    box(s,'Linen',(.516,.003,-.079),(.275,.006,.253),.003,'Desk',(0,18,0))
    box(s,'Paper',(.518,.007,-.117),(.286,.003,.169),.001,'Desk',(0,14,0))
    for ring in range(8):
        a=ring*.376+.85
        s.ball('Desk','Wax',(.389+.036*sin(a),.012,-.129+.041*cos(a)),
               (.013,.008,.016),(0,18*ring,0),seg=18)
    for x,z,r in [(.39,-.059,.005),(.38,-.078,.007),(.357,-.12,.004),(.356,-.104,.003)]:
        s.ball('Desk','Wax',(x,.003,z),(r,.004,r),seg=16)
    barrel=s.group('Pen','Desk',(-.395,.012,.037),(0,-11,0))
    spindle(s,barrel,'Paint1',ZERO,.012,.358)
    spindle(s,barrel,'Brass',(0,0,-.182),.011,.021)
    spindle(s,barrel,'Patina',(0,0,-.194),.006,.014)
    for off in [-.123,-.113,.145,.156]:
        spindle(s,barrel,'LightBrass',(0,0,off),.0126,.004,.001)
    s.ball(barrel,'Brass',(0,.003,-.217),(.007,.002,.025))
    folded_note(s)
    light(s,'Sconce',(-.614,.677,.553),(0,.345,.7),'#ffbf7a',4.17,(.136,.142))
    # Light passing the edge of the curtain grazes the page.
    curtain=box(s,'Wall',(-.495,.587,.429),(.026,.25,.166))
    s.track(curtain,'position',[(-.495,.587,.429+.095*ease(8,66,i)) for i in range(s.frames)])
    lens=[]
    for i in range(s.frames):
        f=.74*ease(-7,83,i)+.26*i/71
        eye=(.024-.052*f,1.295-.153*f,1.021+.023*f)
        lens.append((eye,(.004-.013*f,.358,.699),(0,.356,.7)))
    camera(s,lens,30,5.6)
    return s


def shoot(s, proofs):
    cli = [os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    if proofs:
        for i in proofs:
            subprocess.run(cli+['--time',str(i/24),'--out',str(s.dir/f'pose-{i}.png'),
                                '--size','960x540','--samples','8'],check=True)
    else:
        subprocess.run(cli+['--anim',str(s.dir),'--fps','24','--frame-format','png',
                            '--size','1920x1080','--samples','24'],check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--shot',choices=['delivery','warning'])
    parser.add_argument('--proof',type=int,nargs='+')
    args = parser.parse_args()
    if args.shot != 'warning': shoot(delivery(),args.proof)
    if args.shot != 'delivery': shoot(warning(),args.proof)
