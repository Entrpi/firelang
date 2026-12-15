"""Render and verify the 54-second account of Fire's first two linked draft PRs."""
import argparse
import json
import os
from pathlib import Path
import subprocess as sp

ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('FILM_WORK',str(ROOT/'.fire-build/late'))

import cv2 as cv
import numpy as np
import soundfile as sf
from scipy import signal

from climb_github_audio import mix,CAPS,STEM,TRACK,WORK,FPS,SECONDS,HZ
from climb_github_picture import frame,town,SAMPLES,typeset,TOTALS,DATA
from climb_github_data import OUT,check
from render import encode,sheet
from voices import stamp
from stage import pt,text
from evo_cut import IVORY,black

MOVIE=OUT.with_name('Fire-03-GitHub-Climbs.mp4')


def render():
    assert cv.imwrite(str(MOVIE.with_suffix('.png')),town(137,5.71,True))
    mix()
    def picture(time):
        n=round(time*FPS)
        if n%120==0: print(n,'of',SECONDS*FPS,flush=True)
        return frame(n)
    encode(MOVIE,TRACK,SECONDS,picture,CAPS)
    subtitles=MOVIE.with_suffix('.srt')
    subtitles.write_text(subtitles.read_text().rstrip()+'\n')


def narration():
    streams=json.loads(sp.check_output(['ffprobe','-v','error','-of','json','-show_streams',MOVIE]))['streams']
    v,a=streams
    assert all(float(s['duration'])==SECONDS and float(s['start_time'])==0 for s in streams)
    assert (v['codec_name'],v['width'],v['height'],v['avg_frame_rate'],int(v['nb_frames']))==(
        'h264',1920,1080,'24/1',SECONDS*FPS)
    assert (a['codec_name'],a['channels'],a['sample_rate'])==('aac',2,'48000')
    expected='\n\n'.join(f'{i}\n{stamp(start)} --> {stamp(end)}\n{s}' for i,(start,end,_,s) in enumerate(CAPS,1))
    assert MOVIE.with_suffix('.srt').read_text()==expected+'\n'
    decoded=sp.check_output(['ffmpeg','-v','error','-xerror','-i',MOVIE,'-vn','-f','f32le','-ac','1',
                             '-ar',str(HZ),'-'])
    clean,hz=sf.read(STEM)
    assert hz==HZ and len(clean)==hz*SECONDS
    band=signal.butter(3,(350,3600),btype='bandpass',fs=HZ,output='sos')
    dry=signal.sosfilt(band,clean)
    wet=signal.sosfilt(band,np.frombuffer(decoded,dtype='<f4'))
    correlations=[]
    for start,end,_,line in CAPS:
        region=slice(round(start*hz),round(end*hz))
        correlations.append(np.corrcoef(dry[region],wet[region])[0,1])
        assert correlations[-1]>.84,line
    print('Voice cues',len(CAPS),'minimum correlation',round(min(correlations),3))


def count(im,x,y,scale,limit):
    samples=[im[pt(x+i*scale*18,y)[1],pt(x+i*scale*18,y)[0],1] for i in range(limit)]
    return sum(int(value>115) for value in samples)


def review():
    check(DATA)
    cap=cv.VideoCapture(str(MOVIE),cv.CAP_FFMPEG)
    indices={round(t*FPS) for t in SAMPLES}
    shots=[]
    prev=None
    for n in range(FPS*SECONDS):
        ok,im=cap.read()
        assert ok and im.shape==(1080,1920,3),n
        t=n/FPS
        if n in indices: shots.append(im)
        if 15.23<t<15.7:
            assert sum(count(im,223,y,1,17) for y in (123,191))==TOTALS[0]
        if 25.3<t<26.25:
            assert count(im,180,330,.61,34)==TOTALS[1]
        if 38.7<t<42.2:
            assert [count(im,179,y,.68,34) for y in (113,177,241)]==TOTALS
        if n==45*FPS:
            for x in (194-102,526-102):
                a,b=pt(x,291)
                region=im[b-26:b+26,a-32:a+32].astype(int)
                assert np.count_nonzero(region[:,:,1]-region[:,:,2]>40)>100
        if n==34*FPS:
            y1,y2=pt(0,277)[1],pt(0,312)[1]
            # Check the command independently of the cached 3D sequences.
            correct=black(t)
            parent=DATA['rounds'][0]['agent']['pr']
            text(correct,f'./fire climb step --from {parent} --push',360,294,19,'mono',IVORY)
            want=correct[y1:y2,:,1]>145
            actual=im[y1:y2,:,1]>145
            assert want.sum()>500 and np.count_nonzero(want ^ actual)/want.sum()<.06
        tiny=cv.resize(im,(360,202),interpolation=cv.INTER_AREA)
        if prev is not None: assert cv.absdiff(tiny,prev).max()>0,n
        prev=tiny
    assert not cap.read()[0] and im.max()<6 and len(shots)==len(indices)
    cap.release()
    sheet(shots,WORK/'checked.jpg',cols=4,w=348)
    print('Decoded',FPS*SECONDS,'frames and checked the three totals and both replay marks.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check-only',action='store_true')
    p.add_argument('--pack',action='store_true')
    args=p.parse_args()
    WORK.mkdir(exist_ok=True,parents=True)
    typeset()
    if not args.check_only: render()
    narration()
    review()
    if args.pack:
        from run_tool_race import pack
        pack()
