"""Winter rounds, a loose bicycle bell and a door made of oak. All cues are in seconds."""
from math import pi, sqrt

import numpy as np
from scipy import signal
import soundfile as sf
from late_voice import performance, FPS, SECONDS, HITS, CUT
from stage import BUILD

RATE=48000
MIX=BUILD/'narration'/'late.wav'
TAU=2*pi
D=146.83238


def time(d):
    return np.arange(round(d*RATE))/RATE


def filterband(x,a,b):
    return signal.sosfilt(signal.butter(2,(a,b),btype='band',fs=RATE,output='sos'),x)


def arc(t,rise,release):
    return np.sin(.25*TAU*np.clip(t/rise,0,1))**2*np.sin(
        .25*TAU*np.clip((t[-1]-t)/release,0,1))**2


class Stage:
    def __init__(self):
        self.rng=np.random.default_rng(74911)
        self.mix=np.zeros((RATE*SECONDS,2))

    def noise(self,t,lo,hi):
        v=filterband(self.rng.standard_normal(len(t)),lo,hi)
        return v/max(1e-9,v.std())

    def lay(self,s,x,volume,pan=0):
        i=round(s*RATE)
        n=min(len(x),len(self.mix)-i)
        if n<=0: return
        self.mix[i:i+n,0]+=x[:n]*(volume*sqrt(1-pan))
        self.mix[i:i+n,1]+=x[:n]*(volume*sqrt(1+pan))

    def air(self,s,d,level):
        t=time(d)
        for p in [-.84,.84]:
            a=self.noise(t,97,300)+.22*self.noise(t,500,1230)+.09*self.noise(t,1800,5300)
            a*=.66+.25*np.cos(2.11*t+p)+.17*np.cos(3.1*t+p*1.7)
            self.lay(s,arc(t,min(d*.4,.3),.24)*a,level,p)

    def glass(self,s,pitch,level,d,pan=0,metal=False):
        """Inharmonic partials with a soft felt attack. The bicycle has a split fundamental."""
        t=time(d)
        x=np.zeros_like(t)
        for h,a in [(1,1),(2.002,.39),(3.018,.14),(4.043,.075),(6.097,.045)]:
            if metal: h=1+(h-1)*1.638
            q=t*TAU*h*pitch
            env=np.exp(-t*(1.3 if metal else .91)*np.sqrt(h))
            x+=env*a*(np.sin(q)+.55*np.sin(q+TAU*(3.3 if metal else .63)*t*h))
        x+=.091*self.noise(t,433,4530)*np.exp(-t*136)
        if metal: x*=1+.2*np.cos(TAU*14*t)
        self.lay(s,arc(t,.0014 if metal else .006,.27)*x,level,pan)

    def bow(self,s,pitch,level,d,pan=0,attack=.32,release=.37,bend=0):
        t=time(d)
        vibrato=self.rng.uniform(4.58,5.36)
        drift=1+.0019*np.sin(t*vibrato*TAU)+bend*(t/d)**2
        fundamental=np.cumsum(drift)*pitch*TAU/RATE
        x=np.zeros_like(t)
        for n,strength in enumerate((1,.51,.19,.106,.081,.065,.021),1):
            x+=strength*np.sin(fundamental*n+self.rng.uniform(0,TAU))*(1+.11*np.sin(t*n*3.23))
        x+=.037*self.noise(t,450,2200)
        self.lay(s,x*arc(t,attack,release),level,pan)

    def tick(self,s,f,level,pan):
        t=time(.106)
        x=(self.noise(t,1546,7667)*.5+np.sin(t*TAU*f))*np.exp(-t*343)
        x+=np.sin(t*TAU*f*.454)*np.exp(-t*87)*.49
        self.lay(s,arc(t,.00017,.014)*x,level,pan)

    def wood(self,s,f,level,pan,door=False):
        t=time(.39 if door else .18)
        x=self.noise(t,520,5570)*np.exp(-t*217)*.36
        x+=self.noise(t,125,1128)*np.exp(-t*80)*.41
        for h,a,k in [(1,.89,20),(1.653,.64,31),(2.71,.42,47),(4.87,.17,65),(8.25,.101,81)]:
            x+=a*np.sin(t*TAU*f*h+.19)*np.exp(-t*k*(1 if door else 1.71))
        x*=arc(t,.00073,.047)
        self.lay(s,x,level,pan)
        if door:
            for dt,gain in [(.017,.21),(.041,.17),(.086,.088),(.104,.05)]:
                self.lay(s+dt,x,gain*level,self.rng.uniform(-.74,.66))
            self.tick(s+.035,1444,.036,pan+.22)
            self.tick(s+.106,1354,.023,pan+.22)

    def rustle(self,s,d,level,pan):
        t=time(d)
        x=self.noise(t,151,1003)*.5+self.noise(t,1778,7904)*.51
        x*=.54+.24*np.sin(t*TAU*22)+.22*np.sin(t*TAU*54)+.16*np.sin(t*TAU*116)
        self.lay(s,x*arc(t,.31*d,.52*d),level,pan)
        for i in range(round(31*d)):
            v=time(.043)
            n=self.noise(v,930,6578)*np.exp(-v*116)
            self.lay(s+d*self.rng.uniform(.26,.78),n,level*.56,pan)

    def morning(self):
        self.air(0,5.66,.015)
        self.bow(.01,D/2,.043,5.53,-.2,.28,1.08)
        self.bow(.06,D*1.5,.014,5.31,.55,1.4,1.5)
        self.glass(.023,D*2,.042,4.6,-.3)
        self.glass(.97,D*6,.046,3.7,.31,True)
        self.glass(1.053,D*6.021,.021,3.4,.28,True)
        self.glass(3.72,D*1.189,.033,3.46,-.13)
        # The last click is alone in the road.
        for i in range(64):
            u=1-(1-i/64)**.51
            self.tick(1+3.94*u,2650+163*(i%3),.028*(1-.44*u),.49-.42*u)
        self.tick(4.94,2276,.053,.14)

    def sorting(self):
        self.air(5.39,6.22,.009)
        for j in range(98):
            s=5.34+self.rng.uniform(0,4.63)
            x=self.rng.uniform(-.92,.92)
            d=self.rng.uniform(.08,.31)
            self.rustle(s,d,self.rng.uniform(.006,.018),x)
            if j%4==0:
                self.wood(s+d*.68,self.rng.uniform(245,460),.034,x)
        for s,p,x in [(5.44,0,-.5),(7.08,7,.21),(8.47,12,.45),(9.72,5,-.11)]:
            self.glass(s,D*2**(p/12),.037,2.18,x)
            self.wood(s,179,.071,x)
        self.bow(5.43,D/2,.039,6.4,.16,.62,.55)
        self.bow(7.05,D*.75,.023,4.26,-.42,1.9,.2)
        self.rustle(10.07,.47,.044,.26)
        self.wood(10.33,146,.082,.1)
        self.glass(10.37,D*4,.028,2.67,.37)

    def urgency(self):
        self.air(11.5,7.5,.009)
        # Solve for the instant that the minute hand lands on each division.
        for j in range(10,-1,-1):
            v=1-max(0,j*.363-.01)*24/97
            t=(sqrt(.16+2.4*v)-.4)/1.2
            s=(276+31*t)/FPS
            self.tick(s,2380+480*(j%2),.104,.23*(-1)**j)
            self.wood(s,390+90*(j%2),.046,-.21)
        for j in range(14):
            frame=3+7*j
            s=(308+frame+(52 if frame>=48 else 0))/FPS
            p=(-1)**j*.24
            self.wood(s,self.rng.uniform(81,105),.103,p)
            self.rustle(s-.073,.216,.032,p)
        t=12.96
        j=0
        while t<18.96:
            self.tick(t,3024-644*(j%2),.075,.42*(-1)**j)
            t+=.326-.028*(t-12.96)
            j+=1
        for s,p in [(11.39,-12),(13.44,-16),(15.25,-14),(17.06,-13)]:
            for delta,x,v in [(0,.17,.058),(7,-.42,.021),(12,.52,.022)]:
                self.bow(s,D*2**((p+delta)/12),v,19-s if s>17 else 2.49,x,.51,.12 if s>17 else .42)
        for j,p in enumerate([0,7,12,7,0,7,15,7,3,10,15,10,3,10,19,10,5,12,17,12,5,12,20,12,7,14,19,14,7,14,22,26]):
            s=11.52+j*.231
            self.glass(s,D*2**(p/12),.024 if j%4 else .042,min(1.6,19-s),.37*np.sin(j))
        self.bow(14.83,D*3,.019,2.17,.26,1.74,.29,.34)
        self.bow(16.64,D*1.5,.024,2.36,-.25,2.2,.071,.063)
        self.mix[round(18.962*RATE):19*RATE]*=np.linspace(1,0,19*RATE-round(18.962*RATE))[:,None]
        self.mix[19*RATE:]=0

    def door(self):
        self.air(19.04,3.07,.009)
        self.rustle(20.34,.39,.019,-.39)
        self.rustle(21.58,.67,.047,.28)
        self.rustle(21.76,.4,.032,-.21)
        self.wood(21.812,285,.05,.12)
        self.rustle(22.514,.266,.047,.05)
        self.rustle(22.71,.235,.041,-.16)
        self.bow(21.77,D/2,.039,2.52,-.1,2.41,.085,-.036)
        self.bow(22.64,D*3,.017,1.64,.32,1.59,.049,.057)
        self.bow(23.11,D*3.18,.012,1.17,-.36,1.12,.063,-.004)
        t=time(2.26)
        self.lay(24.25,np.sin(TAU*(44*t-1.65*t*t+1.86*(1-np.exp(-t*14))))*
                 arc(t,.012,.7)*np.exp(-1.56*t),.184)
        self.air(24.24,1.79,.006)
        for i,n in enumerate(HITS):
            self.wood(n/FPS,[104,109,101][i],[.287,.243,.33][i],.115,True)

    def release(self):
        self.air(31.25,6.42,.006)
        for s,p,x in [(31.22,0,-.52),(32.51,7,-.14),(33.61,12,.29),(34.98,16,.4),
                      (35.77,19,.16),(37.23,12,-.39),(38.53,19,.36)]:
            self.glass(s,D*2**(p/12),.043 if s<35.78 else .029,4.55,x)
        for pitch,s in [(D/2,31.19),(D*1.5,31.51),(D*2,32.24),(D*2.52,33.68)]:
            self.bow(s,pitch,.026,36.39-s,-.3,1.44,.79)
        for p,v,x in [(-24,.047,.0),(-12,.045,.22),(0,.022,-.33),(4,.019,-.54),(7,.023,.54),(12,.018,.28)]:
            self.bow(35.72,D*2**(p/12),v,4.26,x,.31,1.01)
        self.glass(35.8,6*D,.029,3.94,.16,True)

    def speech(self):
        x=signal.resample_poly(performance(),2,1)
        a,b=round(28*RATE),round(CUT/FPS*RATE)
        dad=filterband(x[a:b],84,4160)
        x[a:b]=0
        self.lay(0,x,.98)
        self.lay(a/RATE,dad,1.01,.053)
        for ms,level,p in [(12,.14,-.58),(26,.096,.48),(42,.058,-.43),(81,.026,.16)]:
            self.lay((a+48*ms)/RATE,dad,level,p)
        self.mix[b-144:b]*=np.linspace(1,0,144)[:,None]
        self.mix[b:round(31.16*RATE)]=0

    def render(self):
        self.morning()
        self.sorting()
        self.urgency()
        self.door()
        self.release()
        self.speech()
        self.mix[-19200:]*=np.linspace(1,0,19200)[:,None]
        x=self.mix*1.08
        y=np.abs(x)
        idx=y>.60
        x[idx]=np.sign(x[idx])*(.60+.194*np.tanh((y[idx]-.6)/.194))
        MIX.parent.mkdir(exist_ok=True,parents=True)
        sf.write(MIX,x*.87,RATE,subtype='PCM_24')
        print(MIX, 'peak',np.max(np.abs(x))*.87, 'rms', np.std(x)*.87)


if __name__=='__main__':
    Stage().render()
