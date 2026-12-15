"""Paper, gears, and two statements of the same melody."""
import numpy as np
import soundfile as sf
from scipy import signal

from stage import BUILD
from compiler_voice import performance, SECONDS, FPS
from late_score import D, RATE, Stage

MIX=BUILD/'narration'/'compiler.wav'


def score():
    s=Stage()
    s.mix=np.zeros((SECONDS*RATE,2))
    s.air(0,3.72,.008)
    s.air(10.65,6.7,.009)
    s.air(30.82,2.91,.008)
    s.air(40.49,4.48,.006)
    # A suspended phrase resolves on the second crossing.
    for start,pitch,d in [(0,-12,4.9),(3.62,-17,4.37),(7.12,-14,4.55),
                          (10.61,-12,4.44),(14.07,-9,3.63),(17.23,-14,4.34),
                          (20.45,-12,4.31),(24,-10,4.18),(27.47,-17,4.15),
                          (30.66,-12,4.06),(33.54,-9,4.79),(37.73,-10,3.51),
                          (40.49,-12,4.5)]:
        for h,gain,pan in [(0,.034,-.09),(7,.016,.37),(12,.016,-.49)]:
            s.bow(start,D*2**((pitch+h)/12),gain,d,pan,.59,.71)
    for i,(start,notes) in enumerate([(0,[12,19,14]),(3.68,[0,7,12]),(7.06,[2,9,17]),
                  (10.72,[0,7,15]),(14.11,[3,10,15]),(17.24,[10,17,22]),
                  (20.35,[12,19,12]),(24.09,[2,9,14]),(27.71,[7,14,22]),
                  (30.86,[0,7,16]),(33.56,[3,10,19]),(37.86,[5,14,17]),
                  (40.59,[0,12,19])]):
        for j,offset in enumerate([0,1.13,1.72]):
            s.glass(start+offset,D*2**(notes[j]/12),[.033,.021,.017][j],2.27,
                    .36*(-1)**(i+j))
    # 27 animation frames per revolution. The punch lands before the paper feeds.
    for start,end in [(3.68,10.74),(27.71,30.87)]:
        for strike in np.arange(start,end,27/FPS):
            s.wood(strike,133,.088,.16)
            s.tick(strike+.047,2050,.059,-.13)
            s.tick(strike+.12,1927,.047,.1)
            if strike+.91>end: continue
            s.rustle(strike+.13,.74,.026,-.27)
            s.wood(strike+.44,243,.039,.21)
            for j in range(16):
                s.tick(strike+.20+j*.041,1368+93*(j%3),.022,-.23+j*.034)
    for j in [3,10,17,24]:
        t=(258+j)/FPS
        s.wood(t,102,.091,.21*(-1)**j)
        s.rustle(t-.051,.19,.019,.17)
    for at,d in [(12.66,1.62),(30.85,1.13)]:
        s.bow(at,D*1.5,.026,d,-.24,d*.8,.15,.18)
        s.glass(at+d,D*3,.032,1.95,.33,True)
    for n,start,dur in [(17,14.31,1.35),(4,31.72,.74),(17,37.67,.42),(12,39.16,.54)]:
        for i in range(n):
            s.tick(start+dur*i/n,1634+i*66,.053 if n<10 else .033,-.5+i/n)
    for a,b,pan in [(21.37,22.28,.4),(22.53,23.55,-.4),(25.12,26.31,.41)]:
        s.bow(a,D*3,.015,b-a,-pan,.26,.23,-.11 if pan<0 else .11)
        s.wood(b,240,.084,pan)
        s.glass(b,D*(4 if pan<0 else 3),.018,1.7,pan)
    for j in range(44):
        s.rustle(33.48+s.rng.uniform(0,1.78),s.rng.uniform(.11,.23),.015,s.rng.uniform(-.8,.8))
    for i in [12,33]:
        t=(round(35.52*FPS)+i)/FPS
        s.rustle(t-.31,.39,.036,-.32)
        s.wood(t,179,.098,-.34)
        s.tick(t+.009,1244,.055,-.34)
    s.glass(39.62,D*3,.027,2.34,.26,True)
    s.bow(40.61,D*1.26,.024,4.36,.49,.33,1.5)
    s.glass(42.26,D*4,.035,2.71,-.09,True)
    s.lay(0,signal.resample_poly(performance(),2,1),.947)
    x=s.mix
    x[:1200]*=np.linspace(0,1,1200)[:,None]
    x[-43000:]*=np.linspace(1,0,43000)[:,None]
    hit=abs(x)>.56
    x[hit]=np.sign(x[hit])*(.56+.164*np.tanh((abs(x[hit])-.56)/.164))
    MIX.parent.mkdir(exist_ok=True,parents=True)
    sf.write(MIX,x,RATE,subtype='PCM_24')


if __name__=='__main__':
    score()
