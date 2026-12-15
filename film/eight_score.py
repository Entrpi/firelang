"""The freewheel returns as a typewriter. Two trips, one fewer tick."""
import numpy as np
from scipy import signal
import soundfile as sf

from late_score import Stage, D, RATE, BUILD
from eight_voice import performance, SECONDS

MIX=BUILD/'narration'/'agents.wav'
ROAD=(39.86,41.53)
BRIDGE=(45.52,47.16)
DELETE=44.58


def score():
    s=Stage()
    s.morning()
    s.sorting()
    s.urgency()
    s.door()
    s.speech()
    s.mix=s.mix[:31*RATE]
    s.mix=np.pad(s.mix,((0,RATE*(SECONDS-31)),(0,0)))
    dry=signal.resample_poly(performance()[31*24000:],2,1)
    s.lay(31,dry,.97)
    s.air(31.2,11.85,.006)
    for start,hz,secs,pan in [(31.22,D/2,5.57,-.21),(31.44,D,6.68,.3),
                             (34.05,D*1.5,3.52,-.36),(36.27,D*.75,6.51,.27),
                             (37.27,D/2,6.02,-.09),(39.67,D*1.19,3.34,-.29)]:
        s.bow(start,hz,.028,secs,pan,.52,.61)
    for k,s0 in enumerate([31.28,32.51,34.1,35.92,37.46,38.43]):
        s.glass(s0,D*2**([7,12,3,0,7,8][k]/12),.029,2.4,-.4+.14*k)
    for j in range(31):
        s.tick(31.29+.056*j,2113+201*np.cos(j),.043,.019*j-.3)
    for j in range(19):
        s.tick(34.11+.056*j,1813+189*np.sin(j),.042,.028*j-.39)
    s.wood(37.58,185,.081,.21)
    for name,trip in [('road',ROAD),('bridge',BRIDGE)]:
        ticks=11 if name=='road' else 10
        for i in range(ticks):
            u=(i+1)/ticks
            t=(1-u)*trip[0]+u*trip[1]
            p=.86*(u-.5)
            s.tick(t,1743+431*(i%2),.092,p)
            s.wood(t,291+37*(i%2),.038,-p)
        s.air(trip[0],trip[1]-trip[0]+.93,.008)
    s.wood(41.54,96,.156,.11,True)
    s.bow(41.54,D/2,.052,1.41,.18,.02,.36,-.16)
    s.wood(DELETE,118,.172,-.09)
    s.tick(DELETE+.018,2341,.143,.13)
    s.rustle(DELETE,.29,.024,.46)
    s.air(45.39,9.66,.005)
    for n in range(5):
        s.bow(45.34+.42*n,D*2**([-12,0,7,12,16][n]/12),.047/(1+.51*n),6.28-.42*n,.22*(-1)**n,.582,.82)
    for t,freq,pan,level in [(45.55,D,-.31,.034),(46.42,1.5*D,0,.032),
                             (47.17,2*D,.39,.052),(48.42,2.52*D,.24,.029),
                             (49.57,D*3,-.29,.032),(50.67,D*2,-.3,.026),
                             (51.62,D,-.43,.031),(53.6,D*1.5,.46,.034)]:
        s.glass(t,freq,level,2.99,pan)
    # At 7:59 the pitch of the girl's bicycle bell returns.
    s.glass(47.17,6*D,.036,3.81,.3,True)
    s.bow(50.99,D*.75,.037,4.38,.23,1.2,.88)
    s.bow(51.14,D,.032,4.57,-.38,1.97,.54)
    s.rustle(52.84,.74,.023,.17)
    s.wood(53.69,217,.061,.37)
    close=Stage()
    close.release()
    final=close.mix[round(34.6*RATE):]
    final[:RATE//2]*=np.linspace(0,1,RATE//2)[:,None]
    s.mix[-len(final):]+=final
    s.mix[-19200:]*=np.linspace(1,0,19200)[:,None]
    x=s.mix*1.08
    hit=np.abs(x)>.60
    x[hit]=np.sign(x[hit])*(.60+.194*np.tanh((np.abs(x[hit])-.6)/.194))
    MIX.parent.mkdir(parents=True,exist_ok=True)
    sf.write(MIX,.87*x,RATE,subtype='PCM_24')


if __name__=='__main__':
    score()
