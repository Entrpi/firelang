"""Add the measured local workloads after the proposal in part two."""
from hashlib import sha256
from pathlib import Path
import numpy as np
from scipy import signal
import soundfile as sf

import climbs_sound as earlier
from evo_music import Chamber,RATE
from stage import BUILD
from tool_race_script import LINES

WORK=BUILD/'bench-cut'
FPS=24
HZ=24000
SECONDS=71
STEM=Path(__file__).parent/'art'/'climbs-tools.flac'
TRACK=WORK/'mix.wav'
SHA='3d03c50152b787abb96e985227a2200c9e12eb6159a4deb6078ba2c1e8ba0b47'
# In, out, and master start. The first 21 captions come from the original reply.
EDIT=[(0,2.85,43.50),(3.27,6.08,46.55),(6.69,10.15,49.60),(10.73,13.83,53.31),
      (14.46,18.06,56.62),(18.33,21.56,60.42),(22.06,24.39,63.90),(24.94,28.11,66.60)]
CAPS=earlier.CAPS[1]+[(at,round(at+b-a,3),'Charon',phrase)
                       for (a,b,at),phrase in zip(EDIT,LINES,strict=True)]
assert all(a[0]<a[1]<=b[0] for a,b in zip(CAPS,CAPS[1:])) and CAPS[-1][1]<SECONDS


def conform():
    f=BUILD/'narration'/'take-5bd0c3c6c1687f3f.wav'
    assert sha256(f.read_bytes()).hexdigest()==SHA
    x,hz=sf.read(f)
    assert hz==HZ
    x=signal.sosfilt(signal.butter(2,64,fs=HZ,btype='highpass',output='sos'),x)
    prev,r=sf.read(earlier.STEMS[1])
    assert r==HZ
    y=np.zeros(HZ*SECONDS)
    y[:len(prev)]=prev
    for a,b,at in EDIT:
        z=x[round(a*HZ):round(b*HZ)]
        rms=z[:len(z)//480*480].reshape(-1,480).std(axis=1)
        z=.8*np.tanh(z*.175/(.8*np.percentile(rms,80)))
        z[:30]*=np.linspace(0,1,30)
        z[-104:]*=np.linspace(1,0,104)
        j=round(at*HZ)
        assert not y[j:j+len(z)].any()
        y[j:j+len(z)]=z
    sf.write(STEM,y,HZ,subtype='PCM_24')


def room_stream(o,offset):
    # Keep the original air and room response independent of the new note count.
    # Offsets count draws in the original chamber's seeded random stream.
    o.rng=np.random.default_rng(190621)
    o.rng.bit_generator.advance(offset)


def coda(o):
    cues=[(43.23,-7,5,12,4),(45.73,-5,2,14,1),(46.53,-4,3,12,5),
          (49.58,-2,10,17,9),(53.27,0,7,19,6),(56.55,-5,2,14,8),
          (60.36,-2,10,17,7),(63.84,0,7,16,0),(66.42,-4,3,12,5),
          (69.45,0,7,16,0),(71,)]
    for (t,bass,third,high,n),stop in zip(cues,cues[1:]):
        d=stop[0]-t
        for j,note in enumerate((bass,third,high)):
            o.celli(t+j*.042,note,d+.18,[.037,.02,.014][j],[0,.43,-.49][j])
        for j in range(n):
            o.celli(t+j*d/n,bass+[0,7,12,15,19,12,7,12,19][j],min(.33,d/n*.86),
                    .029,(-1)**j*.27,True)
    room_stream(o,32084469)
    o.air(42.99,.5,.014,-.23,130,580,.75)
    o.hit(43.38,.08,-5)
    o.chime(43.38,19,.033,.17,1.95)
    for t,n,p in [(46.53,-4,15),(49.58,-2,17),(53.27,0,31),(56.55,-5,26),
                  (60.36,-2,26),(63.84,0,36),(66.42,-4,24),(69.49,0,31)]:
        o.hit(t,.115 if t==53.27 else .072,n)
        o.air(t-.39,.5,.014,-.23,130,580,.75)
        o.chime(t,p,.033,.17,1.95)
    # A falling five-note motif for the first run. Its rising answer is the retest.
    for start,notes in [(46.73,(27,24,22,19,15)),(53.51,(19,22,24,26,31))]:
        for j,n in enumerate(notes):
            t=start+.335*j
            o.click(t,361+n*14,.048,-.14)
            o.click(t+.031,1320,.024,.12)
            o.chime(t+.06,n,.022,.17,1.17)
    for j in range(3):
        t=49.84+j*1.03
        for i in range(5):
            o.click(t+.068*i,690+170*i,.023,.14*(-1)**j)
        o.click(t+.41,204,.044,-.14)
    # The utility timing drops from eighty to eight. A fresh phrase introduces code.
    for j in range(17):
        o.click(58.22+1.55*j/17,910+j*59,.021,-.28+.56*j/17)
    o.click(58.21,194,.061,-.29)
    o.click(59.83,362,.065,.29)
    o.chime(59.85,38,.029,.29,1.15)
    for i in range(27):
        t=60.71+i*.093+o.rng.uniform(-.029,.029)
        o.click(t,183+i*307%103,.036,.18*(-1)**i)
        o.click(t+.024,1120+i*911%647,.013,.18*(-1)**i)
    o.click(63.54,164,.074,.25)
    o.chime(64.85,31,.027,.17,1.36)
    o.flit(66.91,.31,.67)
    o.flit(67.78,-.25,.67)
    o.flit(68.66,.31,.49)
    room_stream(o,35033151)


def mix():
    WORK.mkdir(exist_ok=True,parents=True)
    speech,r=sf.read(STEM)
    assert r==HZ and len(speech)==HZ*SECONDS
    voice=signal.resample_poly(speech,2,1)
    o=Chamber()
    o.mix=o.mix[:len(voice)]
    earlier.song(o)
    earlier.effects(o)
    coda(o)
    o.room()
    env=np.sqrt(np.mean(voice.reshape(-1,480)**2,axis=1))
    level=1-.25*np.minimum(1,np.convolve(env,np.hanning(17)/8,'same')/.115)
    o.mix*=np.interp(np.arange(len(voice))/480,np.arange(len(env)),level)[:,None]
    o.mix+=voice[:,None]*.944
    high=np.abs(o.mix)>.55
    o.mix[high]=np.sign(o.mix[high])*(.55+.17*np.tanh((abs(o.mix[high])-.55)/.17))
    length=round(.83*RATE)
    o.mix[-length:]*=np.linspace(1,0,length)[:,None]
    sf.write(TRACK,o.mix,RATE,subtype='PCM_24')


if __name__=='__main__':
    import sys
    if '--conform' in sys.argv: conform()
    mix()
