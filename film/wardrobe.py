"""Knitted collars, embroidery and tailored wool for the two postal puppets."""
from math import cos, sin, pi, sqrt
import numpy as np
from scipy.interpolate import PchipInterpolator
from marionette import ribbon

# Profile rows give height, half-width, depth and offset from the spine.
COAT = [(-3.1,1.33,.81,0),(-2.48,1.38,.84,0),(-1.92,1.39,.84,0),
        (-1.56,1.35,.79,0),(-1.22,1.22,.696,0),(-.98,.93,.59,0),
        (-.85,.58,.46,0),(-.82,.26,.21,0),(-.81,0,0,0)]
tailor = PchipInterpolator(np.array(COAT)[:,0],np.array(COAT)[:,1:3])


def front(x,y):
    w,d = tailor(y)
    return d*sqrt(max(0,1-(x/w)**2))


def dressed(s, mat, path, r, h=0, **kw):
    s.curve('Torso',mat,[(x,y,front(x,y)+h) for x,y in path],r,**kw)


def panel(s, mat, rows, lift=.028, side=1):
    """Join narrow, round-edged rows over the curved front of the jacket."""
    result=[]
    for y,left,right in rows:
        x = (right+left)/2+(right-left)/2*np.sin(np.arange(36)*pi/18)
        z = [front(a,y)+lift+.019*cos(i*pi/18) for i,a in enumerate(x)]
        result.append(np.column_stack([x*side,x*0+y,z])[::side])
    s.mesh['Torso',mat].append(np.array(result))


def scarf(s):
    s.group('Scarf','Torso')
    for mat,color in [('WYarn','#c45117'),('WHank','#ed7726'),('WLoop','#de6019')]:
        s.material(mat,color,texture=.68,tile=.42)
    # The ends go behind the wraps, each finished with a row of raised ribs.
    for side in (-1,1):
        for j in range(7):
            a = (j-3)*.046
            s.curve('Scarf','WYarn' if j%2 else 'WLoop',
                    [(side*.08+a,-1.32,.72),(side*.23+a,-1.54,.83),
                     (side*.30+a,-1.86,.89),(side*.27+a,-2.43+.15*side,.86)],
                    [.055,.054,.049,.04],8,23)
    # The snug inner wrap sits behind the crossover.
    t = np.linspace(-pi,pi,101)
    for j in range(5):
        path=np.stack([.86*np.sin(t),-.863-.069*j-.047*np.cos(t)**3,
                       (.632+.037*j)*np.cos(t)],-1)
        s.mesh['Scarf','WYarn' if j%2 else 'WLoop'].append(ribbon(path,np.full(len(t),.069),10))
    # Two continuous loops, dipping low below the chin. Lay interlocked rows
    # of actual yarn around their fronts to catch glancing light in the turns.
    for lap in (-1,1):
        def loop(t, row=0, relief=0):
            t = np.asarray(t)
            y = -1.01-.295*np.maximum(np.cos(t),0)**3+lap*.215*np.sin(t)+row
            d = .755+lap*.076+relief
            return np.stack([(1.005+relief)*np.sin(t),y,d*np.cos(t)+.033],-1)
        t = np.linspace(-pi,pi,121)
        s.mesh['Scarf','WYarn'].append(ribbon(loop(t),np.full(len(t),.157),21))
        for j in range(-2,3):
            y=j*.063
            r=sqrt(.157**2-y*y)
            for strand in (-1,1):
                t = np.linspace(-1.85,1.85,529)
                phase = 2*pi*44*(t-t[0])/(t[-1]-t[0])+j*.22
                pts=loop(t+.009*np.sin(phase)*strand,
                         y+.015*np.cos(phase)*strand,
                         r+.002+.013*np.sin(phase)*strand)
                mat = ['WLoop','WHank','WYarn'][(j+strand+lap)%3]
                s.mesh['Scarf',mat].append(ribbon(pts,np.full(len(t),.021),6))


def uniform(s):
    s.material('WTrim','#252946',texture=.5)
    s.material('WSeam','#c08c4e',texture=.24)
    s.material('WGold','#e1a04b',.29,.79,.08)
    for side in (-1,1):
        profile=[(-2.36,.18,.19),(-2.06,.20,.45),(-1.84,.18,.69),(-1.67,.23,.93),
                 (-1.65,.23,.94),(-1.51,.28,.755),(-1.49,.29,.74),(-1.46,.29,.99),
                 (-1.445,.29,1.015),(-1.265,.29,.932),(-1.045,.39,.741),(-.965,.51,.601)]
        panel(s,'WTrim',profile,.047,side)
        for (a,x),(b,z) in zip([(y,r) for y,l,r in profile],[(y,r) for y,l,r in profile[1:]]):
            steps=round(np.hypot(b-a,z-x)/.055)
            for i in range(steps):
                path = [(side*(x+(z-x)*f-.043),a+(b-a)*f) for f in
                        ((i+.14)/steps,(i+.81)/steps)]
                dressed(s,'WSeam',path,.005,.061,steps=3,sides=5)
        x,y=side*.667,-1.673
        z=front(x,y)+.078
        rot=(4,side*18,0)
        s.ball('Torso','WGold',(x,y,z),(.098,.098,.047),rot,seg=28)
        ring=[(x+.082*cos(t),y+.082*sin(t)) for t in np.linspace(0,2*pi,24)]
        dressed(s,'WGold',ring,.009,.11,steps=38)
    scarf(s)


def bow(s):
    s.group('Bow','Torso')
    s.material('WRust','#b54e15',texture=.65)
    s.material('WFold','#853517',texture=.55)
    for side in (-1,1):
        # Pinched loops gather into the centre knot.
        a=np.arange(32)*pi/16
        loop=[]
        for x,w,d in [(.02,.042,.04),(.11,.066,.05),(.23,.128,.085),
                      (.309,.138,.078),(.336,.126,.046),(.34,.101,.008),(.341,.003,.003)]:
            z=.884+d*np.cos(a)-min(d*.45,.027)*np.exp(-9*np.sin(a)**2)
            y=-1.347+w*np.sin(a)+.028*side*x
            loop.append(np.column_stack([z*0+side*x,y,z])[::-side])
        s.mesh['Bow','WRust'].append(np.array(loop))
        s.curve('Bow','WFold',[(side*.05,-1.35,.898),(side*.15,-1.345,.91),
                               (side*.305,-1.33+side*.006,.943)],[.012,.014,.002])
        s.ball('Bow','WRust',(side*.169,-1.498,.852),(.083,.204,.043),
               (0,0,side*45),seg=32)
    s.ball('Bow','WRust',(0,-1.343,.929),(.088,.106,.083),seg=34)
    for x in (-.022,.018):
        s.curve('Bow','WFold',[(x,-1.43,.977),(x-.012,-1.35,1.009),
                               (x+.012,-1.26,.975)],.004,steps=11,sides=5)


def cardigan(s):
    s.material('WRib','#31422e',texture=.81)
    s.material('WEdging','#495d3b',texture=.81)
    s.material('WLeaf','#c0813d',texture=.55)
    s.material('WStem','#995529',texture=.4)
    s.material('WBone','#dfad73',texture=.17)
    s.material('WHole','#795334')
    for side in (-1,1):
        for i in range(5):
            path=[(side*(x+.046*i),y) for x,y in
                  [(.055,-2.29),(.13,-2.09),(.27,-1.78),(.42,-1.41),(.477,-1.17),(.405,-.965),(.26,-.88)]]
            dressed(s,['WRib','WEdging'][i%2],path,.043,.041,threads=3,sides=8)
        # Each spray has alternate satin-stitched leaves on bent branches.
        path=[(.766,-1.89),(.823,-1.72),(.822,-1.55),(.796,-1.38),(.844,-1.24),(.862,-1.192)]
        dressed(s,'WStem',[(side*x,y) for x,y in path],.012,.014)
        for i,(x,y) in enumerate(path[1:-1]):
            for sign in (-1,1):
                if i==3 and sign==-1: continue
                yy=y-.077*(sign==1)
                x0=x-(.022 if i==3 and sign==1 else 0)
                points=[(side*x0,yy),(side*(x+.053*sign),yy+.055),
                        (side*(x+.113*sign),yy+.108-.044*(sign==1))]
                dressed(s,'WLeaf',points,[.007,.029,.003],.021,steps=12,sides=8,threads=4)
        p=[(side*.013,-1.238),(side*.342,-1.383),(side*.403,-1.012),(side*.31,-.924),(side*.115,-.863)]
        dressed(s,'WLinen',p,[.026,.084,.079,.065,.03],.047,steps=24)
    dressed(s,'WLinen',[(0,-2.13),(0,-1.79),(0,-1.4)],.065,.006)
    s.ball('Torso','WBone',(0,-1.78,.92),(.072,.072,.023),seg=24)
    for k in (-1,1):
        s.ball('Torso','WHole',(.022*k,-1.78,.942),(.012,.012,.005),seg=12)
    bow(s)


def dress(s, arthur):
    s.material('WCoat','#171c32' if arthur else '#293b28',texture=.85)
    s.material('WNeck','#bf7547',texture=.31)
    s.material('WLinen','#efd9af',texture=.54)
    s.ball('Torso','WNeck',(0,-.934,0),(.476,.567,.447))
    s.oval('Torso','WCoat',COAT)
    for side in (-1,1):
        s.ball('Torso','WCoat',(side*1.41,-2.096,-.025),(.451,1.104,.565),
               (0,0,side*26),seg=42)
    shirt=[(-2.6,.04),(-2.15,.095),(-1.92,.197),(-1.7,.313),(-1.42,.431),
           (-1.22,.48),(-1.02,.434),(-.91,.349)]
    panel(s,'WLinen',[(y,-x,x) for y,x in shirt])
    if arthur: uniform(s)
    else: cardigan(s)
