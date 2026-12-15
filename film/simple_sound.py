"""One rule, two lanterns. The approved opening plays until the bridge comes into view."""
import hashlib
from pathlib import Path
import numpy as np
from scipy import signal
import soundfile as sf

from evo_voice import CAPS as START_CAPS, performance
from evo_music import RATE, Chamber, MIX, score as intro_music
from simple_script import STORY
from simple_bridge import FPS, START, ON
from stage import BUILD

SECONDS=44
DRY=24000
FIRST=199/FPS
WORK=BUILD/'simple'
STEM=Path(__file__).parent/'art'/'two-lights.flac'
TRACK=WORK/'mix.wav'
TAKES=[('take-f7207a6edd12c55e.wav','36265a1a56511d60577a1b7f08d95ddb662a0708320008a1ae28a8675c19005a'),
       ('take-998e68da647a80b9.wav','ddccb6c995286151733c8bfc90298c01796ffb93a08bd5932c5e325bcd3f7b21')]
# Source, in, out, destination. Keep the original pause before the lights come on.
EDIT=[(0,.132,2.03,8.30),(0,2.36,4.99,10.32),(0,5.43,9.78,13.05),
      (0,10.02,15.08,17.41),(0,15.65,17.71,22.47),(1,0,2.02,24.56),
      (1,2.22,5.83,26.67),(1,6.32,8.46,30.42),(1,8.97,11.72,32.68),
      (1,12.20,13.54,35.54),(1,14.13,15.57,37.18),(1,16.07,19.93,39.)]
first,lights=STORY[0].split('. ',1)
TEXT=[first+'.',lights]+STORY[1:]
LINES=[(at,round(at+b-a,3),'Charon',text) for (_,a,b,at),text in zip(EDIT,TEXT,strict=True)]
PARTS={2:(15.17,'Fire’s compiler translates our code'),
       3:(19.04,'While we kept using Fire,'),6:(28.48,'The one that used the fewest steps'),
       11:(41.09,'Fire double-checks the result.')}
CAPS=START_CAPS[:4].copy()
for i,(start,stop,role,line) in enumerate(LINES):
    if i in PARTS:
        end,s=PARTS[i]
        assert line.startswith(s+' ')
        CAPS.extend([(start,end,role,s),(end,stop,role,line[len(s)+1:])])
    else:
        CAPS.append((start,stop,role,line))


def conform():
    source=[]
    for name,sha in TAKES:
        f=BUILD/'narration'/name
        if hashlib.sha256(f.read_bytes()).hexdigest()!=sha: raise ValueError('Unreviewed take')
        x,hz=sf.read(f)
        assert hz==DRY
        source.append(signal.sosfilt(signal.butter(2,64,fs=DRY,btype='highpass',output='sos'),x))
    y=np.zeros(DRY*SECONDS)
    i=round(FIRST*DRY)
    y[:i]=performance()[:i]
    for k,a,b,t in EDIT:
        z=source[k][round(a*DRY):round(b*DRY)]
        rms=z[:len(z)//480*480].reshape(-1,480).std(axis=1)
        z=.8*np.tanh(z*.175/(.8*np.percentile(rms,80)))
        z[:48]*=np.linspace(0,1,48)
        z[-104:]*=np.linspace(1,0,104)
        j=round(t*DRY)
        assert not y[j:j+len(z)].any()
        y[j:j+len(z)]=z
    sf.write(STEM,y,DRY,subtype='PCM_24')


def strings(o):
    for a,d,pitches in [
        (8.22,2.25,[-4,3,12]),(10.28,2.98,[-7,0,19]),(13,4.46,[-2,10,17]),
        (17.37,2.07,[0,7,15]),(19.18,3.4,[-5,2,14]),(22.41,2.22,[0,7,19]),
        (24.52,2.26,[-4,8,15]),(26.62,1.96,[-7,5,12]),(28.47,1.83,[-2,10,14]),
        (30.23,2.59,[0,7,19]),(32.63,2.94,[-5,14,24]),
        (37,2.14,[0,7,16]),(39,2.12,[-5,14,19]),(41.04,2.9,[0,7,16])]:
        for j,n in enumerate(pitches):
            o.celli(a+j*.043,n,d,[.037,.019,.015][j],[0,-.51,.45][j])
    for a,b,n,bass in [(8.29,13.04,8,-4),(13.04,17.41,8,-2),(17.41,22.47,10,0),
                       (22.47,26.67,10,0),(26.67,30.26,10,-7),(30.26,35.1,9,0),(37.,41.04,8,0)]:
        step=(b-a)/n
        for i in range(n):
            o.celli(a+i*step,bass+[0,7,12,7,15,12,19,12][i%8],min(step*.91,.34),
                    .033 if i%2==0 else .022,(-1)**i*.25,True)
    for a,p in [(8.35,24),(10.42,31),(13.07,19),(19.2,24),(22.47,31),(28.61,36),
                (30.28,24),(34.69,31),(39.08,31),(41.08,24),(42.56,40)]:
        o.chime(a,p,.035,.21,1.86)


def effects(o):
    for at in (8.3,13.04,17.39,19.1,22.47,26.67,28.49,30.26,34.48,37.02,41.08):
        o.hit(at,.087,0 if at<30 else -5)
        o.air(at-.55,.61,.016,-.36,110,540,.8)
    for at in (8.27,30.27):
        o.air(at,4.82 if at<10 else 10.62,.009,.38,140,1100,.29)
    for at in (13.15,14.27,15.40,16.52):
        o.click(at,148,.079,-.18)
        o.click(at+.028,1076,.039,.32)
        o.air(at+.07,.32,.017,.18,190,1630,.43)
    for j in range(17):
        o.click(15.33+.084*j,802+42*j,.025,.3)
    for t,p in [(17.64,-.36),(18.63,0),(19.67,.18),(20.7,-.18),(21.55,0),
                (22.41,-.5),(22.65,0),(22.92,.5),(23.86,.05),(25.04,-.37),
                (26.76,.22),(28.47,0),(29.21,-.42),(29.34,.44)]:
        o.flit(t,p,.72)
    for i in range(3):
        t=24.81+.31*i
        o.click(t,477,.043,(i-1)*.5)
        o.chime(t,24+i*3,.025,(i-1)*.5,.97)
    for i in range(12):
        o.click(33.97+i*.048,2071-103*i,.03,.47-i*.085)
    for t in (35.66,36.36):
        o.hit(t,.078,-7)
        o.click(t,230,.048,-.17)
    for j,at in enumerate(ON):
        t=(START+at+1)/FPS
        pan=(-1 if not j else 1)*.56
        pitch=24+j*7
        o.click(t,284,.072,pan)
        o.chime(t+.04,pitch,.068,pan,2.72)
        o.chime(t+.09,pitch+12,.014,pan,2.13)
    o.click(39.91,588,.042,.22)


def score():
    WORK.mkdir(parents=True,exist_ok=True)
    if not MIX.exists(): intro_music()
    speech,hz=sf.read(STEM)
    assert hz==DRY and len(speech)==DRY*SECONDS
    voice=signal.resample_poly(speech,2,1)
    o=Chamber()
    o.mix=o.mix[:SECONDS*RATE]
    strings(o)
    effects(o)
    o.room()
    env=np.sqrt(np.mean(voice.reshape(-1,480)**2,axis=1))
    level=1-.25*np.minimum(1,np.convolve(env,np.hanning(17)/8,'same')/.115)
    o.mix*=np.interp(np.arange(len(voice))/480,np.arange(len(env)),level)[:,None]
    o.mix+=voice[:,None]*.944
    high=np.abs(o.mix)>.55
    o.mix[high]=np.sign(o.mix[high])*(.55+.17*np.tanh((abs(o.mix[high])-.55)/.17))
    # Join during the pause between the title and the first shot of town.
    before,hz=sf.read(MIX,frames=round(FIRST*RATE))
    assert hz==RATE
    blend=np.clip((np.arange(len(before))/RATE-8.18)/.109,0,1)[:,None]
    o.mix[:len(before)]=(1-blend)*before+blend*o.mix[:len(before)]
    o.mix[-44800:]*=np.linspace(1,0,44800)[:,None]
    sf.write(TRACK,o.mix,RATE,subtype='PCM_24')


if __name__=='__main__':
    import sys
    if '--conform' in sys.argv: conform()
    score()
