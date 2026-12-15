"""Two stop-motion performances. The head, eyes, jaws and costumes are independent joints."""
import argparse
import numpy as np
from marionette import Stage

def palette(s):
    s.material('Clay','#d99668',.79,texture=.25)
    s.material('Rouge','#d77855',.78,texture=.32)
    s.material('Ear','#a45038',.86,texture=.26)
    s.material('Fold','#ab6748',.87,texture=.24)
    s.material('Bone','#ffe7c4',.6)
    s.material('Bead','#170f13',.17,clearcoat=.4)
    s.material('Spark','#ffeddb',.24,emissive='#fff1d6',emissive_strength=.72)
    s.material('Copper','#b78140',.28,.84)
    s.material('Bronze','#603821',.36,.65)
    s.material('White','#dfd1b7',.84,texture=.67)
    s.material('Ash','#958578',.83,texture=.68)
    s.material('Grey','#736458',.84,texture=.7)
    s.material('Light','#f6e5c8',.85,texture=.48)
    s.material('Lip','#984431',.86,texture=.15)
    s.material('Mouth','#35101b',.9)
    s.material('Tongue','#c26b5f',.76,texture=.27)
    s.material('Wool','#24324a',.87,texture=.88)
    s.material('Peak','#2b2425',.36,texture=.14)
    s.material('Braid','#a03620',.8,texture=.54)


def face(s, arthur):
    def clay(x,y,z,a):
        # Cheekbones, bridge of the nose, sockets and nasolabial hollows.
        def bump(cx,cy,w,h):
            return np.exp(-((abs(x)-cx)/w)**2-((y-cy)/h)**2)
        relief = (.09*bump(.54,-.19,.24,.235) - .067*bump(.35,.145,.24,.20)
                  +.065*bump(0,.04,.11,.34) + .045*bump(0,-.47,.38,.2))
        return x,y,z+relief*np.maximum(np.cos(a),0)

    s.oval('Head','Clay',[(-1.07,.01,.01,.20),(-1,.35,.41,.17),(-.83,.62,.61,.09),
        (-.58,.835,.76,.035),(-.29,.967,.855,0),(.01,1,.887,0),(.4,.983,.88,-.02),
        (.73,.901,.81,-.04),(.98,.64,.59,-.04),(1.13,.31,.30,0),(1.16,.01,.01,0)],
        152,103,clay)
    for side in (-1,1):
        k=side
        s.ball('Head','Clay',(1.018*k,-.099,0),(.267,.31,.165),(0,0,-18*k))
        s.ball('Head','Ear',(1.076*k,-.09,.105),(.161,.20,.079),(0,0,-17*k))
        s.ball('Head','Rouge',(1.023*k,-.13,.156),(.1,.115,.052))
        s.curve('Head','Clay',[(1.15*k,-.15,.158),(1.18*k,-.025,.157),
                 (1.11*k,.054,.154),(1.045*k,.011,.16)],[.009,.029,.033,.007])
        for j in range(2):
            s.curve('Head','Fold',[(k*.53,.08,.76),(k*.622,.08+j*.045,.69),
                     (k*.687,.10+j*.088,.627)],[.002,.007,.001])
        if not arthur:
            s.curve('Head','Fold',[(k*.26,-.28,.855),(k*.381,-.48,.797),
                     (k*.414,-.70,.675)],[.002,.009,.001])
    for i in range(2):
        y=.50+.081*i
        s.curve('Head','Fold',[(-.33,y+.04,.788-i*.033),(-.14,y,.853-i*.021),
                (.12,y-.018,.853-i*.021),(.34,y+.021,.788-i*.033)],[.001,.007,.007,.001])
    nose=(.266,.235,.275) if arthur else (.206,.203,.239)
    s.ball('Head','Rouge',(0,-.207,.989),nose,seg=72)
    s.group('Jaw','Head',(0,-.5,.33))
    s.ball('Jaw','Clay',(0,-.295,.115),(.392,.291,.216))
    if not arthur: lips(s)
    for k in (-1,1): eye(s,k,arthur)
    s.group('Specs','Head')
    wire='Copper' if arthur else 'Bronze'
    for k in (-1,1):
        a=np.linspace(0,2*np.pi,26)
        rim=np.stack([k*.426+.222*np.cos(a),-.136+.174*np.sin(a),
                      1.026-.044*np.cos(a)*k],axis=1)
        s.curve('Specs',wire,rim,.0134,12,81)
        s.ball('Specs',wire,(k*.665,-.136,.98),(.052,.029,.03))
        s.curve('Specs',wire,[(k*.676,-.136,.98),(k*.77,-.092,.878),
                     (k*.976,.071,.324),(k*1.03,.104,-.024)],.0118)
    s.curve('Specs',wire,[(-.212,-.10,1.068),(-.094,.029,1.158),(0,.038,1.162),
                          (.094,.029,1.158),(.212,-.10,1.068)],.016,12,35)


def eye(s,k,arthur):
    suffix='L' if k<0 else 'R'
    pivot=s.group('Eye'+suffix,'Head',(.352*k,.166,.778))
    s.group('Open'+suffix,pivot)
    s.ball('Open'+suffix,'Bone',(0,0,0),(.175,.152,.139))
    iris=s.group('Iris'+suffix,'Open'+suffix)
    s.ball(iris,'Bead',(0,0,.09),(.113,.12,.099))
    s.ball(iris,'Spark',(-.039,.047,.169),(.014,.014,.011),seg=16)
    s.ball(iris,'Spark',(.027,.024,.183),(.006,.006,.004),seg=16)
    lid=s.group('Lid'+suffix,pivot)
    a=np.linspace(-1,1,11)
    s.curve(lid,'Bronze',np.stack([.179*a,-.012+.04*a*a,.198-.11*a*a],axis=1),
            .011,8,21)
    brow=s.group('Brow'+suffix,'Head',(.364*k,.371,.819))
    if arthur:
        b=[(-.274,-.059,.056),(-.12,-.028,.063),(.06,.035,.021),(.203,.023,-.033),(.324,-.053,-.105)]
        rad=[.006,.082,.091,.062,.001]
    else:
        b=[(-.246,-.02,.064),(-.14,-.024,.066),(.015,.031,.034),(.172,.039,-.018),(.274,-.028,-.089)]
        rad=[.005,.045,.054,.039,.001]
    s.curve(brow,'White' if arthur else 'Grey',[(x*k,y,z) for x,y,z in b],rad,16,26,12,.95)


def lips(s):
    # Components are scaled separately to retain the vermilion edge at small openings.
    s.group('Word','Head',(0,-.572,.854))
    s.ball('Word','Lip',(0,0,0),(.22,.103,.036))
    s.ball('Word','Mouth',(0,0,.014),(.211,.092,.037))
    s.ball('Word','Tongue',(0,-.05,.043),(.128,.029,.006))
    s.ball('Word','Bone',(0,.057,.043),(.158,.018,.007))


def moustache(s):
    for k in (-1,1):
        m=s.group('Whiskers'+str(k),'Head',(k*.017,-.384,.921))
        path=[(.002,.014,.01),(.13,.003,.079),(.346,-.051,.057),(.593,-.091,-.019),
              (.812,-.064,-.134),(.919,.034,-.231)]
        s.curve(m,'White',[(k*x,y,z) for x,y,z in path],[.03,.139,.205,.18,.079,.001],20,54,19,.94)
        for i in range(12):
            a=i/11
            s.curve(m,'Light' if i%3 else 'Ash',[(0,.043,.037),(.20*k,.116-.22*a,.218),
                    (.46*k,.081-.30*a,.202-.045*np.cos(a*6.28)),(.74*k,-.022-.148*a,.007),
                    ((.97-.08*a)*k,.084-.241*a,-.215)],[.001,.006,.005,.003,.0005],5,29)


def cap(s):
    s.group('Cap','Head',(0,.647,-.024))
    s.oval('Cap','Wool',[(-.12,.03,.03,0),(-.075,1.039,.947,0),(.14,1.135,1.062,.02),
        (.28,1.416,1.237,.041),(.512,1.452,1.29,.092),(.736,1.245,1.188,.127),
        (.85,.891,.869,.101),(.889,.439,.409,.1),(.91,.01,.01,.1)],120)
    s.oval('Cap','Braid',[(.037,1.174,1.086,.012),(.06,1.182,1.111,.02),
        (.161,1.282,1.18,.01),(.181,1.283,1.19,.015)],120,15)
    s.ball('Cap','Peak',(0,-.004,.828),(1.02,.067,.638),(6,0,0),seg=88)
    s.ball('Cap','Copper',(0,.366,1.367),(.237,.237,.062),seg=64)
    s.ball('Cap','Bronze',(0,.366,1.399),(.212,.212,.051),seg=56)
    a=np.linspace(0,2*np.pi,28)
    s.curve('Cap','Copper',np.stack([.2*np.cos(a),.366+.2*np.sin(a),0*a+1.43],axis=1),.015,8,55)
    for k in (-1,1):
        s.ball('Cap','Copper',(k*1.093,.086,.485),(.072,.09,.087))
        s.curve('Cap','Copper',[(0,.366,1.465),(.111*k,.443,1.455)],.01,7,4)
        s.curve('Cap','Copper',[(.111*k,.443,1.455),(.111*k,.298,1.455)],.01,7,4)
        s.curve('Cap','Copper',[(0,.298,1.463),(.115*k,.298,1.455)],.01,7,4)
    s.curve('Cap','Copper',[(-.111,.444,1.455),(0,.444,1.46),(.111,.444,1.455)],.011,7)
    for k in (-1,1):
        for i in range(3):
            s.curve('Head','White',[(k*.73,.79-i*.19,.13),(k*1.01,.47-i*.142,.24),
                (k*1.235,.34-i*.128,.15),(k*(1.41-.044*i),.455-.183*i,.06)],
                    [.073,.172,.097,.002],13,25,11,.98)
    moustache(s)


def hair(s):
    s.group('Bun','Head')
    s.ball('Bun','Grey',(0,.668,-.299),(1.194,.881,1.013))
    s.ball('Bun','Ash',(0,1.215,-.198),(.943,.708,.817))
    for k in (-1,1):
        for i in range(4):
            s.curve('Bun','Ash' if i%2==0 else 'Grey',[(k*.21,.97,-.33),
                (k*.893,.82-i*.164,-.16),(k*1.206,.61-i*.164,-.091),
                (k*1.171,.42-i*.142,.103),(k*.946,.422-i*.136,.32)],
                [.091,.32,.207,.202,.036],13,35,11,.93)
        bang=[(-.084,.783,.642),(.291,.989,.681),(.709,.756,.62),
              (1.052,.544,.415),(1.256,.585,.187),(1.412,.853,.107)]
        s.curve('Bun','Ash',[(x*k,y-.104*(k<0),z) for x,y,z in bang],
                [.088,.24,.255,.227,.13,.001],18,51,18,.97)
    # Locks wrap over the crown to the nape. Vary the comb and stacking angle.
    for j in range(11):
        a=np.linspace(-1.91,1.93,29)
        phi=-.63+.159*j
        r=np.cos(phi)
        x=r*np.sin(a)*.951
        y=1.20+r*np.cos(a)*.748-.14*(x+.2)*np.sin(j*.36)
        z=-.199+.81*np.sin(phi)+.14*x
        s.curve('Bun','Ash' if j%3 else 'Grey',np.stack([x,y,z],axis=1),
                .136*(.72+.28*np.cos(a))*np.sin(np.linspace(.005,3.133,len(a)))**.36,12,39,8,.97)
    for k in (-1,1):
        for j in range(3):
            s.curve('Bun','Grey' if j==2 else 'Ash',[(.25*k,1.27,-.62),
                (.67*k,1.08+.07*j,-.436),(.969*k,.923+.063*j,-.237+.145*j),
                (1.114*k,.737+.068*j,-.063+.112*j),(1.021*k,.462+.098*j,.314+.043*j)],
                [.05,.217,.177,.178,.141],16,37,12,.96)
    # Rolled front lock and the chignon, wound in opposite directions.
    for i,(x,y,z,w) in enumerate([(-.057,1.332,.423,.581),(-.061,.979,.772,.245)]):
        a=np.linspace(-.91,7.4,22)
        r=w*(1-.93*np.linspace(0,1,len(a)))
        path=np.stack([x+r*np.cos(a),y+r*np.sin(a)*.8,z+np.linspace(0,.23,len(a))],axis=1)
        s.curve('Bun','Ash' if i else 'Grey',path,w*np.linspace(.351,.022,len(a)),18,89,17,.97)


def set_up(arthur):
    s=Stage('arthur' if arthur else 'postmaster',40 if arthur else 22)
    palette(s)
    s.group('Torso')
    s.group('Neck','Torso',(0,-.84,0))
    s.group('Head','Neck',(0,.84,0))
    face(s,arthur)
    (cap if arthur else hair)(s)
    for i,(pos,energy,col,size) in enumerate([
        ((-3.8,3.98,4.55),550,'#ffe5bd',(3.2,3.6)),
        ((2.63,1.4,4.4),165,'#bdccff',(2,3)),
        ((3,3.19,-2.51),780,'#ffc785',(1.82,3.2)),
        ((-3.3,.54,-1.67),260,'#9bbaff',(1.42,2.5))]):
        s.group('Lamp'+str(i),position=pos,look_at=(0,0,0),
                light=dict(type='area',size=size,intensity=energy,color=col))
    s.group('Lens',position=(0,-.069,8.6),camera=dict(fov=27.7))
    s.cmd('camera_set_active',camera='Lens')
    return s


def tween(n, *points):
    frames, values = zip(*points)
    from scipy.interpolate import PchipInterpolator
    return PchipInterpolator(frames,values)(np.clip(np.arange(n),frames[0],frames[-1]))


def perform(s, arthur):
    from wardrobe import dress
    dress(s,arthur)
    n=s.frames
    pose=lambda *points:tween(n,*points)
    rot=lambda target,values:s.track(target,'rotation_euler',values)
    # Frame zero is 09.083 for the portrait and 33.458 for the counter.
    if arthur:
        body=pose((0,(0,-16,1)),(12,(0,-9,0)),(21,(0,0,0)))
        head=pose((0,(8,-31,-6)),(6,(10,-34,-5)),(15,(5,-23,1)),(21,(3,-18,3)),
                  (30,(3,-18,3)),(31,(3,-16,3)),(34,(-4,3,-2)),(36,(-2,0,-1)))
        eyes=pose((0,(5,-11)),(14,(4,-19)),(29,(4,-19)),(30,(-6,20)),(34,(3,-7)),(36,(1,0)))
        blink=np.ones(n)
        brow=pose((0,0),(7,-.021),(17,0),(30,0),(32,.074),(36,.04))
        settle=pose((0,0),(9,-.02),(16,.01),(23,0),(32,0),(34,.026),(36,-.022),(39,0))
        rot('Scarf',pose((0,(0,-3,-1)),(9,(0,-5,-3)),(17,(0,1,1)),(24,(0,0,0))))
        rot('Cap',pose((0,(0,0,0)),(14,(2,-2,1)),(23,(0,0,0)),(32,(0,0,0)),
                       (34,(2.4,-4,1.8)),(36,(-.85,1,-.6)),(39,(0,0,0))))
    else:
        body=pose((0,(0,-9,1)),(5,(0,1,-1)),(11,(0,-1,-1)),(17,(0,0,0)),(21,(2,12,-2)))
        head=pose((0,(20,-16,-5)),(1,(18,-14,-4)),(4,(-5,5,3)),(6,(0,-2,0)),
                  (9,(-3,-5,2)),(11,(-5,0,1)),(13,(5,2,-2)),(15,(3,1,-2)),
                  (17,(1,0,0)),(18,(1,1,0)),(21,(-3,34,-6)))
        eyes=pose((0,(19,-7)),(1,(-13,19)),(4,(4,-6)),(6,(-1,2)),(9,(3,6)),
                  (11,(4,1)),(14,(-4,-2)),(17,(-1,0)),(18,(-6,33)),(21,(4,10)))
        blink=np.ones(n)
        blink[2:4]=[.04,.64]
        brow=pose((0,-.037),(2,.041),(4,.099),(7,0),(10,.033),(13,-.027),
                  (16,-.019),(18,.067),(21,.085))
        settle=pose((0,-.03),(2,-.066),(4,.034),(6,-.041),(8,.013),(11,0),
                    (13,.018),(14,-.046),(16,.007),(17,0),(21,-.029))
        rot('Bun',pose((0,(0,0,0)),(4,(3,-3,-1)),(7,(0,0,0)),(14,(-1,1,1)),(17,(0,0,0)),
                       (21,(0,-6,2))))
        rot('Bow',pose((0,(0,-3,2)),(6,(0,2,-2)),(13,(0,-1,1)),(17,(0,0,0)),(21,(1,-1,-1.4))))
        # Individual two-frame visemes from the dry take, including a held rounded vowel.
        wide=[.91,.9,.83,1,1.06,.96,.56,.84,.93,.86,.9,.65,.59,.52,.49,.56,.68,.84,.94,.88,.83,.78]
        gap=[.11,.12,.43,1,.90,.32,.35,.79,.32,.47,.46,.45,.72,.89,.7,.49,.31,.12,.1,.1,.15,.21]
        s.track('Word','scale',[(w,g,.56+.4*g) for w,g in zip(wide,gap)])
        s.track('Word','position',[(0,-.555-.047*g,.833+.038*(1-w)) for w,g in zip(wide,gap)])
        rot('Jaw',[(8*g,0,0) for g in gap])
    rot('Torso',body)
    rot('Neck',head)
    s.track('Specs','position',[(0,y,0) for y in settle])
    for k,side in [(-1,'L'),(1,'R')]:
        rot('Iris'+side,[(x,y-2.65*k,0) for x,y in eyes])
        s.track('Open'+side,'scale',[(1,v,1 if v>.1 else .18) for v in blink])
        s.track('Lid'+side,'scale',[(1,1,1) if v<.1 else (.005,.005,.005) for v in blink])
        s.track('Brow'+side,'position',[(.364*k,.371+y*(1+.29*k),.819) for y in brow])
        rot('Brow'+side,[(0,0,k*(4-125*y)) for y in brow])


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--character',choices=['arthur','postmaster'])
    p.add_argument('--proof',type=int)
    p.add_argument('--samples',type=int,default=24)
    args=p.parse_args()
    for who in ([args.character] if args.character else ['arthur','postmaster']):
        actor=set_up(who=='arthur')
        perform(actor,who=='arthur')
        actor.shoot(args.proof,args.samples)
