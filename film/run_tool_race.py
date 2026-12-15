"""Export the five-tool cut of part two and check the three post attachments offline."""
import argparse
import json
import os
from pathlib import Path
import subprocess as sp
import zipfile

ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('FILM_WORK',str(ROOT/'.fire-build/late'))

import cv2 as cv
import numpy as np
import soundfile as sf
from scipy import signal

from stage import OUT,pt,text
from evo_cut import plate,typeset,IVORY
from climbs_picture import mark
from render import sheet,encode
from voices import stamp
from tool_race_data import archived,REPORT,verify_demo
from tool_race_sound import CAPS,WORK,FPS,SECONDS,HZ,STEM,TRACK,mix
from tool_race_picture import MOVIE,TABLE,ROWS,HERO,BAR,Y,SAMPLES,board,frame

BUNDLE=OUT/'Fire-Three-Posts-Climbs.zip'
MOVIES=[OUT/'Fire-01-From-Scratch.mp4',MOVIE,OUT/'Fire-03-GitHub-Climbs.mp4']


def render():
    verify_demo()
    REPORT.write_text(json.dumps(archived(),indent=2)+'\n')
    im=plate('climb-letters',102)
    mark(im,60,.74,1)
    text(im,'From five losses to five wins',360,327,25,'serif',IVORY,shadow=True)
    assert cv.imwrite(str(MOVIE.with_suffix('.png')),im)
    assert cv.imwrite(str(TABLE),board(0,True))
    mix()
    def picture(t):
        n=round(t*FPS)
        if n%120==0: print(n,'of',SECONDS*FPS,flush=True)
        return frame(n)
    encode(MOVIE,TRACK,SECONDS,picture,CAPS)


def audio():
    meta=sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',MOVIE])
    v,a=json.loads(meta)['streams']
    assert all(float(s['duration'])==SECONDS and float(s['start_time'])==0 for s in (v,a))
    assert (v['codec_name'],v['width'],v['height'],v['avg_frame_rate'],int(v['nb_frames']))==(
        'h264',1920,1080,'24/1',SECONDS*FPS)
    assert (a['codec_name'],a['channels'],a['sample_rate'])==('aac',2,'48000')
    srt=''.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{line}\n\n' for i,(a,b,_,line) in enumerate(CAPS,1))
    assert MOVIE.with_suffix('.srt').read_text()==srt
    raw=sp.check_output(['ffmpeg','-v','error','-xerror','-i',MOVIE,'-vn','-f','f32le','-ac','1','-ar',str(HZ),'-'])
    voice,r=sf.read(STEM)
    assert r==HZ
    band=signal.butter(3,(350,3600),btype='bandpass',fs=HZ,output='sos')
    dry=signal.sosfilt(band,voice)
    wet=signal.sosfilt(band,np.frombuffer(raw,dtype='<f4'))
    corr=[]
    for t,end,_,line in CAPS:
        sel=slice(round(t*r),round(end*r))
        corr.append(np.corrcoef(dry[sel],wet[sel])[0,1])
        assert corr[-1]>.81,(line,corr[-1])
    print('Audio cues',len(corr),'minimum correlation',round(min(corr),3),flush=True)


def bar(im,y,x1,x2,expected):
    line=im[pt(0,y)[1],pt(x1,0)[0]:pt(x2,0)[0],2]
    actual=np.count_nonzero(line>122)/len(line)
    assert abs(actual-expected)<.01,(y,actual,expected)


def check_reply(n,im):
    if n in (52,99):
        # The open space in the word fills with an illuminated E.
        x,y=pt(440,183)
        region=im[y-81:y+81,x-41:x+41]
        hot=np.count_nonzero((region[:,:,2]>228)&(region[:,:,1]>138))
        assert (hot>900)==(n==99),(n,hot)
    if n==round(26.18*FPS):
        # The two versions returning one get a green mark. Zero gets a red cross.
        for i in range(3):
            x,y=pt(141+219*i,314)
            region=im[y-40:y+40,x-40:x+40].astype(int)
            red=region[:,:,2]-region[:,:,1]
            assert np.count_nonzero(red>90 if i==1 else red< -50)>110


def compare(im,offset,before):
    for y,row in zip(Y,ROWS,strict=True):
        full=max(row['before_ms'],row['before_other_ms'],row['fire_ms'],row['other_ms'])
        fire,other=('before_ms','before_other_ms') if before else ('fire_ms','other_ms')
        bar(im,y+offset-6,*BAR,row[fire]/full)
        bar(im,y+offset+6,*BAR,row[other]/full)


def check():
    assert archived()==json.loads(REPORT.read_text())
    poster=cv.imread(str(TABLE))
    assert np.array_equal(poster,board(0,True))
    compare(poster,19,False)
    indices={round(t*FPS) for t in SAMPLES}
    images=[]
    cap=cv.VideoCapture(str(MOVIE),cv.CAP_FFMPEG)
    for n in range(SECONDS*FPS):
        ok,im=cap.read()
        assert ok and im.shape==(1080,1920,3),n
        check_reply(n,im)
        if n in indices: images.append(im)
        if 47.2*FPS<=n<49.8*FPS: compare(im,0,True)
        if 53*FPS<=n<56.2*FPS: compare(im,0,False)
        if 59.24*FPS<=n<60.1*FPS:
            bar(im,146,149,541,1)
            bar(im,211,149,541,HERO['fire_ms']/HERO['before_ms'])
        if n==65*FPS:
            # The encoded result and source line must match the checked sample.
            ref=frame(n)
            for y0,y1 in ((217,253),(279,332)):
                region=slice(pt(0,y0)[1],pt(0,y1)[1])
                assert cv.absdiff(im[region],ref[region]).mean()<6
    assert not cap.read()[0] and im.max()<6
    cap.release()
    assert len(images)==len(indices)
    sheet(images,WORK/'checked.jpg',cols=4,w=362)
    print('Decoded',SECONDS*FPS,'frames. Verified all bars and the two timed strips.')


def pack():
    doc=(ROOT/'film/tool_race_thread.md').read_text()
    tmp=BUNDLE.with_suffix('.tmp.zip')
    with zipfile.ZipFile(tmp,'w') as z:
        for movie,section in zip(MOVIES,doc.split('## ')[1:4],strict=True):
            msg='\n'.join(line[1:].strip() for line in section.splitlines() if line.startswith('>'))
            assert 150<len(msg.replace('https://firelang.si','x'*23))<=279
            z.writestr(movie.stem+'.txt',msg+'\n')
            for ext in ['.mp4','.png','.srt']:
                f=movie.with_suffix(ext)
                assert f.name in section
                z.write(f,f.name)
        for f in (TABLE,REPORT,OUT/'Fire-GitHub-Climbs.json'):
            z.write(f,'benchmark/'+f.name)
    with zipfile.ZipFile(tmp) as z:
        assert z.testzip() is None and len(z.infolist())==15
        for movie in MOVIES:
            assert z.read(movie.name)==movie.read_bytes()
    tmp.replace(BUNDLE)
    print(BUNDLE,BUNDLE.stat().st_size,'bytes')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only',action='store_true')
    parser.add_argument('--pack',action='store_true')
    args=parser.parse_args()
    WORK.mkdir(exist_ok=True,parents=True)
    typeset()
    if not args.check_only: render()
    audio()
    check()
    if args.pack: pack()
