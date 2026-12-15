"""The clock and the three knocks share the same wooden resonator."""
import numpy as np
import soundfile as sf
from scipy import signal
from eleven import DRY, SECONDS, KNOCKS
from stage import BUILD

RATE=48000
AUDIO=BUILD/'eleven.wav'


def score(dry=DRY, destination=AUDIO):
    voice,sr=sf.read(dry)
    assert sr*2==RATE and len(voice)==sr*SECONDS
    rng=np.random.default_rng(1137)
    t=np.arange(RATE*SECONDS)/RATE
    room=np.zeros((len(t),2))

    def put(start,sound,pan=0):
        i=round(start*RATE)
        n=min(len(sound),len(t)-i)
        room[i:i+n]+=sound[:n,None]*np.sqrt([1-pan,1+pan])

    def tone(hz,secs,fade,decay,beats=.0):
        x=t[:round(secs*RATE)]
        envelope=(1-np.exp(-x/fade))*np.exp(-x/decay)*np.clip((secs-x)*5,0,1)
        return envelope*np.sin(2*np.pi*hz*x+beats*np.sin(2*np.pi*.36*x))

    def noise(secs,lo,hi):
        filt=signal.butter(2,(lo,hi),fs=RATE,btype='bandpass',output='sos')
        a=signal.sosfilt(filt,rng.normal(size=round(secs*RATE)))
        return a/np.std(a)

    # Wind around the towers and gently beating, bowed fifths.
    for p in (-.78,.78):
        put(0,noise(SECONDS,220,1300)*(.005+.003*np.sin(t*.8+p)),p)
    for i,hz in enumerate((55,55.31,82.41,110.17,164.81,219.7)):
        put(0,.024*tone(hz,43,1.2,64,.4)*(1+.36*np.sin(t*.55+i))[:43*RATE],.58*(-1)**i)
    for start,key in [(0,220),(4.9,164.81),(9,110),(12.8,220),(18,246.94),
                      (24,233.08),(29.95,146.83),(35,110),(47.15,220),(49.8,329.63)]:
        for n,r in enumerate((.5,1,2.006,2.71,4.12)):
            put(start,.047*tone(key*r,7,.008+(.04 if n==0 else 0),2.3/(1+n*.23))/(1+n*.5),.25*(-1)**n)
    # Accelerating escapement while the map searches, then silence.
    for start in [*np.arange(4.99,8.9,.363),*np.arange(18,24,.25),*np.arange(27.75,31,.125)]:
        put(start,.049*tone(670,.16,.001,.014)+.022*tone(1710,.16,.001,.024),.28*np.sin(start*12))
    for start in (12.31,25.88,27.28,35.16,38.44):
        x=t[:round(.62*RATE)]
        put(start,noise(.62,1950,6400)*.018*np.sin(x*np.pi/.62)**2*(.6+.4*np.sin(x*78)),.38)
    # A rising reverse bell draws the viewer toward the door.
    put(36,.06*tone(440,6.7,.012,2.15)[::-1],-.2)
    room*=np.interp(t,[0,.3,37,42.58,42.75,47,48,54,55],[0,1,1,.75,0,0,1,1,0])[:,None]
    for i,start in enumerate(KNOCKS):
        knock=sum(tone(freq,1.45,.00065,life)*gain for freq,life,gain in
                  [(84,.14,.36),(188,.066,.28),(297,.047,.18),(536,.08,.11)])
        knock+=.105*noise(1.45,250,2400)*np.exp(-t[:len(knock)]/.019)
        put(start,knock*(.8,.65,1)[i],(-.37,-.18,.1)[i])
    # Short early reflections, then a longer diffuse room tail. The voice stays centered.
    voice=signal.resample_poly(voice,2,1)
    for ch in range(2):
        x=t[:RATE*2]
        impulse=rng.normal(size=len(x))*np.exp(-x*3.45)*np.minimum(x*40,1)
        impulse*=.19/np.linalg.norm(impulse)
        impulse[int((.061+.018*ch)*RATE)]=.108
        room[:,ch]+=signal.fftconvolve(room[:,ch]+.65*voice,impulse)[:len(t)]
    mix=.89*np.tanh(.87*room+1.22*voice[:,None])
    mix*=np.minimum(1,(SECONDS-t)*1.7)[:,None]
    sf.write(destination,mix,RATE,subtype='PCM_24')


if __name__=='__main__':
    score()
