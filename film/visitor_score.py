"""The sound of someone arriving early. All times in seconds from frame zero."""
import numpy as np
import soundfile as sf
from scipy import signal
from stage import BUILD
from visitor_voice import SECONDS, dry

SR=48000
PI=np.pi
MIX=BUILD/'narration/visitor.wav'
SNAP=82/24
EYE=196/24
LETTER=10.46
FAULT=22.24
REPAIR=27.44
HOME=35.


def score(path=MIX):
    rng=np.random.default_rng(3077)
    t=np.arange(SR*SECONDS)/SR
    room=np.zeros((len(t),2))

    def clock(d): return t[:round(d*SR)]
    def put(start,sound,pan=0):
        i=round(SR*start)
        a=sound[:len(room)-i]
        room[i:i+len(a)]+=a[:,None]*np.sqrt([1-pan,1+pan])
    def filtered(span,lo,hi):
        f=signal.butter(3,[lo,hi],fs=SR,btype='bandpass',output='sos')
        v=signal.sosfilt(f,rng.normal(size=len(span)))
        return v/np.std(v)
    def arc(x,attack,life):
        return (1-np.exp(-x/attack))*np.exp(-x/life)*np.clip((x[-1]-x)*32,0,1)
    def swept(freq): return np.sin(np.cumsum(freq)*(2*PI/SR))
    def bell(start,hz,vol,tail,pan=0):
        x=clock(min(tail*5,6))
        note=sum(level*np.sin(2*PI*hz*mult*x)*arc(x,.003,tail*life)
                 for mult,level,life in [(1,1,1),(2.002,.36,.76),(3.003,.18,.42),
                                         (5.14,.095,.22),(7.81,.024,.1)])
        put(start,vol*note,pan)
    def knock(start,vol,pan):
        x=clock(1.35)
        body=sum(g*np.sin(2*PI*f*x)*arc(x,.0006,d)
                 for f,g,d in [(81,.43,.137),(178,.24,.093),(307,.16,.056),(479,.087,.041)])
        strike=.103*filtered(x,300,3100)*arc(x,.0002,.017)
        metal=.04*filtered(x,3070,6890)*arc(x,.001,.016)
        put(start,vol*(body+strike+metal),pan)
        put(start+.032,vol*(.21*body+.33*metal),-pan*.6)

    # A strip of light goes dark, then a wet woollen collar swings.
    knock(.083,.99,-.31)
    knock(.55,.52,.14)
    x=clock(8.14)
    for i,p in enumerate((-.83,.77)):
        drone=(.038*np.sin(2*PI*(54.55+i*.65)*x+.13*np.sin(2*PI*.4*x))+
               .017*np.sin(2*PI*(82.4+i*.61)*x)+.014*np.sin(2*PI*(116.6+.52*i)*x))
        air=filtered(x,224,1075)*.006*(1+.5*np.cos(6*x))
        put(0,(drone+air)*np.interp(x,[0,.33,3.31,3.46,4,7.3,7.63],[0,.52,1.23,.24,.55,1.4,0]),p)
    x=clock(.28)
    put(SNAP-.235,.07*filtered(x,370,3900)*np.sin(PI*x/x[-1])**2.4,-.25)
    for k in (0,.025,.048):
        x=clock(.22)
        put(SNAP+k,(.145*filtered(x,800,4010)+.147*np.sin(2*PI*187*x))*arc(x,.0004,.012-k*.09),.45-15*k)
    for i,start in enumerate([4.16,4.89,5.48,5.95,6.32,6.58]):
        bell(start,720-i*61,.065,.025,.47*(-1)**i)
    x=clock(.95)
    scrape=swept(314+45*np.sin(10*x)+5*np.sin(x*91)+4*np.sin(231*x))
    creak=filtered(x,1350,3400)*.019+.041*scrape+.028*scrape**3
    put(6.8,creak*(.69+.31*np.sin(x*89))*np.sin(PI*x/x[-1])**.7,.28)
    bell(7.59,1142,.028,.066,-.05)

    # An abrupt bowed-metal attack as the eye appears. Cut the entire tail.
    x=clock(1.6)
    for p in (-.68,.68):
        reed=sum(swept(hz*(1+.12*np.exp(-x/.066)+.013*np.sin(45*x+p)+p*.004))
                 for hz in (443,469,883,953))
        air=filtered(x,1149,4291)
        put(EYE,(.038*reed+.022*air)*arc(x,.006,.25),p)
    impact=swept(48+91*np.exp(-x/.054))+.37*swept(96+148*np.exp(-x/.046))
    put(EYE,.392*arc(x,.0018,.295)*impact)
    put(EYE,.16*filtered(x,240,1740)*arc(x,.0005,.038))
    put(EYE+.395,.088*swept(55+42*np.exp(-x/.024))*arc(x,.001,.105))
    room*=np.interp(t,[9.045,9.154],[1,0])[:,None]

    # The same struck brass opens into tuned harmonics on the name Fire.
    x=clock(.82)
    put(LETTER-.82,.075*np.sin(2*PI*440*x)*arc(x,.014,.203)[::-1])
    for start,tones in [(LETTER,(110,164.81,220,329.63,493.88)),(14.64,(73.42,110,220,293.66)),
                        (18.55,(82.41,123.47,196,329.63)),(20,(65.41,98,146.83,196)),
                        (24.62,(73.42,110,220,293.66)),(REPAIR,(110,164.81,220,277.18,329.63)),
                        (30.34,(55,110,164.81,220))]:
        for i,hz in enumerate(tones):
            bell(start+.038*i,hz,.063/(1+.35*i),2.32,.51*np.sin(i*4+start))
        x=clock(4.45)
        for p in (-.64,.64):
            pad=np.sin(PI*x/x[-1])**1.55
            put(start,.011*pad*sum(np.sin(2*PI*(hz+p*.31)*x) for hz in tones[:3]),p)
    for i in range(8):
        bell(16.61+i*.192,330*2**([0,2,3,7,10,12,15,19][i]/12),.039,.164,.6*np.sin(i*PI/4))
        bell(30.48+i*.249,440*2**([0,2,4,7,9,7,4,2][i]/12),.034,.215,.6*np.sin(i*PI/4))
    for start in [20.34,20.55,20.74,24.77,24.91,25.09,25.24,25.42,25.56,25.68]:
        x=clock(.13)
        put(start,.023*filtered(x,490,2800)*arc(x,.0004,.018),rng.uniform(-.42,.42))
    bell(FAULT,132,.092,.212)
    bell(FAULT+.091,92.5,.082,.23)
    bell(REPAIR,659.25,.038,.36,.29)
    bell(REPAIR+.14,880,.033,.54,-.29)
    # Under the last words, leave the listener alone with her voice.
    room*=np.interp(t,[32.16,33.12],[1,0])[:,None]
    knock(HOME,1.13,.42)
    bell(35.41,110,.062,1.52)
    bell(35.446,329.63,.036,1.03)
    bell(35.50,440,.026,.85,-.41)

    voice=signal.resample_poly(dry(),2,1)
    for ch in range(2):
        x=clock(1.27)
        ir=rng.normal(size=len(x))*np.exp(-x*5.2)*np.clip(x/.04,0,1)
        ir*=.223/np.linalg.norm(ir)
        ir[round((.043+ch*.011)*SR)]+=.103
        ir[round((.097-ch*.017)*SR)]-=.056
        room[:,ch]+=signal.fftconvolve(room[:,ch]+voice*.53,ir)[:len(t)]
    room*=np.interp(t,[9.08,9.17,9.57,9.64,37.25,37.95],[1,0,0,1,1,0])[:,None]
    mix=.91*np.tanh(1.23*(voice[:,None]+.97*room))
    path.parent.mkdir(exist_ok=True,parents=True)
    sf.write(path,mix,SR,subtype='PCM_24')
    print(path, 'peak',round(20*np.log10(abs(mix).max()),2),'dBFS')


if __name__=='__main__': score()
