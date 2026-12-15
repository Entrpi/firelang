"""One Letter. A separate cut made from the two town productions."""
import argparse
import os
from pathlib import Path
import tempfile

import cv2 as cv
import numpy as np
import soundfile as sf
from scipy import signal

ROOT=Path(__file__).resolve().parents[1]
os.environ['FILM_WORK']=str(Path(os.getenv('TOWN3D_WORK',ROOT/'.fire-build/town3d')).resolve())

from animated import typeset
from eleven import LINES as TOWN
from stage import H, W, BUILD, HERE, OUT, caption, dust, ease, gain, nr, text, light
from render import encode, preview, sheet, vignette
from town3d import act
from town_voice import reviewed
from visitor_voice import LINES as VISITOR
from visitor_picture import raw, logo, background, ash, ORANGE, IVORY
import toll
import visitor_score

FILM=OUT/'Fire-One-Letter.mp4'
MIX=BUILD/'narration/one-letter.wav'
FPS,SR,SECONDS=24,48000,38
SHIFT=21.5
IRIS=24.5
TITLE=26.
END=[
    (26.,27.73,None,'Introducing Fire.'),
    (27.89,30.84,None,'A programming language for AI agents.'),
    (31.05,32.95,None,'Your agent writes the code.'),
    (33.03,36.40,None,'Fire checks it against your rules.'),
]
DIALOGUE=[TOWN[0],(5.02,8.34,None,VISITOR[1][3])]+[
    (round(a-SHIFT,3),round(b-SHIFT,3),None,words) for a,b,_,words in TOWN[9:]]
SRT=DIALOGUE+[(21.94,22.96,None,'[Two knocks]'),(23.08,25.51,None,'[The letter slot creaks open. A shriek.]')]+END
TIMES=(1.21,3.9,4.67,6.73,8.90,10.23,11.32,12.46,13.51,14.94,16.83,18.06,20.49,
       21.91,22.86,24.16,24.83,27.58,29.64,32.53,35.23)


def soundtrack():
    # Restore the town score and the postmaster's original pauses. Splice in
    # one line over the survey, with both ends in the silence between cues.
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        folder=Path(temp)
        voice,r=sf.read(reviewed())
        if r!=24000: raise ValueError('Expected town performance at 24 kHz')
        v=visitor_score.dry()
        voice[5*r:9*r]=0
        voice[round(5.02*r):round(8.34*r)]=v[round(4.22*r):round(7.54*r)]
        sf.write(folder/'dry.flac',voice,r,subtype='PCM_24')
        toll.score(folder/'dry.flac',folder/'town.wav')
        visitor_score.score(folder/'visitor.wav')
        town,hz=sf.read(folder/'town.wav')
        scare,hz2=sf.read(folder/'visitor.wav')
        if hz!=SR or hz2!=SR: raise ValueError('Expected 48 kHz scores')
    out=np.zeros((SR*SECONDS,2))
    t=np.arange(len(out))/SR

    def lay(src,start,a,b,fade_in,fade_out,level=1):
        i,j,h=round(start*SR),round((start+b-a)*SR),round(a*SR)
        env=np.interp(t[i:j]-start,[0,fade_in,b-a-fade_out,b-a],[0,1,1,0])
        out[i:j]+=src[h:h+j-i]*(env*level)[:,None]

    lay(town,0,0,8.58,.02,.24)
    lay(town,8.24,8.24+SHIFT,23.55+SHIFT,.31,.5)
    # The hinge begins to scrape just before the old knock fades away.
    # Use only the stretch without dialogue from the visitor recording.
    lay(scare,IRIS-.70,visitor_score.EYE-.70,9.4,.11,.08)
    rng=np.random.default_rng(206)
    def sound(start,x,p=0):
        i=round(SR*start)
        out[i:i+len(x)]+=x[:,None]*np.sqrt([1-p,1+p])
    x=t[:int(.32*SR)]
    noise=signal.sosfilt(signal.butter(3,(670,4700),fs=SR,btype='bandpass',output='sos'),
                          rng.normal(size=len(x)))
    sound(4.17,.069*noise*np.sin(np.pi*x/x[-1])**2,-.21)
    sound(104/FPS,.11*(noise+np.sin(2*np.pi*173*x))*np.exp(-x*42),.1)
    x=t[:round(.94*SR)]
    f=288+41*np.sin(11*x)+3.1*np.sin(x*154)
    sound(23.08,.041*np.sin(2*np.pi*np.cumsum(f)/SR)*np.sin(np.pi*x/x[-1])*(.8+.2*np.cos(x*64)),.26)

    # Four clean narration beats over the same brass and low string harmonics.
    take,rate=sf.read(HERE/'art/town-tagline.wav')
    if rate!=24000: raise ValueError('Expected 24 kHz speech')
    for i,(start,stop,_,_) in enumerate(END):
        a,b=[(0,1.73),(2.15,5.08),(5.93,7.78),(8.08,11.36)][i]
        y=take[round(a*rate):round(b*rate)].copy()
        y=signal.sosfilt(signal.butter(2,65,fs=rate,btype='highpass',output='sos'),y)
        energy=np.sqrt(np.mean(y[:len(y)//480*480].reshape(-1,480)**2,axis=1))
        y=.8*np.tanh(y*.196/(.8*np.percentile(energy,79)))
        y[:95]*=np.linspace(0,1,95)
        y[-290:]*=np.linspace(1,0,290)
        y=signal.resample_poly(y,2,1)
        if len(y)>round((stop-start)*SR): raise ValueError('Spoken line outside caption')
        sound(start,y)
        sound(start+.058,y*.034,-.73)
        sound(start+.092,y*.043,.62)

    for start,key in [(27.08,110),(28.95,164.81),(31.07,146.83),(33.3,110),(35.54,220)]:
        x=t[:min(5*SR,round((SECONDS-start)*SR))]
        for j,harmonic in enumerate((.5,1,1.502,2.005,3.004)):
            w=2*np.pi*key*harmonic
            y=np.sin(w*x+.14*np.sin(3*x))*(1-np.exp(-x/.018))*np.exp(-x*(.54+.12*j))
            sound(start,.047*y/(1+.47*j),.46*np.sin(j+start))
    out*=np.interp(t,[0,.27,25.52,25.66,25.94,25.99,36.8,37.95],[0,1,1,0,0,1,1,0])[:,None]
    # Link both channels when close consonants coincide with the brass.
    peak=abs(out).max(axis=1)
    excess=np.maximum(0,peak-.62)
    out*=((np.minimum(peak,.62)+.185*np.tanh(excess/.185))/np.maximum(peak,1e-10))[:,None]
    if not np.isfinite(out).all() or abs(out).max()>=1: raise ValueError('Check mix headroom')
    MIX.parent.mkdir(exist_ok=True,parents=True)
    sf.write(MIX,out,SR,subtype='PCM_24')


def reveal(t):
    d=t-TITLE
    im=background().copy()
    f=ease(.83,1.24,d)
    pulse=np.exp(-((d-1.15)/.19)**2)
    ash(im,d,ease(0,7,d),f*(.36+.64*pulse))
    text(im,'Introducing',360,118,23,'italic',IVORY,ease(0,.38,d)*(1-ease(1.57,2.03,d)))
    slide=ease(1.44,2.26,d)
    logo(im,360,209-64*slide,.91-.15*slide+.038*pulse,f,pulse)
    label=ease(1.89,2.32,d)*(1-ease(4.5,4.96,d))
    text(im,END[1][3],360,243,22,'regular',IVORY,label)
    text(im,'Built by agents.',360,284,24,'italic',ORANGE,label*ease(3.18,3.65,d))
    text(im,END[2][3],360,243,22,'regular',IVORY,ease(5.04,5.42,d))
    text(im,END[3][3],360,284,24,'italic',ORANGE,ease(7.08,7.53,d))
    return gain(im,ease(-.10,.14,d)*(1-ease(11.26,11.94,d)))


def frame(t):
    i=round(t*FPS)
    if i<52: im=act(round(1.94*i))
    elif i<120:
        im=raw('ghost',i-52)
        dust(im,t,32)
    elif i<202:
        im=raw('rounds-map',round(4+(i-120)*131/81))
        dust(im,t,27)
    elif i<287:
        if i<238: im=raw('atlas',i-202)
        else:
            from night import route, winner
            from stage import trace
            im=gain(raw('atlas',35),1-.34*ease(238,257,i))
            path=trace(route(winner),max(.001,ease(237,282,i)))
            light(im,path,1,1.35,.97)
        dust(im,t,26)
    elif i<552: im=act(i+round(SHIFT*FPS))
    elif i<612: im=raw('visitor',i-552)
    elif i<624: return np.zeros((H,W,3),np.uint8)
    else: return reveal(t)
    if i<52 or 120<=i<552: cv.multiply(im,vignette,dst=im,scale=1/255)
    caption(im,t,DIALOGUE)
    return im


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proof',action='store_true')
    args=parser.parse_args()
    typeset()
    if args.proof:
        sheet((frame(round(t*FPS)/FPS) for t in TIMES),BUILD/'letter-preview.jpg',cols=3,w=416)
    else:
        soundtrack()
        def draw(t):
            if round(t*FPS)%120==0: print(round(t), 'of', SECONDS,flush=True)
            return frame(t)
        encode(FILM,MIX,SECONDS,draw,SRT)
        preview(FILM,SECONDS,FILM.with_suffix('.jpg'),TIMES)
