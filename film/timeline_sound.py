"""Speech, score and two pairs of lamp cues for Same Code."""
import hashlib
from pathlib import Path
import numpy as np
from scipy import signal
import soundfile as sf

from evo_music import RATE, Chamber, MIX, score as intro_music
from stage import BUILD
from simple_sound import DRY,FIRST,STEM as PREVIOUS,CAPS as PREVIOUS_CAPS
from simple_bridge import FPS,ON
from timeline_script import STORY

SECONDS=45
WORK=BUILD/'timeline'
STEM=Path(__file__).parent/'art'/'same-code.flac'
TRACK=WORK/'mix.wav'
TAKE='take-607be36ebb4cb3af.wav'
SHA='fe8164116d13132a8643ba4e724511a2c83d7d3afbe7f6621b859b6bb327603d'
TOWN=199
LIGHTS=319
TRANSLATE=395
AGENT=497
SEARCH=598
REBUILD=775
RACE=839
BRIDGE_IN=50
FINALE=999
# Source in, out, destination, pace. Give the long explanation a little space.
EDIT=[(0,3.14,8.36,1),(3.555,5.15,11.66,1),(5.585,8.59,13.39,1),
      (8.81,13.02,16.5,1),(13.55,17.64,20.79,1),(18.12,19.8,24.99,1),
      (20.13,24.92,26.82,.89),(25.51,27.85,32.53,1),(28.24,29.56,35.08,1),
      (30.14,32.96,36.81,1),(33.60,35,39.92,1),(35.39,36.69,41.91,1)]
SPLITS={3:[(18.56,'Fire’s compiler turns that rule')],
        4:[(22.17,'In our experiment,')],
        6:[(28.19,'Of those that passed,'),(30.03,'the one with the fewest steps')]}
CAPS=PREVIOUS_CAPS[:4].copy()
for j,((a,b,t,pace),s) in enumerate(zip(EDIT,STORY,strict=True)):
    end=t+(b-a)/pace
    for at,phrase in SPLITS.get(j,[]):
        assert s.startswith(phrase+' ')
        CAPS.append((t,at,'Charon',phrase))
        s=s[len(phrase)+1:]
        t=at
    CAPS.append((t,round(end,3),'Charon',s))


def conform():
    from town_voice import pace
    f=BUILD/'narration'/TAKE
    if hashlib.sha256(f.read_bytes()).hexdigest()!=SHA: raise ValueError('Unreviewed take')
    x,hz=sf.read(f)
    assert hz==DRY
    x=signal.sosfilt(signal.butter(2,64,fs=DRY,btype='highpass',output='sos'),x)
    y=np.zeros(DRY*SECONDS)
    i=round(FIRST*DRY)
    orig,r=sf.read(PREVIOUS,frames=i)
    assert r==DRY
    y[:i]=orig
    for a,b,t,speed in EDIT:
        z=x[round(a*DRY):round(b*DRY)]
        if speed!=1: z=pace(z,speed)
        rms=z[:len(z)//480*480].reshape(-1,480).std(axis=1)
        z=.8*np.tanh(z*.175/(.8*np.percentile(rms,80)))
        z[:48]*=np.linspace(0,1,48)
        z[-104:]*=np.linspace(1,0,104)
        j=round(t*DRY)
        assert not y[j:j+len(z)].any()
        y[j:j+len(z)]=z
    sf.write(STEM,y,DRY,subtype='PCM_24')


def music(o):
    # A question, two bells, strings in triplets through the selection rounds,
    # then a breath before the rule is measured and the bells answer.
    for a,b,bass,fifth,top,n in [
        (8.25,10.5,-4,3,12,4),(10.5,13.29,-7,0,19,6),
        (13.29,16.46,0,7,16,4),(16.46,20.7,-2,10,17,8),
        (20.7,22.16,-5,2,14,3),(22.16,24.92,-5,7,19,6),
        (24.92,26.82,0,7,19,4),(26.82,28.19,-4,8,15,3),
        (28.19,30.03,-7,5,12,4),(30.03,32.29,-2,10,14,6),
        (32.29,34.96,0,7,19,6),(34.96,36.66,-5,14,24,4),
        (37.13,39.6,-7,0,19,0),(39.6,41.62,0,7,16,4),(41.62,44.92,0,7,24,0)]:
        for j,pitch in enumerate([bass,fifth,top]):
            o.celli(a+j*.046,pitch,b-a+.13,[.037,.019,.015][j],[0,-.51,.45][j])
        for i in range(n):
            step=(b-a)/n
            o.celli(a+i*step,bass+[0,7,12,7,15,12,19,12][i],min(step*.88,.36),
                    .032 if i%2==0 else .022,(-1)**i*.28,True)
    for at,p in [(8.38,24),(10.64,31),(16.47,19),(22.19,24),(24.95,31),(30.09,36),
                 (32.36,24),(37.57,31),(41.73,24),(43.31,40)]:
        o.chime(at,p,.034,.21,1.84)


def foley(o):
    for frame in [TOWN,LIGHTS,TRANSLATE,AGENT,SEARCH,REBUILD,RACE,FINALE]:
        at=frame/FPS
        o.hit(at,.082,0 if at<32 else -5)
        o.air(at-.52,.57,.016,-.36,110,540,.8)
    for t in (8.23,34.92):
        o.air(t,8.16 if t<10 else 6.53,.01,.38,140,1100,.29)
    for j in range(10):
        o.click(9.41+.14*j,631+76*j,.028,j*.1-.5)
    for t in (16.56,17.68,18.81,19.93,32.43,33.55,34.67):
        o.click(t,148,.078,-.18)
        o.click(t+.028,1076,.039,.32)
        o.air(t+.07,.32,.017,.18,190,1630,.43)
    for j in range(17): o.click(18.51+.088*j,802+42*j,.027,.3)
    for at,p in [(20.74,-.42),(21.69,-.13),(22.21,.17),(23.06,-.21),(23.95,0),
                 (24.97,-.46),(25.34,.46),(26.72,0),(28.09,.23),(30.1,0),
                 (30.68,-.45),(31.15,.45),(31.88,0)]:
        o.flit(at,p,.72)
    for j in range(3):
        t=26.49+.32*j
        o.click(t,477,.043,(j-1)*.5)
        o.chime(t,24+j*3,.026,(j-1)*.5,.96)
    for j in range(5): o.click(33.77+.128*j,973+136*j,.035,.3)
    for j in range(14):
        o.click(35.41+.093*j,1297 if j%2 else 2086,.025,.11)
    for t in (36.38,36.82,37.55): o.hit(t,.067,-7)
    for n in [LIGHTS+17,LIGHTS+32,RACE-BRIDGE_IN+ON[0]+1,RACE-BRIDGE_IN+ON[1]+1]:
        side=n in [LIGHTS+32,RACE-BRIDGE_IN+ON[1]+1]
        pan=(1 if side else -1)*.56
        pitch=24+side*7
        o.click(n/FPS,284,.072,pan)
        o.chime(n/FPS+.04,pitch,.065,pan,2.72)
        o.chime(n/FPS+.09,pitch+12,.014,pan,2.13)


def score():
    WORK.mkdir(parents=True,exist_ok=True)
    if not MIX.exists(): intro_music()
    speech,hz=sf.read(STEM)
    assert hz==DRY and len(speech)==DRY*SECONDS
    voice=signal.resample_poly(speech,2,1)
    o=Chamber()
    o.mix=o.mix[:SECONDS*RATE]
    music(o)
    foley(o)
    o.room()
    env=np.sqrt(np.mean(voice.reshape(-1,480)**2,axis=1))
    level=1-.25*np.minimum(1,np.convolve(env,np.hanning(17)/8,'same')/.115)
    o.mix*=np.interp(np.arange(len(voice))/480,np.arange(len(env)),level)[:,None]
    o.mix+=voice[:,None]*.944
    high=np.abs(o.mix)>.55
    o.mix[high]=np.sign(o.mix[high])*(.55+.17*np.tanh((abs(o.mix[high])-.55)/.17))
    before,hz=sf.read(MIX,frames=round(FIRST*RATE))
    assert hz==RATE
    blend=np.clip((np.arange(len(before))/RATE-8.18)/.109,0,1)[:,None]
    o.mix[:len(before)]=(1-blend)*before+blend*o.mix[:len(before)]
    o.mix[-47680:]*=np.linspace(1,0,47680)[:,None]
    sf.write(TRACK,o.mix,RATE,subtype='PCM_24')


if __name__=='__main__':
    import sys
    if '--conform' in sys.argv: conform()
    score()
