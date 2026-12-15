"""A sorting office built around the two performers, in head-radius units."""
import random
import numpy as np

from marionette import Stage


class Office:
    def __init__(self, stage: Stage):
        self.s = stage
        self.n = 0
        self.rng = random.Random(844)
        self.s.group('Office')
        for name,col,r,m,t in [
            ('Walnut','#4a271a',.59,0,.44), ('Burl','#76402a',.48,0,.4),
            ('Lacquer','#673520',.305,0,.19), ('Brass','#e0a455',.28,.8,.15),
            ('Aged','#af7134',.4,.64,.24), ('Ink','#19171a',.36,0,.12),
            ('Time','#1a2626',.59,0,.16), ('Deep','#251813',.73,0,.38),
            ('Paint','#254245',.69,0,.71), ('Emerald','#193539',.57,0,.31),
            ('Parcel','#b88049',.78,0,.52), ('Twine','#e9b778',.7,0,.57),
            ('Letters','#9f8567',.91,0,.25), ('Gum','#c89c64',.72,0,.51),
            ('Cream','#ffe2ad',.78,0,.54), ('Ivory','#dee2cf',.72,0,.49),
            ('Wax','#9e261d',.34,0,.17), ('Ecru','#806c60',.9,0,.14)]:
            stage.material('PO'+name,col,r,m,t)
        for name,col,v in [('Mist','#7a8da9',.48),('Glass','#aa7052',.62),
                           ('Haze','#cb8456',1.1),('Evening','#74513e',.59),
                           ('Air','#515e7a',.52),('Fog','#343e57',.58),
                           ('Dusk','#41383a',.65)]:
            stage.material('PO'+name,'#160f0a',.77,emissive=col,emissive_strength=v)

    def box(self, mat, pos, dims, radius=.014, rot=(0,0,0), group='Office'):
        self.n += 1
        shape=dict(type='box',size=dims)
        if radius:
            shape.update(radius=min(radius,min(dims)*.45),segments=2)
        self.s.group('Fitting'+str(self.n),group,pos,rot,material='PO'+mat,shape=shape)

    def ball(self, mat, pos, size, group='Office', rot=(0,0,0), seg=24):
        self.s.ball(group,'PO'+mat,pos,size,rot,seg=seg)

    def lathe(self, group, mat, profile):
        self.s.oval(group,'PO'+mat,[(y,r,r,0) for y,r in profile],64,36)

    def window(self, side, door=False):
        # A cold window above a mail slot on the portrait side. Opposite it,
        # the slats are just open enough to let in the colour of the dawn.
        g=self.s.group('Window'+str(side),'Office',(3.98*side,.14,-4.37),(0,-side*17,0))
        def b(mat,pos,dims,r=.01,rot=(0,0,0)):
            self.box(mat,pos,dims,r,rot,g)
        b('Deep',(0,0,0),(2.68,7.4,.28))
        b('Walnut',(0,-.26,.133),(2.47,6.86,.17))
        tints = (('Fog','Air','Air','Mist','Mist') if door else
                 ('Evening','Glass','Haze','Haze','Glass') if side<0 else
                 ('Dusk','Evening','Glass','Glass','Glass'))
        for i,tint in enumerate(tints):
            b(tint,(0,-.45+.88*i,.219),(2.19,.884,.038),0)
        if door:
            for x,y,w in [(-.93,-.22,.56),(-.52,-.33,.48),
                                        (-.1,-.056,.62),(.49,.033,.649),(.98,-.21,.44)]:
                b('Fog',(x,y-.43,.245),(w,.86,.009),0)
                b('Fog',(x,y,.25),(w*.71,w*.71,.009),0,(0,0,45))
                b('Fog',(x+w*.26,y+.19,.245),(.06,.309,.009),0)
                b('Glass',(x-.112,y-.116,.257),(.077,.11,.009),0)
        for x in (-1.10,1.10):
            b('Burl',(x,0,.297),(.098,7.38,.15))
            b('Aged',(x,0,.378),(.014,7.38,.015),0)
        for i in (-1,0,1):
            b('Walnut',(i*.544,1.33,.285),(.052,4.49,.091))
        for i in range(6):
            b('Walnut',(0,-.89+.88*i,.28),(2.2,.065,.09))
        b('Lacquer',(0,-.965,.328),(2.39,.142,.271))
        if door:
            b('Aged',(0,-1.62,.25),(1.28,.311,.08),.035)
            b('Deep',(0,-1.62,.294),(1.076,.174,.046))
            b('Brass',(0,-1.58,.303),(1.024,.086,.02))
            b('Aged',(-.873,-1.61,.268),(.229,.64,.127),.046)
            self.ball('Brass',(-.873,-1.47,.431),(.147,)*3,g)
        else:
            for i in range(14):
                b('Burl',(0,3.41-.294*i,.464),(2.149,.034,.278),.009,(-9 if side<0 else -32,0,0))
            for i in (-1,1):
                b('Twine',(i*.786,1.38,.61),(.016,4.219,.016),.005)
            self.ball('Aged',(.786,-.792,.611),(.058,.091,.058),g)

    def pigeonholes(self):
        r=self.rng
        b=self.box
        b('Paint',(0,0,-5.24),(18,10,.44))
        b('Deep',(0,.2,-4.865),(5.82,6.69,.25))
        for i in range(8):
            y=-2.77+i*.869
            b('Walnut',(0,y,-4.18),(5.75,.116,1.26))
            b('Burl',(0,y+.03,-3.546),(5.8,.07,.076))
            b('Aged',(0,y+.044,-3.507),(5.78,.013,.01),0)
        for i in range(7):
            x=(i-3)*.94
            b('Walnut',(x,.2,-4.175),(.103,6.69,1.297))
            b('Burl',(x,.2,-3.516),(.122,6.69,.086))
        for column in (0,1,4,5):
            x=(column-2.5)*.94
            for row in range(7):
                y=-2.77+row*.869
                if row<=1:
                    b('Burl',(x,y+.433,-3.9),(.819,.705,.733),.028)
                    b('Aged',(x,y+.52,-3.51),(.413,.205,.062))
                    b('Letters',(x,y+.52,-3.474),(.322,.119,.022))
                    self.ball('Aged',(x,y+.289,-3.438),(.082,)*3)
                    continue
                b('Aged',(x,y,-3.473),(.301,.108,.052))
                b('Letters',(x,y,-3.445),(.222,.063,.01),0)
                if r.random()<.1: continue
                lean=r.choice((-1,1))
                levels=r.randint(1,4)
                for i in range(levels):
                    b(r.choice(['Letters','Ecru','Letters','Ecru']),
                      (x+r.uniform(-.05,.05),y+.08+.038*i,r.uniform(-4.19,-3.96)),
                      (.654,.033,.801),.006,(0,r.uniform(-7,7),0))
                for i in range(r.randint(3,9)):
                    h=r.uniform(.38,.563)
                    cx=x+lean*(.298-.06*i)
                    cy=y+.062+levels*.038+h/2
                    angle=-lean*r.uniform(8,17)
                    z=r.uniform(-4.17,-3.89)
                    b(r.choice(['Letters','Ecru','Letters','Ecru']),
                      (cx,cy,z),(.048,h,.763),.009,(r.uniform(-7,4),r.uniform(-4,4),angle))

    def parcel(self, i, x, y, z, w, h, d, angle, mat):
        g=self.s.group('Bundle'+str(i),'Office',(x,y+h*.5,z),(0,angle,0))
        self.box(mat,(0,0,0),(w,h,d),.029,group=g)
        self.box('Twine',(0,0,0),(.023,h+.018,d+.018),.009,group=g)
        self.box('Twine',(0,0,0),(w+.014,h+.023,.022),.009,group=g)
        self.box('Cream',(-.18*w,h*.5+.008,.24*d),(.21*w,.014,.163),.005,(0,-11,0),g)
        for k in (-1,1):
            self.s.curve(g,'POTwine',[(0,h*.5+.02,0),(k*.138,h*.5+.111,.026*k),
                         (k*.206,h*.5+.071,0),(k*.107,h*.5+.033,-.014*k),
                         (0,h*.5+.02,0),(-k*.147,h*.5+.013,.156)],.01,7,29)
        for k in (-1,1):
            self.s.curve(g,'POGum',[(k*(w/2-.014),h/2-.016,d/2),
                         (k*(w/2-h*.465),0,d/2),(k*(w/2-.014),-h/2+.016,d/2)],.007,6,6)

    def bell(self, x, y, z):
        g=self.s.group('CallBell','Office',(x,y,z))
        self.lathe(g,'Lacquer',[(0,.31),(.022,.334),(.042,.326),(.069,.308),(.107,.29),(.128,.252)])
        self.lathe(g,'Aged',[(.039,.326),(.05,.326),(.063,.319)])
        self.lathe(g,'Ink',[(.11,.265),(.137,.248),(.158,.238)])
        self.lathe(g,'Brass',[(.135,.267),(.148,.285),(.164,.268),(.201,.261),
                               (.289,.22),(.37,.133),(.386,.076),(.392,.003)])
        self.lathe(g,'Aged',[(.382,.045),(.406,.039),(.427,.03),(.502,.031)])
        self.ball('Brass',(0,.505,0),(.082,.032,.082),g)

    def quill(self, x,y,z):
        g=self.s.group('Quill','Office',(x,y,z),(0,22,0))
        self.lathe(g,'Time',[(0,.137),(.084,.149),(.196,.13),(.236,.083),
                              (.259,.082),(.296,.102),(.322,.096)])
        self.lathe(g,'Aged',[(.272,.101),(.296,.107),(.316,.103)])
        self.s.curve(g,'POGum',[(0,.223,0),(-.085,.676,0),(-.355,1.38,.051)],
                     [.027,.019,.002],7,21)
        for side in (-1,1):
            for j in range(26):
                f=j/26
                length=.149*(1-f)**.63*(1 if side==1 else .76)
                x=-.063-.267*f-.019*f*f
                y=.622+.703*f
                if j in (5,19) and side==1: continue
                self.s.curve(g,'POCream' if side>0 else 'POGum',[(x,y,0),
                    (x+side*length*.72-.025,y+length*.6,.006),
                    (x+side*length-.074,y+length*1.34,.014)],
                    [.017,.021,.001],5,7)

    def desk(self, arthur):
        y=-1.577
        self.box('Lacquer',(0,y-.139,1.982),(13,.278,1.678),.044)
        self.box('Brass',(0,y-.061,2.824),(13,.028,.019),.005)
        self.box('Walnut',(0,y-.179,2.811),(13,.106,.068))
        self.box('Emerald',(0,y+.011,1.78),(2.413,.027,.876),.013)
        # Two overlapping envelopes with real creases and wax.
        for i in range(2):
            g=self.s.group('Mail'+str(i),'Office',(-.42+.316*i,y+.041+.024*i,1.76),(0,8-23*i,0))
            self.box('Gum' if not i else 'Cream',(0,0,0),(.72,.022,.396),.007,group=g)
            self.s.curve(g,'POParcel',[(-.35,.012,-.194),(0,.012,.066),(.35,.012,-.194)],
                         .006,6,13)
            self.ball('Wax',(0,.022,.048),(.069,.015,.067),g)
        side=1 if arthur else -1
        self.bell(side*1.735,y,1.755)
        self.quill(side*2.292,y,1.524)
        for i, (x,off,w,h,d,angle) in enumerate([(2.334,0,1.156,.392,.833,-7),
                (2.466,.392,.994,.294,.774,9),(2.364,.686,.738,.348,.592,-9)]):
            self.parcel(i,-side*x,y+off,1.756,w,h,d,angle,'Parcel' if i!=1 else 'Gum')

    def set(self, arthur):
        self.pigeonholes()
        self.window(-1,arthur)
        self.window(1)
        self.desk(arthur)


def furnish(s,arthur):
    Office(s).set(arthur)
