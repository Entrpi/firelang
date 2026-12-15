"""Arthur, dressed for his round. +Z faces forward. Lengths in head radii."""
from math import acos, atan2, degrees, hypot, pi, sin, cos
import numpy as np
from cast import palette, face, cap
from wardrobe import COAT, uniform
from late_stoop import bag
from door3d import box

STEP = 7
CONTACT = 3
SPEED = .5
UPPER, LOWER = 1.28, 1.22
SIDES = [(-1,'L'),(1,'R')]


def boots(s,k,side):
    hip=s.group('Thigh'+side,'Arthur',(k*.57,2.54,0))
    s.ball(hip,'Twill',(0,-.48,0),(.464,.863,.477),seg=38)
    s.ball(hip,'Twill',(0,-1.16,0),(.376,.438,.393))
    knee=s.group('Knee'+side,hip,(0,-UPPER,0))
    s.ball(knee,'Twill',(0,-.437,-.041),(.353,.731,.385))
    s.oval(knee,'Boot',[(-1.3,.266,.322,0),(-1.07,.353,.381,0),
           (-.78,.371,.401,-.02),(-.45,.38,.416,-.043)],42,16)
    s.oval(knee,'WTrim',[(-.59,.365,.416,-.042),(-.545,.403,.448,-.04),
           (-.44,.406,.442,-.043),(-.41,.375,.404,-.036)],38,12)
    s.curve(hip,'WTrim',[(.445*k,-.57,.03),(.408*k,-.94,.02),
                         (.368*k,-1.21,.055)],[.027,.029,.026])
    foot=s.group('Boot'+side,knee,(0,-LOWER,0))
    s.ball(foot,'Boot',(0,.037,0),(.364,.391,.398))
    s.ball(foot,'Boot',(0,-.047,.297),(.419,.277,.765))
    s.ball(foot,'Edge',(0,-.196,.324),(.432,.155,.802))
    box(s,'Edge',(0,-.281,-.12),(.74,.169,.55),.068,foot)
    for j in range(4):
        box(s,'Edge',(0,-.303,.458+j*.137),(.67,.077,.093),.021,foot)
        z=.285+.077*j
        y=.28-.035*j
        s.curve(foot,'Cord',[(-.227,y-.067,z),(.026,y,z),(.216,y-.067,z)],.026,7,14)


def sleeves(s,k,side):
    upper=s.group('Arm'+side,'Torso',(k*1.232,-1.487,0))
    s.curve(upper,'WCoat',[(0,.251,-.01),(.09*k,.116,0),(.13*k,-.228,0),
            (.249*k,-.881,0),(.265*k,-1.116,0)],[.025,.253,.403,.362,.306],32,26)
    lower=s.group('Elbow'+side,upper,(k*.265,-1.069,0))
    s.ball(lower,'WCoat',(0,-.022,0),(.364,.373,.352))
    s.oval(lower,'WCoat',[(-1.12,.28,.278,0),(-.52,.383,.378,0),
           (-.224,.393,.383,0),(.041,.326,.321,0)],30,21)
    for i,(r,mat) in enumerate([(.301,'WTrim'),(.314,'WSeam'),(.327,'WTrim')]):
        y=-1.066+i*.06
        s.oval(lower,mat,[(y-.04,r,r,0),(y,r+.022,r+.022,0),(y+.04,r,r,0)],35,6)
    s.ball(lower,'WGold',(k*.333,-.966,0),(.037,.068,.068))
    hand=s.group('Hand'+side,lower,(0,-1.21,0))
    s.ball(hand,'Glove',(0,-.101,0),(.292,.359,.334))
    for j in range(4):
        s.ball(hand,'Glove',(k*.151,-.159-.033*j,.218-.153*j),
               (.16,.22,.105),(7*j,0,-k*29),seg=24)
    s.ball(hand,'Glove',(-.117*k,-.179,.227),(.177,.27,.136),(29,0,21*k))


def arthur(s):
    palette(s)
    for mat,c,r in [('Boot','#351e1e',.32),('Edge','#191421',.61),('Twill','#303446',.83),
                    ('Cord','#b78a58',.6),('Glove','#47252a',.62),('WCoat','#171c32',.87),
                    ('WLinen','#efd9af',.6)]:
        s.material(mat,c,r,texture=.48)
    s.material('Brass','#d19844',.32,.83)
    s.group('Arthur')
    s.group('Torso','Arthur',(0,5.84,0))
    s.group('Neck','Torso',(0,-.84,0))
    s.group('Head','Neck',(0,.84,0))
    face(s,True)
    cap(s)
    for j in range(14):
        a=1.76+.213*j
        p=[(sin(a+.021*i)*r,y,cos(a+.021*i)*r) for i,(y,r) in enumerate(
           [(.66,.809),(.366,.95),(.11,.934),(-.211,.887),(-.356,.84)])]
        s.curve('Head','White',p,[.098,.162,.167,.135,.002],14,22,6,.96)
    bridge=s.mesh['Specs','Copper'][-1]
    bridge[:,:,2]+=.039*np.exp(-((abs(bridge[:,:,0])-.136)/.065)**2)
    s.oval('Torso','WCoat',[(-3.658,.1,.1,0),(-3.594,1.31,.825,0),
        (-3.491,1.367,.86,0),*COAT])
    uniform(s)
    bag(s)
    # Extra wool escaping from the knot at the nape of the neck.
    tail=s.group('Loose','Torso',(.47,-1.02,-.61))
    for j in range(8):
        a=(j-3.5)*.072
        s.curve(tail,'WLoop' if j%2 else 'WYarn',
            [(a,0,0),(a,-.22,-.53),(a,.14,-1.18),(a,.18,-1.78),
             (a,-.012,-2.55),(a,.14+.029*j,-3.05)],
            [.05,.063,.063,.056,.049,.04],7,44)
        s.curve(tail,'WHank',[(a,.14+.029*j,-3.04),(a+.005*j,.244+.023*j,-3.2),
                (a,.264+.019*j,-3.39+.06*sin(j*3.3))],[.041,.036,.004],6,12)
    for k,side in SIDES:
        sleeves(s,k,side)
        boots(s,k,side)
        for j in range(2):
            s.ball('Torso','WGold',(.499*k,-2.69-.574*j,.79),(.093,.093,.041))
    return s


# Relative to the hip in Z, above the pavement in Y, pitch in degrees.
# During stance the sole travels backwards at the exact speed of the body.
FOOT=[(.99,.408,-7),(.49,.367,0),(-.01,.367,0),(-.51,.367,0),
      (-1,.492,9),(-1.38,.884,36),(-1.576,1.32,62),(-1.47,1.739,89),
      (-1.171,1.91,105),(-.698,1.846,96),(-.171,1.48,66),
      (.551,1.077,32),(1.037,.759,4),(1.21,.562,-9)]
HEIGHT=np.array([2.527,2.347,2.303,2.389,2.568,2.709,2.686])


def solve(frame):
    z,y,p=FOOT[frame]
    v=HEIGHT[frame%STEP]-y
    reach=hypot(z,v)
    if not abs(UPPER-LOWER)<reach<UPPER+LOWER:
        raise ValueError(f'Impossible foot contact at {frame}')
    lift=atan2(z,v)+acos((UPPER**2+reach**2-LOWER**2)/(2*UPPER*reach))
    knee=acos((reach**2-UPPER**2-LOWER**2)/(2*UPPER*LOWER))
    return -degrees(lift),degrees(knee),p+degrees(lift-knee)


def run(s):
    f=np.arange(s.frames)-CONTACT
    a=pi*f/STEP
    height=HEIGHT[f%STEP]
    stride=np.cos(a+.05)
    s.track('Arthur','position',[(.091*sin(t+.21),0,i*SPEED) for i,t in enumerate(a)])
    def rot(name,xyz): s.track(name,'rotation_euler',xyz)
    lean=15.7-1.79*np.cos(2*a-1)
    s.track('Torso','position',[(0,y+3.27*cos(t),3.27*sin(t)) for y,t in zip(height,np.radians(lean))])
    rot('Torso',[(x,-8.5*d,2.81*sin(t)) for t,x,d in zip(a,lean,stride)])
    rot('Neck',[(-13.4-1.2*cos(t*2),7*d-13-7*sin(t*.19),-2.6*sin(t+.09)) for t,d in zip(a,stride)])
    rot('Cap',[(-3.7*sin(t*2),-2.7*cos(t),1.07*sin(t*2)) for t in a])
    rot('Scarf',[(2.1*sin(t*2-.88),-.87*sin(t),1.18*cos(t)) for t in a])
    rot('Loose',[(12*sin(2*t-2)+5*cos(3*t),-6*cos(t),16*sin(t)) for t in a])
    s.track('Bag','position',[(-1.021,-3+.098*cos(t*2),-1.075+.16*cos(t+.51)) for t in a])
    rot('Bag',[(11*sin(2*t-.09),-44+8*cos(t),11+8*sin(t*2-1)) for t in a])
    s.track('Specs','position',[(0,.029*sin(2*t-1.04),0) for t in a])
    for k,side in SIDES:
        phases=(f+(0 if k<0 else STEP))%(STEP*2)
        for name,angles in zip(('Thigh','Knee','Boot'),zip(*(solve(p) for p in phases))):
            rot(name+side,[(x,0,0) for x in angles])
        rot('Arm'+side,[(6+49*cos(pi*p/STEP+.39),0,k*(14+6*cos(pi*p/STEP+.54))) for p in phases])
        rot('Elbow'+side,[(-80+12*cos(pi*p/STEP),0,0) for p in phases])
        rot('Iris'+side,[(-6,8+4*sin(t*.19)-k*3.7,0) for t in a])
        rot('Brow'+side,[(0,0,k*(5.5+2*sin(t))) for t in a])
        s.track('Lid'+side,'scale',[(.005,)*3]*s.frames)
