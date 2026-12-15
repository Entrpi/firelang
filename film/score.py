"""Original music-box waltz, Foley and mix. No audio samples except the dry voices."""
import numpy as np
import soundfile as sf
from scipy import signal, ndimage
from voices import RATE as R, HERE, OUT, LENGTH

rng = np.random.default_rng(37)
music, effects = [np.zeros((LENGTH*R,2)) for _ in range(2)]
tau = 2*np.pi


def put(track, t, a, pan=0):
    i = round(t*R)
    n = min(len(track)-i,len(a))
    if n>0:
        track[i:i+n] += a[:n,None]*np.sqrt([1-pan,1+pan])


def time(sec):
    return np.arange(round(sec*R))/R


def note(t, midi, volume, span, pan=0, kind='pluck'):
    x = time(span)
    f = 440*2**((midi-69)/12)
    w = tau*f*x
    if kind=='glass':
        a = np.sin(w)+.68*np.sin(2.004*w)*np.exp(-5*x)+.27*np.sin(3.99*w)*np.exp(-11*x)
        a *= (1-np.exp(-320*x))*np.exp(-4.85*x/span)
    elif kind=='bow':
        a = np.zeros_like(x)
        for c in [.996,1,1.004]:
            phase = w*c+.18*np.sin(31*x+c*8)+rng.uniform(-3,3)
            a += sum(np.sin(phase*j)/j**1.35 for j in range(1,7))*.38
        a *= np.sin(np.pi*x/span)**1.4
    else:
        w += .25*(1-np.exp(-70*x))
        a = sum(np.sin(w*j*(1+.00013*j*j)) * np.exp(-x*(4.4/span+1.1*(j-1))) / j**1.12 for j in range(1,9))
        a *= 1-np.exp(-180*x)
    a[-400:] *= np.linspace(1,0,400)
    put(music,t,a*volume,pan)


def air(t, span, lo, hi, level, pan=0, shape='swell'):
    x = time(span)
    a = signal.sosfilt(signal.butter(3,[lo,hi],btype='band',fs=R,output='sos'),rng.normal(size=len(x)))
    env = np.sin(np.pi*x/span)**2 if shape=='swell' else np.exp(-8*x/span)
    put(effects,t,a*env*level/np.std(a),pan)


def ring(t,f,level,pan=0):
    x=time(1.9)
    a=sum(gain*np.sin(tau*x*f*harm)*np.exp(-decay*x) for harm,gain,decay in
          [(1,1,3.8),(1.006,.65,4),(2.58,.35,7),(3.66,.12,13)])
    put(effects,t,a*(1-np.exp(-1300*x))*level,pan)


def knock(t,pitch,level):
    x=time(.27)
    a=np.sin(tau*x*pitch+.7*(1-np.exp(-500*x))) + .43*np.sin(2.78*tau*x*pitch)
    put(effects,t,a*np.exp(-45*x)*level)
    air(t,.085,500,4500,.36*level,0,'tap')


# The same six notes change tempo as Arthur's route takes over from his legs.
chords = [(38,53,57,62,65),(34,53,58,62,65),(41,53,57,60,65),(36,52,55,60,64),
          (31,50,55,58,62),(33,52,55,61,64),(38,53,57,62,69),(36,52,55,60,67)]
melody = [(69,72,74),(70,69,65),(69,72,77),(76,74,72),(70,67,62),(64,69,73),(74,69,65),(67,64,60)]
for k in range(11):
    t=.18+k*1.56
    c=chords[k%8]
    note(t,c[0],.087,1.08,-.05)
    for j in [1,2]:
        for h in c[1:4]: note(t+j*.52,h,.022,.51,.22)
    for j,h in enumerate(melody[k%8]):
        if j!=1 or k%2==1: note(t+.52*j+(j==1)*.07,h,.04,1.31,-.23,'glass')
for j,(t,pitch) in enumerate([(2.3,1430),(2.51,1430),(17.23,1108),(74.89,1108),(75.1,1108)]):
    ring(t,pitch,.083 if j!=2 else .06,-.43)
for i in range(79):
    knock(2.3+i*.086+.00058*i*i,850+rng.uniform(-60,60),.013+.01*(i%3==0))
for t in [12.76,13.94,15.09,16.27,17.45,18.45,19.45,20.45,21.45,74.8,75.8,76.8]:
    knock(t,640,.08)
    knock(t+.035,430,.043)
for t in (13.65,14.79,15.9,74.44): air(t,.37,360,3300,.015)
# Short bassoon-like punctuation to the overtaking snail, and to Arthur's reply.
for t,p in ((10.56,55),(10.79,60),(11.07,65),(11.55,72),(21.65,38),(21.85,50)):
    note(t,p,.073,.84,.27)
for t in (0,4,8,44,47,51,78,80): air(t,5,120,590,.006,-.1)
for t in (.21,.42,.82,4.91,5.15,79.8,80.06,80.39,81.25,83.65):
    x=time(.22)
    tone=signal.chirp(x,rng.uniform(1900,2450),.22,rng.uniform(2600,3650),'quadratic')
    put(effects,t,tone*np.sin(x*np.pi/.22)**2*.023,rng.uniform(-.8,.8))
# Night: rolling celesta over low strings. The stamp cuts it off.
for k in range(10):
    t=22.14+1.84*k
    c=chords[(k+4)%8]
    for j,h in enumerate(c[:4]): note(t-.28,h,.037 if not j else .022,2.83,(j-2)*.21,'bow')
    for j,idx in enumerate([1,2,3,4,3,2,1,3]):
        if (k<3 and j%4) or (k<5 and j%2): continue
        note(t+j*.23,c[idx]+12,.036,.98,.38*np.sin(j*1.8),'glass')
    if k>=4: note(t,c[0],.074,1.25)
for t in (26.43,28.88,31.22,34.54,37.12,40.02,51.26,54.66,58.43,62.24):
    air(t,1.08,120,1250,.018,.34)
    air(t+.09,.87,2100,9200,.004,-.33)
for t in (26.9,27.16,27.37,40.45,40.56,40.89,42.55,52.21,53.03,53.56):
    air(t,.31,1350,5800,.017,-.26)
for t in np.arange(32.5,40.1,.17): knock(t,rng.choice([365,460,545,610]),.035)
knock(42.75,114,.38)
knock(42.78,257,.15)
air(42.75,.36,94,830,.112,0,'hit')
# A stalled phrase reaches its final note the second time through.
for k,idx in enumerate([0,1,4,5,0,1,2,3,4,5,6,7,1,2,4,3,2]):
    t=44.1+1.8*k
    c=chords[idx]
    for j,h in enumerate(c[:4]): note(t-.36,h,.047 if not j else .031,3.15,(j-2)*.18,'bow')
    if k<4:
        for j,p in enumerate([62,65,69,69]): note(t+.38*j,p,.045,1.14,-.27,'glass')
    elif k<11:
        for j,i in enumerate([1,2,3,2,4,3]):
            note(t+j*.3,c[i]+(12 if k>=6 else 0),.043,1.19,.31*np.cos(j),'glass')
            if k>5: note(t+j*.3,c[i],.026,.7,-.29)
    note(t,c[0],.077,1.43)
for t,p in [(58.5,77),(58.63,81),(58.76,84),(63.56,65),(63.65,72),(63.73,77),(63.84,81),(63.95,84)]:
    note(t,p,.062,3.1,.3,'glass')
for j,p in enumerate([41,53,57,60,65,69,72,77]): note(79.49+.18*j,p,.051,3.5,-.35+j*.1,'glass')
for t in (79.1,80.65,82.3): air(t,3.1,430,2100,.008,.28)
for t,f in ((82.5,310),(82.62,685),(82.8,880)):
    x=time(.23)
    put(effects,t,signal.chirp(x,f,.14,2.1*f)*np.sin(np.pi*x/.23)**2*np.exp(-14*x)*.22,.4)
    air(t,.21,1200,5000,.018,.38,'splash')
ring(83.12,1320,.036,.41)

speech,sr=sf.read(HERE/'art/dialogue.flac')
assert sr==R and len(speech)==R*LENGTH
# Short early reflections and a wider chamber around the instruments.
for j in (0,1):
    x=time(1.25)
    room=rng.normal(size=len(x))*np.exp(-5*x)
    room[:580]=0
    room/=np.linalg.norm(room)
    music[:,j]+=signal.oaconvolve(music[:,j],room)[:len(music)]*.29
    effects[:,j]+=signal.oaconvolve(effects[:,j]+.34*speech,room)[:len(music)]*.12
voice=np.repeat(speech[:,None],2,axis=1)
power=np.sqrt((speech.reshape(-1,240)**2).mean(axis=1))
duck=ndimage.gaussian_filter1d(ndimage.maximum_filter1d(power,28).clip(0,.1),7)*4.1
mix=voice+effects+music*(1-np.repeat(duck,240)[:,None])
mix[-R:] *= np.linspace(1,0,R)[:,None]
mix=.9*np.tanh(mix*1.29)
sf.write(OUT/'score.wav',mix,R,subtype='PCM_24')
print(f'{len(mix)/R}s stereo; peak {20*np.log10(np.max(np.abs(mix))):.1f} dBFS')
