"""The brass chrysalis. A three-note call passes from felt hammers to bowed strings."""
from math import pi, sqrt

import numpy as np
from scipy import signal
import soundfile as sf

from stage import BUILD
from evo_voice import LINES, SECONDS, RATE as DRY_RATE, performance

MIX=BUILD/'narration'/'evolution.wav'
RATE=48000
TAU=2*pi


def grid(d):
    return np.arange(round(RATE*d))/RATE


def fade(t,a,r):
    def up(x):
        return np.sin(pi*.5*np.clip(x,0,1))**2
    return up(t/a)*up((t[-1]-t)/r)


def band(x,a,b):
    return signal.sosfilt(signal.butter(2,(a,b),fs=RATE,btype='band',output='sos'),x)


def note(n):
    return 73.416192*2**(n/12)


class Chamber:
    def __init__(self):
        self.rng=np.random.default_rng(190621)
        self.mix=np.zeros((RATE*SECONDS,2))

    def play(self,s,x,level,pan=0):
        i=round(s*RATE)
        n=min(len(x),len(self.mix)-i)
        if n>0:
            self.mix[i:i+n,0]+=x[:n]*(sqrt(1-pan)*level)
            self.mix[i:i+n,1]+=x[:n]*(sqrt(1+pan)*level)

    def noise(self,t,lo,hi):
        x=band(self.rng.standard_normal(len(t)),lo,hi)
        return x/max(x.std(),1.e-8)

    def celli(self,s,n,d,level,pan,short=False,bend=0):
        """String slip, bridge partials and a little noise from the horsehair."""
        t=grid(d)
        f=note(n)
        attack=min(d*.21,.023 if short else .33)
        env=fade(t,attack,d*(.46 if short else .31))
        if short: env*=.42+.74*np.exp(-t*8)
        for j in (0,1):
            offset=self.rng.uniform(0,TAU)
            shape=np.sin(TAU*self.rng.uniform(4.53,5.18)*t+offset)
            motion=.0037*shape*(1-np.exp(-t*3))+.0009*np.sin(t*6.7+offset)
            motion+=bend*(t/d)**2+.013*np.exp(-t*50)
            phase=TAU*f*np.cumsum(1+motion+.00165*(2*j-1))/RATE
            x=np.zeros_like(t)
            for k in range(1,11):
                gain=(1+.46*np.exp(-((f*k-285)/70)**2))/(1+.014*k**2)
                detune=1+.000024*k*k
                x+=gain/k*np.sin(phase*detune*k+offset*k+self.rng.uniform(-.76,.76))
            grit=self.noise(t,510,3700)
            x+=grit*(.040+.29*np.exp(-t*41))
            x*=(.9+.09*np.sin(7*t+offset)+.034*shape)
            self.play(s+j*.006,x*env,level*.62,pan+.16*(1-2*j))

    def chime(self,s,n,level=.031,pan=.2,d=2.4):
        t=grid(d)
        x=np.zeros_like(t)
        for k,g in [(1,1),(1.0019,.51),(2.003,.41),(3.014,.16),(4.33,.063),(6.11,.041)]:
            x+=g*np.sin(TAU*t*note(n)*k)*np.exp(-t*sqrt(k)*1.69)
        x+=self.noise(t,540,4100)*.27*np.exp(-t*201)
        self.play(s,fade(t,.002,.27)*x,level,pan)

    def hit(self,s,level,n=-5,pan=0):
        t=grid(1.9)
        f=note(n)
        # The membrane slackens as the drum decays.
        a=TAU*(t*f+1.91*(1-np.exp(-39*t)))
        x=np.sin(a)+.54*np.sin(1.96*a)*np.exp(-t*5)+.23*np.sin(2.91*a)*np.exp(-t*11)
        x+=self.noise(t,62,199)*.49*np.exp(-t*7)+self.noise(t,830,3240)*.49*np.exp(-t*79)
        self.play(s,x*fade(t,.0014,.21)*np.exp(-3.7*t),level,pan)

    def click(self,s,pitch,level,pan):
        t=grid(.184)
        x=.66*self.noise(t,1840,9510)*np.exp(-t*390)
        for k,g in [(1,1),(1.88,.57),(2.92,.31),(4.91,.16)]:
            x+=g*np.sin(TAU*t*pitch*k)*np.exp(-t*(27+20*k))
        self.play(s,x*fade(t,.00026,.037),level,pan)

    def air(self,s,d,level,pan=0,low=160,high=1800,attack=.79):
        t=grid(d)
        x=self.noise(t,low,high)
        x*=fade(t,d*attack,d*(1-attack))
        self.play(s,x,level,pan)

    def flit(self,s,pan,volume=1):
        """One silk downstroke, the coiled return spring and the weaker upstroke."""
        for off,d,g,side in [(.0,.28,1,1),(.21,.19,.46,-1)]:
            t=grid(d)
            x=.8*self.noise(t,160,478)+.33*self.noise(t,1391,5160)
            x+=.39*np.sin(TAU*(159*t-206*t*t))
            x*=fade(t,.32*d,.68*d)*(.78+.22*np.sin(207*t+.2*np.sin(809*t)))
            self.play(s+off,x,.044*volume*g,pan+.14*side)
        for k in range(6):
            self.click(s+.095+k*.013,2150-130*k,.019*volume/(1+.2*k),pan)

    def room(self):
        # The same little hall surrounds both strings and clockwork. Keep speech dry.
        source=self.mix.mean(axis=1)
        t=grid(1.54)
        for c in (0,1):
            ir=self.noise(t,128,5300)*np.exp(-5.82*t)*fade(t,.076,.35)
            ir/=np.sqrt(ir@ir)
            for delay,g in [(.022,.47),(.037,-.33),(.053,.26),(.079,.21)]:
                ir[round(RATE*(delay+self.rng.uniform(-.003,.003)))]+=g
            self.mix[:,c]+=.19*signal.fftconvolve(source,ir)[:len(source)]


def strings(o):
    # An open fifth under the first question. The minor third waits for the title.
    for s,bass,top,d,l in [
          (0,0,19,3.81,.037),(4.56,-5,15,4.11,.042),(8.23,-4,12,3.85,.036),
          (11.96,-7,17,4.17,.037),(15.64,-2,14,3.34,.039),(19.53,0,15,3.27,.048),
          (22.32,-4,12,2.33,.033),(24.22,-2,14,2.12,.033),(26.07,0,19,1.97,.044),
          (28.71,0,15,4.64,.036),(32.98,-4,12,3.32,.034),(35.94,-2,14,4.93,.038),
          (40.62,-7,17,3.57,.041),(44.22,-4,15,2.52,.047),(46.25,-2,14,2.39,.039),
          (48.84,0,19,2.26,.044),(53.91,-4,12,3.94,.028),(57.59,-7,17,3.88,.032),
          (61.15,-4,12,2.76,.039),(63.58,-2,14,3.04,.047),
          (66.61,0,19,3.36,.054),(69.51,-5,14,1.89,.032),(71.04,0,24,3.92,.049)]:
        o.celli(s,bass,d,l,-.03)
        o.celli(s+.07,top,d*.95,l*.44,-.51)
        o.celli(s+.18,bass+12,d*.89,l*.56,.53)
    # The same motif acquires a faster pulse at each selection.
    for a,b,bars,theme,level in [
        (4.61,8.29,1,[0,7,12,7,3,7,14,7],.030),
        (8.32,11.98,1,[-4,3,8,3,0,3,12,3],.035),
        (12,16.5,1,[-7,0,5,0,-7,0,12,0,-2,5,10,5],.041),
        (16.5,19.31,1,[-2,5,10,5,7,12,14,15],.033),
        (22.37,26.08,1,[-4,3,8,3,-2,5,10,5],.032),
        (28.77,33.05,2,[0,7,12,3,7,15],.038),
        (33.05,35.97,1,[-4,3,8,0,3,12,3,8,15],.036),
        (36.01,40.65,3,[-2,5,10,2,5,14],.041),
        (40.68,44.05,2,[-7,0,5,0,5,12],.044),
        (44.3,46.31,2,[-4,3,8,12],.044),
        (46.32,48.69,2,[-2,5,10,14,17,21],.039),
        (61.19,63.67,2,[-4,3,8,12,15],.040),
        (63.67,66.45,2,[-2,5,10,14,17,22],.047)]:
        dt=(b-a)/(bars*len(theme))
        for i,n in enumerate(theme*bars):
            j=i%len(theme)
            accent=1.24 if j==0 else (.72 if j%2 else .91)
            o.celli(a+i*dt,n,min(dt*.98,.348),accent*level,.24*(-1)**i,True)
    for a,notes in [(0,[24,31,38]),(4.61,[24,31,39]),(19.68,[24,31,39]),
                    (28.77,[12,19,27]),(44.3,[15,22,31]),(66.7,[24,31,39])]:
        for j,n in enumerate(notes):
            o.chime(a+[0,.57,1.48][j],n,[.035,.026,.024][j],[-.31,.43,-.11][j])
    for at,n,d in [(36.12,22,4.6),(40.62,24,3.48),(44.3,27,2.23),
                   (46.31,29,2.3),(57.67,24,3.5),(61.19,15,2.66),(63.67,17,2.93),
                   (66.7,19,3.14),(69.58,14,1.74),(71.09,12,3.78)]:
        o.celli(at,n,d,.017,.37,bend=-.004)


def effects(o):
    for at,l,n in [(0,.111,0),(2.44,.067,-7),(4.61,.12,-5),(8.32,.07,-4),
                   (19.67,.135,0),(26.1,.092,0),(28.77,.088,0),(36.01,.063,-2),
                   (40.68,.083,-7),(44.3,.118,-4),(48.9,.143,0),
                   (61.19,.073,-4),(63.67,.083,-2),(66.7,.145,0),(71.08,.103,0)]:
        o.hit(at,l,n)
    for at in (4.6,19.66,26.1,28.77,44.29,48.9,61.19,66.7,71.08):
        o.air(at-.89,.94,.029,-.32,91,395,.90)
        o.air(at-.47,.54,.013,.48,520,3910,.78)
    for at,p,g in [(.03,0,1.1),(.84,-.59,.72),(1.03,.59,.72),(1.94,.02,.63),
                   (2.37,-.68,.79),(2.51,.68,.73),(3.27,0,1),(4.49,0,.69),
                   (19.66,0,1.24),(20.64,.24,1.06),(21.64,-.24,.88),
                   (66.7,0,1.3),(67.7,.29,1.1),(68.7,-.2,1),(69.58,0,.74)]:
        o.flit(at,p,g)
    for j in range(12):
        at=8.3+(3+7*j)/24
        p=.17*(-1)**j
        o.click(at,123,.068,p)
        o.air(at-.028,.18,.026,p,410,3051,.25)
    o.air(8.23,3.87,.010,-.58,131,506,.47)
    for j in range(4):
        t=12+j*1.125
        o.hit(t,.066,-7,.14)
        o.click(t,161,.104,-.23)
        o.click(t+.044,1942,.074,.14)
        if j==3: break
        o.air(t+.15,.51,.021,.33,597,3540,.28)
        for k in range(16):
            o.click(t+.185+k*.035,1264+95*(k%3),.012,-.25+.029*k)
    for at in (24.8,25.675):
        o.air(at-.31,.39,.024,-.31,832,4907,.68)
        o.click(at,176,.122,-.31)
        o.click(at+.016,937,.056,-.34)
    for at,n,d,g in [(16.12,34,1.61,.013),(26.34,34,1.31,.018),(36.29,74,3.84,.013),
                     (44.34,21,1.05,.017),(48.94,9,.59,.021),(61.57,12,1.68,.035)]:
        for k in range(n):
            f=k/n
            v=1-(1-f)**1.57 if n==12 else f
            pitch=(2900-2048*f) if n==12 else (942+1441*f)
            o.click(at+v*d,pitch,g,f-.5)
    for first in (28.98,40.85,46.32):
        for j in range(3):
            p=(j-1)*.65
            t=first+j*(.64 if first>44 else .85)
            o.flit(t,p,.64)
            o.chime(t+.12,[19,24,31][j],.023,p)
    for at,p,n in [(33.55,-.47,196),(34.4,.47,161),(35.52,0,241)]:
        o.air(at-.26,.34,.019,p,490,2950,.68)
        o.click(at,n,.084,p)
    o.chime(48.9,36,.049,-.22,1.88)
    o.chime(69.58,31,.029,.36)
    o.chime(71.08,24,.036,-.36)
    o.chime(73.67,36,.026,.25,1.33)


def street(o):
    # Pull the strings away and let the keys take over the ostinato.
    for k in range(5):
        o.click(51.63+k*.52,1422 if k%2 else 896,.031,(-1)**k*.31)
    for start,d,n in [(54.16,.76,11),(55.11,.61,9),(55.92,.81,13),(56.87,.41,6)]:
        for i in range(n):
            p=o.rng.uniform(-.3,.3)
            at=start+d*i/n+o.rng.uniform(-.014,.014)
            f=o.rng.uniform(160,269)
            o.click(at,f,.032,p)
            o.click(at+.023,7.7*f,.013,p)
    o.click(57.42,141,.081,.32)
    o.air(57.39,.4,.016,-.51,170,3502,.33)
    # Air over snow, the strike of a switch, and a matching pair of glass bells.
    for first,d in [(57.43,3.84),(63.61,3.27)]:
        for pan in (-.7,.7):
            o.air(first,d,.010,pan,92,374,.33)
            o.air(first+.19,d-.3,.003,pan,1401,3894,.64)
    for at,pitch,p in [(58.25,24,-.48),(58.92,31,.48)]:
        o.air(at-.104,.24,.017,p,380,3210,.39)
        o.click(at,196,.094,p)
        o.click(at+.018,1184,.036,p)
        o.chime(at,pitch,.061,p,2.77)
        o.chime(at+.066,pitch+12,.014,p,1.78)
        o.celli(at,pitch-12,2.19,.019,p)
        # Same two voices already ringing on the cut back to the street.
        o.chime(63.52,pitch,.036,p,2.85)
        o.chime(64.18,pitch+12,.015,p,2.11)
    o.click(63.39,237,.092,.12)


def score():
    o=Chamber()
    strings(o)
    effects(o)
    street(o)
    o.room()
    voice=signal.resample_poly(performance(),RATE,DRY_RATE)
    # Duck the chamber as speech rises. Keep transient attacks above the bed.
    t=np.arange(len(voice))/RATE
    envelope=np.sqrt(np.mean(voice.reshape(-1,480)**2,axis=1))
    gain=1-.24*np.minimum(1,np.convolve(envelope,np.hanning(17)/8,'same')/.115)
    o.mix*=np.interp(t,np.arange(len(gain))*.01,gain)[:,None]
    o.mix+=voice[:,None]*.944
    o.mix[:480]*=np.linspace(0,1,480)[:,None]
    o.mix[-43200:]*=np.linspace(1,0,43200)[:,None]
    peak=np.abs(o.mix)>.55
    o.mix[peak]=np.sign(o.mix[peak])*(.55+.17*np.tanh((abs(o.mix[peak])-.55)/.17))
    MIX.parent.mkdir(exist_ok=True,parents=True)
    sf.write(MIX,o.mix,RATE,subtype='PCM_24')


def check():
    mix,hz=sf.read(MIX)
    assert mix.shape==(SECONDS*RATE,2) and hz==RATE
    filt=signal.butter(3,(350,3600),fs=DRY_RATE,btype='bandpass',output='sos')
    dry=signal.sosfilt(filt,performance())
    actual=signal.sosfilt(filt,signal.resample_poly(mix.mean(axis=1),DRY_RATE,RATE))
    scores=[]
    for a,b,_,line in LINES:
        i,j=round(a*DRY_RATE),round(b*DRY_RATE)
        r=np.corrcoef(dry[i:j],actual[i:j])[0,1]
        if not r>.8: raise ValueError(f'Check sync for {line}')
        scores.append(r)
    print(len(scores),'voice cues verified, minimum correlation',round(min(scores),3))


if __name__=='__main__':
    score()
    check()
