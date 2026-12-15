"""A brass silk moth, with articulated wing pairs, coiled springs and enamel ocelli."""
import argparse
from math import sin,cos,pi,atan2,degrees
import os
import subprocess

import numpy as np
import cv2 as cv
from scipy.interpolate import CubicSpline

from marionette import Stage


N,FPS=96,24
T=np.arange(N)/FPS
PHASE=2*pi*(T*1.0+.016*np.sin(T*5))
TURN=2*pi*T/4


def pigment(s,name,rear):
    # The same radial coordinates are used in the openwork veins and in the enamel.
    n=1024
    v,u=np.mgrid[1:0:n*1j,0:1:n*1j].astype('f')
    rng=np.random.default_rng(1701)
    def noise(w,h):
        a=rng.normal(size=(h,w)).astype('f')
        return cv.resize(a,(n,n),interpolation=cv.INTER_CUBIC)
    ripple=u+.013*np.sin(18*v)+.011*np.sin(56*v)+.008*noise(9,16)
    grad=np.interp(ripple,[0,.23,.48,.54,.74,.78,.85,.88,.90,.96,1],
        [1,.67,.145,.055,.29,.335,.065,.71,.025,.018,.64])
    t=(.72+.22*np.sin(v*48+u*2)+.18*noise(5,260)+.13*noise(350,500))
    light=np.maximum(.01,grad*t)
    center=(u-.692)**2+((v-.489)*(.68 if not rear else 1))**2
    r=np.sqrt(center)
    if rear:
        light=np.where(r<.16,np.interp(r,[0,.054,.064,.09,.102,.112,.14,.16],
                                         [.9,.11,.48,.02,.024,.83,.25,.20]),light)
    im=np.dstack([np.interp(light,[0,.28,.68,1.15],[25,141,232,255]),
                  np.interp(light,[0,.28,.68,1.15],[16,29,73,162]),
                  np.interp(light,[0,.28,.68,1.15],[23,5,2,17])])
    if not rear:
        tint=np.clip(1-abs(ripple-.571)*7,0,1)
        im=im*(1-tint[:,:,None]*.85)+tint[:,:,None]*[8,25,32]
    path=s.dir/(name+'.png')
    cv.imwrite(str(path),np.uint8(im[:,:,::-1]))
    s.material(name,'#ffffff',.39,.48,base_color_image=str(path),emissive_image=str(path),
               emissive='#ffe7da',emissive_strength=.70,texture=.08,tile=.13)


def wing(s,side,rear):
    name='Train' if rear else 'Crown'
    root=s.group(name+str(side),'Thorax',(.117*side,.019 if rear else .17,-.035 if rear else .031))
    s.track(root,'rotation_euler',[(3*sin(a-.25),-side*(21+38*cos(a-.18*rear)),
                 side*(2.8*sin(a-.5*rear)-2)) for a in PHASE])
    if rear:
        radial=[.72,1.04,1.2,1.28,1.49,1.51,1.63,1.78,1.8,1.94,2,2.12,2.11,1.9,1.72]
    else:
        radial=[.89,1.57,1.99,2.21,2.49,2.65,2.87,3.04,3.18,3.36,3.42,3.28,2.86,2.32,1.54]
    edge=CubicSpline(np.linspace(0,1,len(radial)),radial)
    def at(u,v,z=0):
        a=np.radians(-77+73*v if rear else -21+54*v)
        r=(edge(v)-.044*np.sin(9*pi*v)**2)*u
        curl=.067*np.sin(pi*u)*np.sin(pi*v)+r*(.034*np.cos(2*pi*v)+.02*np.sin(pi*u))
        return np.stack((side*r*np.cos(a),r*np.sin(a),curl+z),axis=-1)
    u,v=np.meshgrid(np.linspace(.016,1,25),np.linspace(0,1,145))
    if side<0: u=u[:,::-1]
    x,y,z=np.moveaxis(at(u,v),2,0)
    path=s.dir/(root+'.obj')
    with path.open('w') as f:
        np.savetxt(f,np.stack([x,y,z],axis=-1).reshape(-1,3),fmt='v %.6f %.6f %.6f')
        np.savetxt(f,np.stack([u,v],axis=-1).reshape(-1,2),fmt='vt %.6f %.6f')
        m,n=u.shape
        i=np.arange(m*n).reshape(m,n)[:-1,:-1].ravel()+1
        quads=np.column_stack((i,i+1,i+1+n,i+n))
        np.savetxt(f,np.repeat(quads,2,axis=1),fmt='f %d/%d %d/%d %d/%d %d/%d')
    s.group(root+'Silk',root,material=name,shape=dict(type='file',path=str(path)))
    def wire(mat,u,v,r,z=.007):
        q=at(np.array(u),np.array(v),z)
        s.curve(root,mat,q,r,7,max(27,len(q)))
    v=np.linspace(0,1,128)
    for r,mat,w in [(1,'Gold',.013),(.984,'Spark',.0041),(.895,'Bronze',.008),(.87,'Gold',.0067)]:
        wire(mat,r,v,w)
    for k in range(10):
        v=k/9
        u=np.linspace(.055 if k in (0,3,6,9) else .22,1,27)
        f=v+.033*np.sin(2*pi*u)*sin(v*pi)
        w=.017 if k in (0,3,6,9) else .0083
        wire('Gold' if k in (0,9) else 'Copper',u,f,[w*(1.1-i*.61) for i in u])
        wire('Ember',u,f,.0036,w*.56+.011)
        if k==9: continue
        start=.23+.056*cos(v*2*pi)
        a=np.linspace(0,1,16)
        for r in (start,.76):
            wire('Gold',r-.042*np.sin(a*pi),v+a/9+.033*np.sin(2*pi*r)*sin(v*pi),.005)
        u=np.linspace(.65,.983,31)
        v=(k+.5)/9
        wire('Copper',u,v+.033*np.sin(2*pi*u)*sin(v*pi),.0057)
        p=at(.94,v,.018)
        s.ball(root,'Flare',p.tolist(),(.023,.023,.014),seg=14)
    if not rear:
        # Fine coaxial traces on the leading edge.
        for j in range(25):
            a=.34+.024*j
            wire('Spark',[a,a+.019,a+.032],[.934,.961,.982],.0041)
    if rear:
        t=np.linspace(0,2*pi,88)
        for r,mat,rad in [(.139,'Gold',.009),(.117,'Ember',.007),(.068,'Bronze',.012),(.058,'Gold',.006)]:
            wire(mat,.692+r*np.cos(t),.489+r*np.sin(t),rad,.027)
        s.ball(root,'Ink',at(.692,.489,.027).tolist(),(.086,.086,.04),seg=28)
        s.ball(root,'Flare',at(.692,.489,.062).tolist(),(.042,.042,.016),seg=24)


def body(s):
    s.group('Thorax')
    s.track('Thorax','rotation_euler',[(-2+3*sin(b),13*sin(b+.91),-4*cos(b)+3*sin(a)) for a,b in zip(PHASE,TURN)])
    s.track('Thorax','position',[(.108*sin(b),.034+.089*sin(a-.5),.141*cos(b)) for a,b in zip(PHASE,TURN)])
    def bead(m,x,y,z,w,h,d):
        s.ball('Thorax',m,(x,y,z),(w,h,d),seg=34)
    bead('Ink',0,.073,0,.192,.337,.178)
    bead('Gold',0,.379,.01,.153,.166,.145)
    bead('Ember',0,.431,.120,.041,.059,.026)
    for d in (-1,1):
        bead('Ink',d*.126,.425,.061,.075,.085,.081)
        bead('Spark',d*.142,.461,.126,.018,.027,.015)
        bead('Copper',d*.105,.083,.092,.119,.258,.105)
        p=s.group('Plume'+str(d),'Thorax',(d*.061,.502,.014))
        s.track(p,'rotation_euler',[(9*cos(a-.64),d*5*sin(a),d*7*sin(a-.83)) for a in PHASE])
        track=np.array([(0,0,0),(.074,.191,.044),(.239,.423,.102),(.45,.558,.148),(.57,.636,.12)])
        tip=CubicSpline(np.linspace(0,1,5),track*[d,1,1])
        s.curve(p,'Gold',tip(np.linspace(0,1,5)),[.017,.007,.008,.006,.003])
        for k in range(24):
            t=.14+.8*k/24
            q=tip(t)
            l=.109*sin(pi*t)
            s.curve(p,'Gold' if k%2 else 'Copper',[q,q+[-d*l*.39,l*.69,.024],q+[-d*l*.39,l*1.27,.021]],
                      [.005,.004,.001],sides=6,steps=7)
        s.ball(p,'Flare',tip(1).tolist(),(.021,)*3)
        for k in range(3):
            s.curve('Thorax','Bronze',[(d*.071,.19-k*.16,-.03),(d*.248,.173-k*.222,-.155),
                 (d*.347,.385-k*.46,-.24),(d*.461,.407-k*.51,-.201)],[.019,.014,.008,.002])
    for i in range(9):
        y=-.224-.095*i
        w=.129*(1-.007*i**2)
        bead('Ember',0,y,0,w*.85,.133,w*.84)
        bead('Ink',0,y+.024,.004,w,.059,w*.97)
        bead('Gold',0,y+.047,.004,w*1.05,.027,w*1.02)
        bead('Flare',0,y+.004,w,.012,.012,.008)
    bead('Flare',0,-1.068,0,.031,.063,.031)
    # An escapement nested in the wing casing.
    for m,r,z,w in [('Bronze',.171,.194,.023),('Gold',.154,.203,.012),
                    ('Spark',.138,.203,.006),('Copper',.09,.219,.015)]:
        s.curve('Thorax',m,[(r*cos(t),.08+r*sin(t),z) for t in np.linspace(0,2*pi,48)],w,steps=64)
    bead('Ink',0,.08,.173,.16,.157,.039)
    bead('Flare',0,.08,.224,.076,.076,.039)
    crown=s.group('Escapement','Thorax',(0,.08,.228))
    s.track(crown,'rotation_euler',[(0,0,degrees(t)) for t in TURN])
    for a in np.arange(20)*pi/10:
        s.group('Pin'+str(round(a*100)),crown,(.113*cos(a),.113*sin(a),0),(0,0,degrees(a)),material='Gold',
                shape=dict(type='box',size=(.028,.019,.024),radius=.005))


def build():
    s=Stage('evo-moth',N,-.28)
    s.dir=s.dir/'geometry'
    s.dir.mkdir(exist_ok=True)
    s.cmd('settings_update',fps=FPS,duration=4,grain=.002,bloom=.119,ao_distance=.12,
          vignette=.2,shutter=.236,sharpen=.083)
    s.cmd('world_update',background='solid',color_top='#090a0f',color_bottom='#060407',
          ground=False,env_intensity=.18)
    for m,c,r,b in [('Gold','#ffbc56',.27,.91),('Copper','#e65c23',.33,.76),
                    ('Bronze','#ad5821',.37,.84),('Ink','#031322',.25,.71)]:
        s.material(m,c,r,b,texture=.09,tile=.11)
    for name,c,p in [('Flare','#ff9b25',7),('Ember','#ff4104',2.7),('Spark','#ff8019',5.1)]:
        s.material(name,'#a94811',.31,.51,emissive=c,emissive_strength=p)
        s.track(name,'emissive_strength',[p*(.88+.31*sin(a-.61)) for a in PHASE])
    body(s)
    for rear in (False,True):
        pigment(s,'Train' if rear else 'Crown',rear)
        for side in (-1,1): wing(s,side,rear)
    for i,(pos,col,power,size) in enumerate([
            ((-3,3.8,3.71),'#ffbd73',234,(2.1,1.1)),((2,1.32,-2.14),'#ff7120',336,(3.8,.45)),
            ((2.8,.67,2.82),'#8fc3dd',117,(.58,3)),((-.43,-2.9,3.01),'#ffa343',102,(2.9,.31))]):
        s.group('Panel'+str(i),position=pos,look_at=(0,0,0),light=dict(type='area',intensity=power,color=col,size=size))
    s.group('Lens',camera=dict(fov=30,aperture=6.6))
    s.track('Lens','position',[(.31*sin(a),.25*cos(a),11.1+.41*cos(a)) for a in TURN])
    s.track('Lens','rotation_euler',[(degrees(atan2(-.25*cos(a),11.1)),degrees(atan2(.31*sin(a),11.1)),0) for a in TURN])
    s.track('Lens','focus_distance',[10.9+.41*cos(a) for a in TURN])
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(key['time']/2,7)
    return s


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--proof',type=int,nargs='+')
    args=p.parse_args()
    s=build()
    cmd=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    out=s.dir.parent
    if args.proof:
        for n in args.proof:
            subprocess.run(cmd+['--time',str(n/FPS),'--out',str(out/f'proof{n}.png'),
                                '--size','960x540','--samples','8'],check=True)
    else:
        subprocess.run(cmd+['--anim',str(out),'--fps','24','--frame-format','png',
                            '--size','1920x1080','--samples','16'],check=True)
