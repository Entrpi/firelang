"""A call and response between the two compiler searches, with a single narrator."""
from hashlib import sha256
from pathlib import Path
import numpy as np
from scipy import signal
import soundfile as sf

from climb_github_script import LINES
from evo_music import Chamber,RATE
from stage import BUILD

WORK=BUILD/'github-climb'
STEM=Path(__file__).parent/'art'/'climb-github.flac'
TRACK=WORK/'mix.wav'
FPS=24
SECONDS=54
HZ=24000
TAKE=WORK/'take-eec4c24193753674.wav'
DIGEST='9e4a27795ead726c2739e5a5b04c3d8b1d75e7dbdffaeb801092db38e6c6bd46'
# Conform one spoken syllable at the change of hands. Let the rest of
# the take run at natural speed with the original pauses.
SHIFT=.14
SPLICE=(32.982,33.320,.045)
TRIM=round(SPLICE[1]-SPLICE[0]-SPLICE[2],3)
BOUNDS=[
    (0,4.41),(5.12,5.94),(6.65,11.84),(12.46,15.20),(15.99,18.77),
    (19.14,22.57),(23.18,25.86),(26.51,29.61),(30.18,36.49),(37.51,39.04),
    (39.78,41.76),(42.47,45.39),(46.12,48.14),(48.64,50.54),(51.48,52.78)]
# Subtitles are split at breath and phrase boundaries on the master.
BREAKS={
    0:[(2.43,'Can an agent improve another agent’s code')],
    2:[(8.83,'Fire’s compiler turns your code')],
    5:[(20.62,'Every version had to pass')],
    8:[(32.08,'While it was waiting for review,'),
       (33.87,'a second agent built the winner,'),
       (35.01,'checked the answers,')],
    10:[(41.01,'Same programs.')]}


def cues():
    result=[]
    for i,((a,b),s) in enumerate(zip(BOUNDS,LINES,strict=True)):
        a=round(a+SHIFT,3)
        b=round(b+SHIFT-(TRIM if i==8 else 0),3)
        for mid,part in BREAKS.get(i,[]):
            assert s.startswith(part+' ')
            result.append((a,mid,'Charon',part))
            s=s[len(part)+1:]
            a=mid
        result.append((a,b,'Charon',s))
    assert ' '.join(c[-1] for c in result)==' '.join(LINES)
    assert all(0<=a[0]<a[1]<=b[0] for a,b in zip(result,result[1:]))
    assert result[-1][0]<result[-1][1]<SECONDS
    return result


CAPS=cues()


def conform():
    if sha256(TAKE.read_bytes()).hexdigest()!=DIGEST:
        raise ValueError('Source take changed. Recheck all phrase boundaries.')
    x,hz=sf.read(TAKE)
    assert hz==HZ
    x=signal.sosfilt(signal.butter(2,64,fs=hz,btype='highpass',output='sos'),x)
    y=np.zeros(hz*SECONDS)
    for i,(a,b) in enumerate(BOUNDS):
        z=x[round(a*hz):round(b*hz)].copy()
        if i==8:
            j,k,gap=[round(t*hz) for t in SPLICE]
            start,end=x[round(a*hz):j].copy(),x[k:round(b*hz)].copy()
            start[-144:]*=np.linspace(1,0,144)
            end[:144]*=np.linspace(0,1,144)
            z=np.r_[start,np.zeros(gap),end]
        rms=z[:len(z)//480*480].reshape(-1,480).std(axis=1)
        z=.8*np.tanh(z*.175/(.8*np.percentile(rms,80)))
        z[:32]*=np.linspace(0,1,32)
        z[-142:]*=np.linspace(1,0,142)
        pos=round((a+SHIFT)*hz)
        assert not y[pos:pos+len(z)].any()
        y[pos:pos+len(z)]=z
    sf.write(STEM,y,hz,subtype='PCM_24')


def strings(o):
    # The second agent picks up the first agent’s phrase a fifth higher.
    # Hold the bass back at the turn, then resolve from minor to major.
    chords=[
        (0,-7,0,19,0), (2.44,-4,3,15,0), (5.18,0,7,19,0),
        (6.73,-5,2,14,8), (9.61,-4,8,15,5), (12.54,-2,5,17,6),
        (15.98,0,7,15,6), (19.34,-5,2,14,7), (23.29,0,7,19,0),
        (26.64,-4,3,15,6), (30.26,-2,5,17,4), (32.10,-5,2,19,5),
        (34.05,-7,0,17,6), (36.58,-7,5,12,0), (37.58,0,7,16,0),
        (39.92,-5,2,14,0), (42.61,-4,3,15,7), (46.15,-2,5,17,4),
        (48.72,-5,2,19,5), (51.62,0,7,16,0), (54,)]
    for (a,bass,third,top,count),(b,*_) in zip(chords,chords[1:]):
        d=b-a
        for i,pitch in enumerate((bass,third,top)):
            o.celli(a+i*.044,pitch,d+.14,[.036,.021,.014][i],[0,-.47,.43][i])
        for i in range(count):
            step=d/count
            p=bass+[0,7,12,15,12,7,19,12][i]
            o.celli(a+i*step,p,min(.36,step*.92),.028 if i%2==0 else .021,
                    .26 if i%2==0 else -.26,True)
    for time,trans,side in [(15.98,0,-.43),(32.10,7,.43)]:
        for i,k in enumerate((19,24,26)):
            o.chime(time+.57*i,k+trans,.032,side,1.52)
            o.flit(time+.57*i,side,.52)
    for time,note in [(.1,19),(2.44,24),(5.18,31),(6.73,19),(9.61,27),(12.54,24),
                      (14.48,31),(19.34,26),(23.29,24),(24.53,31),(26.64,19),(29.14,26),
                      (30.26,19),(34.11,24),(37.67,31),(38.46,36),(39.92,26),(41.07,26),
                      (42.61,24),(43.64,31),(46.15,24),(48.72,26),(51.62,31),(52.56,36)]:
        o.chime(time,note,.032,.22 if note>25 else -.22,1.9)


def foley(o):
    for i,a in enumerate((.06,2.43,5.2,6.74,12.52,15.98,19.35,23.31,26.63,30.24,32.09,
                          35.06,37.66,39.92,41.1,42.62,46.23,48.77,51.6)):
        o.hit(a,.114 if a==37.66 else .074,-5 if a<37 else 0)
        if a>.49: o.air(a-.48,.55,.014,(-1)**i*.32,103,936,.81)
    for i,a in enumerate((.24,1.14,2.48,3.54,4.78,6.68,8.76,10.53,11.78,14.8,22.68,
                          25.92,26.72,27.55,28.41,29.56,30.31,31.48,35.84,40.08,41.18,
                          43.14,44.27,45.1,46.36,47.26,48.79,49.94,50.77,51.93)):
        o.flit(a,.34 if i%2==0 else -.34,.63)
    # Clockwork passes first from left to centre, then from centre to right.
    for t,n,side in [(12.95,34,-.36),(23.76,21,0),(37.84,9,.36)]:
        for i in range(n):
            o.click(t+i*.064,616+i*29,.032 if i%4==0 else .023,side)
    for t,pan in [(19.87,-.32),(34.11,.32),(43.14,-.32),(44.28,.32)]:
        for i in range(7): o.click(t+i*.097,404+i*78,.032,pan)
    for t in (5.27,14.51,23.39,26.82,29.41,32.1,36.55,37.66,40,41.18,46.32,48.88,51.72):
        o.click(t,287,.063,-.26)
        o.click(t+.021,1227,.029,.14)
    o.air(26.7,5.27,.011,.28,123,1190,.41)
    o.air(48.82,4.74,.012,-.19,121,1230,.39)


def mix():
    WORK.mkdir(exist_ok=True,parents=True)
    dry,r=sf.read(STEM)
    assert r==HZ and len(dry)==HZ*SECONDS
    voice=signal.resample_poly(dry,2,1)
    o=Chamber()
    o.mix=o.mix[:len(voice)]
    strings(o)
    foley(o)
    o.room()
    rms=np.sqrt(np.mean(voice.reshape(-1,480)**2,axis=1))
    duck=1-.25*np.minimum(1,np.convolve(rms,np.hanning(17)/8,'same')/.115)
    o.mix*=np.interp(np.arange(len(voice))/480,np.arange(len(rms)),duck)[:,None]
    o.mix+=voice[:,None]*.944
    high=np.abs(o.mix)>.55
    o.mix[high]=np.sign(o.mix[high])*(.55+.17*np.tanh((abs(o.mix[high])-.55)/.17))
    k=round(RATE*.81)
    o.mix[-k:]*=np.linspace(1,0,k)[:,None]
    # Keep the three films at the same integrated level on playback.
    o.mix*=10**(-.5/20)
    sf.write(TRACK,o.mix,RATE,subtype='PCM_24')


if __name__=='__main__':
    import sys
    if '--conform' in sys.argv: conform()
    mix()
