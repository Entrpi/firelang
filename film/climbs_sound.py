"""Narration and score for the two-post Fire introduction."""
import hashlib
from pathlib import Path
import numpy as np
from scipy import signal
import soundfile as sf

from stage import BUILD
from evo_music import RATE,Chamber,MIX,score as intro_music
import timeline_sound as first
from climbs_script import HANDOFF,REPLY

WORK=BUILD/'thread'
ART=Path(__file__).parent/'art'
HZ=24000
FPS=24
DURATION=(45,44)
STEMS=[ART/f'climbs-{p}.flac' for p in ('intro','reply')]
TRACKS=[WORK/f'climbs-{p}.wav' for p in ('intro','reply')]
TAKES=[
    ('a72a69e7cfe7c9f1','9d4bedd2efc0a8b42f65e1e301c3388dcd85f6ad0a8dd5ae5b83f7b51e36e182'),
    ('ba339ca8857548a4','5bf8ca965424af442af2cdfd86fae3a1e4e6c06e3a5ad7b73ba6beabcd297b56')]
# In and out in the original recording, placement in the cut and tempo.
BRIDGE=[(0,.8,39.86,1),(1.,5.24,40.82,1.105)]
STORY=[(0,2.05,.045,1),(2.325,3.52,2.19,1),(4.19,5.71,3.49,1),
       (6.19,6.78,5.1,1),(7.2,12.07,5.84,1.08),
       (12.64,16.08,10.57,1),(16.86,19.68,14.13,1),
       (20.2,23.54,17.09,1),(23.86,25.8,20.58,1),
       (26.21,28.87,22.68,1),(29.39,31.21,25.55,1),
       (31.63,35.66,27.54,1),(36.2,39.96,31.72,1),
       (40.34,43.55,35.66,1),(44.16,46.5,39.04,1),(46.97,48.26,41.77,1)]
WORDS=[REPLY[0].split('. ')[0]+'.',REPLY[0].split('. ')[1],REPLY[1],
       'Easy.',REPLY[2].removeprefix('Easy. ')]+REPLY[3:]
SPLITS={5:(12.07,'Who can do it faster'),
        7:(18.87,'Anyone could challenge a function'),
        11:(29.68,'Then Fire would time both versions'),
        12:(32.98,'If yours wins,'),13:(36.82,'If mine wins,')}


def cues(part):
    result=first.CAPS[:-2] if part==0 else []
    edit,lines=(BRIDGE,HANDOFF) if part==0 else (STORY,WORDS)
    for i,((a,b,t,tempo),s) in enumerate(zip(edit,lines,strict=True)):
        end=round(t+(b-a)/tempo,3)
        if part==1 and i in SPLITS:
            split,phrase=SPLITS[i]
            assert s.startswith(phrase+' ')
            result.append((t,split,'Charon',phrase))
            t,s=split,s[len(phrase)+1:]
        result.append((t,end,'Charon',s))
    assert all(a[0]<a[1]<=b[0] for a,b in zip(result,result[1:]))
    assert result[-1][1]<DURATION[part]
    return result


CAPS=[cues(0),cues(1)]


def conform(part):
    from town_voice import pace
    code,digest=TAKES[part]
    path=BUILD/'narration'/f'take-{code}.wav'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    x,r=sf.read(path)
    assert r==HZ
    x=signal.sosfilt(signal.butter(2,64,fs=HZ,btype='highpass',output='sos'),x)
    y=np.zeros(HZ*DURATION[part])
    if part==0:
        n=round(39.76*HZ)
        y[:n],r=sf.read(first.STEM,frames=n)
        assert r==HZ
    for a,b,t,speed in (BRIDGE,STORY)[part]:
        z=x[round(a*HZ):round(b*HZ)]
        if speed!=1: z=pace(z,speed)
        rms=z[:len(z)//480*480].reshape(-1,480).std(axis=1)
        z=.8*np.tanh(z*.175/(.8*np.percentile(rms,80)))
        z[:30]*=np.linspace(0,1,30)
        z[-104:]*=np.linspace(1,0,104)
        j=round(t*HZ)
        assert not y[j:j+len(z)].any()
        y[j:j+len(z)]=z
    sf.write(STEMS[part],y,HZ,subtype='PCM_24')


def song(o):
    # Each successive agent inherits the same small figure, a third higher.
    harmony=[
        (0,-7,0,19,0),(2.74,0,7,16,4),(5,-4,3,12,0),(5.84,-5,2,14,9),
        (10.5,-7,5,12,6),(14,0,7,16,0),(16.98,-4,8,15,6),
        (20.48,-5,7,19,4),(22.58,-2,10,17,6),(25.43,-7,5,12,0),
        (27.45,-7,0,19,10),(31.6,0,7,19,8),(35.57,3,10,22,7),
        (38.95,-5,2,14,4),(41.55,0,7,16,0),(44,0,0,0,0)]
    for (at,a,b,c,num),other in zip(harmony,harmony[1:]):
        d=other[0]-at
        for j,pitch in enumerate([a,b,c]):
            o.celli(at+j*.04,pitch,d+.12,[.036,.019,.014][j],[0,-.48,.49][j])
        for i in range(num):
            step=d/num
            o.celli(at+i*step,a+[0,7,12,7,15,12,19,12][i%8],min(.38,step*.86),
                    .033 if i%2==0 else .019,(-1)**i*.26,True)
    for at,p in [(0,24),(2.78,31),(3.53,36),(8.94,24),(10.57,31),(14.11,24),
                 (15.88,31),(17.1,36),(22.62,24),(24.92,31),(27.51,19),
                 (30.54,31),(32.57,24),(33.15,31),(34.31,36),(35.64,27),
                 (36.19,34),(37.34,39),(39.79,26),(41.6,24),(42.8,40)]:
        o.chime(at,p,.037,.19,1.94)


def effects(o):
    for t in (.03,2.75,5,10.5,14,16.98,20.49,22.59,26.58,27.46,30.52,31.63,35.59,39.01,41.55):
        o.hit(t,.09,-5 if t>25 else 0)
        if t>1: o.air(t-.49,.57,.016,-.32,105,548,.82)
    # The metal rails open and the type comes to rest on frame 66.
    for i in range(9):
        o.click(1.49+i*.065,327+i*108,.04,(.28 if i%2 else -.28))
    o.air(2.04,.8,.032,.06,200,1750,.8)
    for t,vol in [(2.75,.105),(2.82,.041),(3.07,.022)]:
        o.click(t,207,vol,.15)
        o.click(t+.012,1390,vol*.61,.15)
    for i in range(35):
        o.click(5.97+.092*i,613+(i*317)%1300,.012,(-1)**i*.4)
    for t,side in [(10.64,-1),(11.12,1),(13.02,-1),(13.81,1),(20.61,-1),
                   (21.28,1),(22.74,-1),(23.68,1),(26.68,-1),(28.48,-1),
                   (28.97,1),(29.64,1),(30.15,1),(31.88,-1),(33.31,1),
                   (34.27,-1),(35.31,1),(36.33,-1),(37.49,1),(40.5,-1)]:
        o.flit(t,side*.36,.82)
    for i in range(15): o.click(17.59+.073*i,700+i*29,.023,.12)
    for t in (23.42,24.1,24.78,26.56,30.54,34.78,37.73,39.65):
        o.click(t,647,.067,-.17)
        o.click(t+.023,1080,.04,.14)
    o.air(26.37,.48,.023,-.3,113,620,.3)
    o.air(28.24,2.55,.013,.41,200,1170,.6)
    o.air(38.92,4.8,.008,.29,109,1402,.37)


def score(part):
    WORK.mkdir(exist_ok=True,parents=True)
    speech,r=sf.read(STEMS[part])
    assert r==HZ and len(speech)==HZ*DURATION[part]
    voice=signal.resample_poly(speech,2,1)
    o=Chamber()
    o.mix=o.mix[:len(voice)]
    if part==0:
        first.music(o)
        first.foley(o)
        o.flit(41.44,-.21,.72)
        o.chime(43.09,31,.033,.2,1.66)
    else:
        song(o)
        effects(o)
    o.room()
    env=np.sqrt(np.mean(voice.reshape(-1,480)**2,axis=1))
    level=1-.25*np.minimum(1,np.convolve(env,np.hanning(17)/8,'same')/.115)
    o.mix*=np.interp(np.arange(len(voice))/480,np.arange(len(env)),level)[:,None]
    o.mix+=voice[:,None]*.944
    high=np.abs(o.mix)>.55
    o.mix[high]=np.sign(o.mix[high])*(.55+.17*np.tanh((abs(o.mix[high])-.55)/.17))
    if part==0:
        if not MIX.exists(): intro_music()
        before,r=sf.read(MIX,frames=round(first.FIRST*RATE))
        assert r==RATE
        blend=np.clip((np.arange(len(before))/RATE-8.18)/.109,0,1)[:,None]
        o.mix[:len(before)]=(1-blend)*before+blend*o.mix[:len(before)]
    length=round(RATE*(.34 if part==0 else .77))
    o.mix[-length:]*=np.linspace(1,0,length)[:,None]
    sf.write(TRACKS[part],o.mix,RATE,subtype='PCM_24')


if __name__=='__main__':
    import sys
    for j in (0,1):
        if '--conform' in sys.argv: conform(j)
        score(j)
