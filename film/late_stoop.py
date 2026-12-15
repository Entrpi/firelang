"""Three seconds at the postmaster's door. He is listening, and keeps the letter."""
import argparse
from math import atan2, degrees, hypot, sin, cos
import os
import subprocess

import numpy as np
from cast import palette, face, cap, tween
from door3d import box, spindle, surfaces, hardware, envelope, light
from marionette import Stage, ZERO
from wardrobe import dress

N=72


def porch(s):
    surfaces(s)
    s.material('Masonry','#514945',.89,texture=.71,tile=.41)
    s.material('Slate','#383641',.8,texture=.63,tile=.58)
    s.material('Iron','#292327',.41,.64,texture=.29,tile=.27)
    s.material('Brick','#683c32',.88,texture=.79,tile=.52)
    s.material('OldBrick','#53332f',.91,texture=.82,tile=.49)
    s.material('Lantern','#f59a32',.23,emissive='#ffb65b',emissive_strength=5.1)
    s.group('Entry')
    s.group('Door')
    # Mount the same brasswork and raised panels as the inside of this house.
    box(s,'Paint2',(0,1.6,-.054),(1.99,3.14,.083),.006,'Door')
    for k in (-1,1):
        box(s,'Paint0',(.874*k,1.589,-.004),(.237,3.114,.074),.006,'Door')
        for y,h in [(.575,.684),(1.777,1.026),(2.767,.46)]:
            x=.4*k
            box(s,'Paint1' if k<0 else 'Paint2',(x,y,-.006),(.64,h-.07,.04),.009,'Door')
            for j in (-1,1):
                box(s,'Paint3',(x+.338*j,y,.009),(.036,h+.016,.041),.011,'Door')
                box(s,'Paint0',(x,y+j*(h/2-.01),.009),(.64,.04,.041),.013,'Door')
        box(s,'Wall',(2.48*k,1.65,-.156),(2.96,3.5,.307))
        for i,(dx,d) in enumerate([(.03,.14),(.074,.186),(.126,.13),(.164,.093)]):
            box(s,'Oak1' if i%2 else 'Frame',((1.004+dx)*k,1.67,.046),(.074,3.34,d),.013)
        box(s,'Oak1',(1.094*k,.156,.04),(.185,.302,.149),.014)
    box(s,'Paint1',(0,1.586,.004),(.096,3.002,.061),.007,'Door')
    for y,h in [(.132,.201),(1.09,.339),(2.43,.27),(3.047,.153)]:
        box(s,'Paint0',(0,y,.003),(h,1.514,.067),.006,'Door',(0,0,90))
    box(s,'Sun',(0,.008,.008),(2,.014,.012),.002)
    box(s,'Slate',(0,-.061,1.3),(6,.12,2.86),.008)
    hardware(s)
    rng=np.random.default_rng(432)
    for k in (-1,1):
        for j in range(15):
            x=1.201
            for r in range(5):
                w=.411 if j%2==0 or r else .207
                b=rng.choice(['Brick','OldBrick','Masonry','OldBrick'])
                box(s,b,(k*(x+w/2),.18+j*.18,.018+rng.uniform(0,.012)),
                    (w-.01,.169,.064),.011)
                x+=w
    g=s.group('Sconce','Entry',(-3.46,2.141,.249))
    box(s,'Iron',(0,0,-.159),(.12,.322,.103),.019,g)
    box(s,'Lantern',ZERO,(.153,.281,.145),.004,g)
    for k in (-1,1):
        for j in (-1,1):
            box(s,'Iron',(k*.076,0,j*.072),(.012,.31,.012),.003,g)
        box(s,'Iron',(0,k*.146,0),(.177,.027,.18),.006,g)
        box(s,'Brass',(0,k*.167,0),(.185,.014,.19),.005,g)
    s.oval(g,'Iron',[(.17,.151,.151,0),(.196,.131,.131,0),(.261,.04,.04,0),(.271,.01,.01,0)],32,12)
    s.ball(g,'Brass',(0,.28,0),(.026,)*3,seg=20)


def street(s):
    s.material('Frost','#a5b7ce',.85,texture=.58,tile=.27)
    s.material('Distant','#173753',.79,emissive='#3b526e',emissive_strength=.37)
    s.material('Evening','#513721',.79,emissive='#e59755',emissive_strength=.86)
    s.material('Night','#1f2841',.68,emissive='#263b59',emissive_strength=.51)
    # The narrow lane beyond the porch falls away to snow-covered cottages.
    box(s,'Night',(-10,1,.2),(1,14,16))
    box(s,'Frost',(-4,-.16,1.3),(5,.15,4))
    box(s,'Slate',(-2.377,.59,.087),(2.63,.092,.109))
    box(s,'Frost',(-2.377,.651,.087),(2.65,.038,.109),.015)
    for j in range(5):
        z=1.2-j*1.751
        h=2.12+.69*sin(j*4)
        x=-5.56-.43*cos(j)
        g=s.group('House'+str(j),'Entry',(x,0,z),(0,90,0))
        box(s,'Distant',(0,h*.5,0),(1.74,h,2),.026,g)
        box(s,'Night',(.469,h+.24,0),(.211,1.152,.211),.01,g)
        box(s,'Distant',(0,h,0),(1.207,1.207,1.95),.004,g,(0,0,45))
        for k in (-1,1):
            box(s,'Night',(k*.457,h+.324,.02),(1.489,.133,2.23),.012,g,(0,0,-45*k))
            box(s,'Frost',(k*.484,h+.37,.02),(1.449,.099,2.248),.017,g,(0,0,-45*k))
            for y in (.347,1.29):
                if y>h-.31: continue
                x=.423*k
                box(s,'Night',(x,y,1.009),(.453,.642,.118),.021,g)
                box(s,'Evening' if j%2==1 or k>0 else 'Night',(x,y,1.079),(.359,.576,.026),.009,g)
                box(s,'Night',(x,y,1.113),(.036,.601,.041),.003,g)
                box(s,'Night',(x,y,1.113),(.39,.03,.041),.003,g)
                box(s,'Frost',(x,y-.313,1.109),(.485,.038,.171),.01,g)


def coat(s):
    s.oval('Torso','WCoat',[(-3.99,1.213,.759,.012),(-3.937,1.432,.941,0),
        (-3.61,1.435,.91,0),(-3.233,1.334,.829,0),(-2.85,1.35,.829,0),
        (-2.522,1.362,.813,0)],65,18)
    for k in (-1,1):
        s.ball('Torso','WCoat',(k*.549,-4.674,0),(.498,1.395,.578),seg=33)
        s.ball('Torso','Binding',(k*.55,-5.79,.182),(.522,.333,.867),seg=32)
        s.ball('Torso','WGold',(.525*k,-3.368,.863),(.093,.093,.027),seg=24)
    s.curve('Torso','WCoat',[(1.291,-1.857,.074),(1.576,-2.82,.013),(1.579,-3.41,.133)],
            [.372,.342,.255],21,26)
    s.ball('Torso','Glove',(1.577,-3.682,.121),(.253,.421,.259))
    # Ribbing continues all the way behind the ears.
    for k in range(3):
        angles=np.linspace(1.17,5.54,51)
        r=1.012+.019*k
        s.curve('Scarf','WYarn',[(r*sin(a),-.955-.073*k,.827*cos(a)) for a in angles],
                .089,10,52)
    for i in range(2):
        a=np.linspace(1.46,4.86,71)
        for j in range(5):
            y=-1.01+(i*2-1)*.215*np.sin(a)+(j-2)*.059
            width=1.011+.149-.012*(j-2)**2
            path=np.stack((width*np.sin(a),y,(width-.221)*np.cos(a)),axis=1)
            s.curve('Scarf','WYarn' if j%2 else 'WLoop',path,.038,7,81,3,.91)


def bag(s):
    s.material('Hide','#6f3721',.51,texture=.42)
    s.material('Binding','#462318',.38,texture=.32)
    s.material('Thread','#cf985d',.78)
    # A soft leather strap lying over the shoulder, broad enough to read on edge.
    path=np.array([[.91,-1.26,.48],[.97,-1.04,-.047],[.768,-1.201,-.609],
                   [.18,-1.542,-.872],[-.49,-1.927,-.853],[-1.227,-2.42,-.733],
                   [-1.475,-2.764,-.373]])
    for i in range(-4,5):
        pts=path+[0,.025*i,.001]
        s.curve('Torso','Binding' if abs(i)==4 else 'Hide',pts,.027,8,36)
    g=s.group('Bag','Torso',(-1.236,-2.866,-.332),(0,-66,2))
    box(s,'Binding',ZERO,(1.699,1.124,.511),.139,g)
    box(s,'Hide',(0,-.053,.023),(1.685,1.035,.601),.107,g)
    box(s,'Binding',(0,.271,.103),(1.769,.756,.54),.098,g)
    box(s,'Hide',(0,.266,.147),(1.738,.739,.501),.085,g)
    for k in (-1,1):
        box(s,'Binding',(.485*k,.05,.421),(.17,.698,.049),.015,g)
        for j in (-1,1):
            box(s,'Brass',(.485*k+.094*j,.038,.462),(.031,.223,.027),.008,g)
            box(s,'Brass',(.485*k,.038+.103*j,.462),(.21,.031,.027),.008,g)
        s.ball(g,'Brass',(.485*k,-.215,.448),(.024,.024,.013),seg=16)
    for i in range(21):
        box(s,'Thread',(-.764+i*.075,-.05,.398),(.038,.009,.009),.003,g)


def hand(s):
    # Right sleeve pinned at the shoulder. The forearm and the envelope tip
    # together around the hinge of the elbow, then hesitate before the slot.
    s.material('Glove','#47252a',.62,texture=.43)
    g=s.group('Elbow','Torso',(-1.55,-2.355,.227))
    s.curve(g,'WCoat',[(0,.045,-.3),(0,0,0),(.003,.106,.58),(.083,.432,1.07),
                       (.107,.554,1.36)],[.284,.401,.333,.309,.253],32,34)
    for i in range(3):
        side=s.group('Cuff'+str(i),g,(.1,.47+.036*i,1.173+.069*i),(64,-1,0))
        spindle(s,side,['WTrim','WSeam','WTrim'][i],ZERO,.317-.004*i,.039 if i==1 else .087,.01,ZERO)
    s.ball(g,'WGold',(-.211,.525,1.225),(.037,.056,.056))
    grip=s.group('Grip',g,(.1,.695,1.633),(0,-85,0))
    s.ball(grip,'Glove',(-.05,0,-.111),(.371,.283,.238),(0,0,32))
    for j in range(4):
        s.ball(grip,'Glove',(.055+.087*j,.237-.097*j,-.083),(.189,.078,.097),
               (0,0,27-j*6),seg=27)
    s.ball(grip,'Glove',(.114,.133,.079),(.242,.094,.111),(8,3,-22))
    envelope(s)
    a=next(c['args'] for c in s.lines if c['args'].get('name')=='Envelope')
    a.update(parent='Grip',position=(.792,.343,.014),rotation=(76,0,12),scale=(3.5,)*3)
    s.track('Elbow','rotation_euler',tween(N,(0,(11,0,0)),(10,(13,0,0)),
            (38,(11.5,0,0)),(60,(-4,2,0)),(71,(-3.5,2,0))))


def arthur(s):
    palette(s)
    s.group('Carrier',position=(-.485,1.645,1.16),rotation=(0,143,0),scale=(.268,)*3)
    s.group('Torso','Carrier')
    s.group('Neck','Torso',(0,-.84,0))
    s.group('Head','Neck',(0,.84,0))
    face(s,True)
    cap(s)
    dress(s,True)
    bag(s)
    hand(s)
    coat(s)
    # Comb the hair at the back of the head, which the portrait never showed.
    for i in range(12):
        a=1.76+.252*i
        p=[(sin(a+.02*j)*r,y,cos(a+.02*j)*r) for j,(y,r) in enumerate(
            [(.63,.798),(.37,.9),(.113,.913),(-.291,.884),(-.436,.857)])]
        s.curve('Head','White',p,[.097,.162,.174,.139,.002],14,22,9,.96)
    for side in ['L','R']:
        s.track('Lid'+side,'scale',[(.001,)*3]*N)
        s.track('Iris'+side,'rotation_euler',tween(N,(0,(14,3,0)),(15,(14,3,0)),
                                                  (18,(-2,2,0)),(38,(0,6,0)),(55,(6,8,0))))
    s.track('Neck','rotation_euler',tween(N,(0,(14,-14,-4)),(17,(15,-15,-4)),
            (34,(2,-5,0)),(42,(1,-6,1)),(66,(4,-4,0))))
    s.track('Torso','position',tween(N,(0,(0,.014,0)),(15,(0,-.015,.014)),
            (43,(0,.023,.022)),(71,(0,-.009,.051))))
    s.track('Scarf','rotation_euler',tween(N,(0,(3,-4,1)),(14,(1,1,-1)),(33,(0,0,0))))
    s.track('Bag','rotation_euler',tween(N,(0,(0,-66,5)),(15,(1,-66,1)),(32,(0,-66,2))))


def shot():
    s=Stage('stoop',N,.27)
    s.cmd('world_update',background='solid',color_top='#6385bc',color_bottom='#42303b',
          env_intensity=.33,ground=False)
    s.cmd('settings_update',duration=N/24,fps=24,shutter=.13,ao=1.4,ao_distance=.109,
          bloom=.089,grain=.004,vignette=.22)
    porch(s)
    street(s)
    arthur(s)
    light(s,'Dawn',(1.41,3.76,2.829),(0,1.4,.46),'#9ccaff',103,(1.42,1.6))
    light(s,'Amber',(-1.416,2.053,.321),(-.32,1.47,.861),'#ffa147',24,(.214,.372))
    light(s,'Edge',(-1.12,2.111,2.96),(-.28,1.2,1.12),'#88baff',51,(.403,.743))
    light(s,'Leak',(.741,.294,.38),(.43,1.12,.03),'#ff9348',3,(.31,.481))
    light(s,'Leaf',(.522,1.93,.442),(-.138,1.312,1.11),'#ffe0ac',6,(.32,.45))
    light(s,'Under',(.432,.765,2.193),(-.48,.882,1.348),'#d6b3a0',4.25,(.68,.57))
    light(s,'Lacquer',(.755,1.73,1.112),(.318,1.6,.07),'#b1e2d4',5.2,(.66,1.111))
    light(s,'Bell',(-3.155,2.16,.33),(-2.952,1.811,.023),'#ff993e',4,(.312,.34))
    light(s,'Paving',(-1.14,.949,2.4),(-.33,.863,1.128),'#db8b61',3.1,(.341,.113))
    s.group('Lens',camera=dict(fov=30,aperture=1.35))
    eye=tween(N,(0,(2.477,1.54,2.964)),(71,(2.55,1.393,2.38)))
    aim=tween(N,(0,(-.09,1.315,.55)),(71,(-.085,1.38,.491)))
    focus=tween(N,(0,(-.28,1.6,.944)),(33,(-.24,1.6,.92)),(71,(0,1.152,.39)))
    delta=aim-eye
    s.track('Lens','position',eye)
    s.track('Lens','rotation_euler',[(degrees(atan2(y,hypot(x,z))),degrees(atan2(-x,-z)),0)
            for x,y,z in delta])
    s.track('Lens','focus_distance',np.sum((focus-eye)*delta,axis=1)/np.linalg.norm(delta,axis=1))
    s.cmd('camera_set_active',camera='Lens')
    for key in s.keys: key['time']=round(key['time']/2,7)
    return s


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--proof',nargs='+',type=int)
    args=parser.parse_args()
    s=shot()
    cli=[os.environ.get('NANORENDER','nanorender'),'render',str(s.write()),'--ray-tracing','quick']
    if args.proof:
        for i in args.proof:
            subprocess.run(cli+['--time',str(i/24),'--size','1280x720','--samples','10',
                               '--out',str(s.dir/f'proof{i}.png')],check=True)
    else:
        subprocess.run(cli+['--anim',str(s.dir),'--fps','24','--frame-format','png',
                            '--size','1920x1080','--samples','24'],check=True)
