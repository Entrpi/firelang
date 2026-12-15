"""Render the Darwinian compiler film or verify the finished master offline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from subprocess import check_output
import sys

import cv2 as cv
import numpy as np
from scipy import signal

ROOT=Path(__file__).resolve().parents[1]
WORK=Path(os.environ.get('LATE_WORK',ROOT/'.fire-build/late')).resolve()
os.environ['FILM_WORK']=str(WORK)
from run_animated import OUT,programs,run
from voices import stamp
from evo_voice import FPS,SECONDS,CAPS,LINES,performance
from evolution_live import verify

MOVIE=OUT/'Fire-Evolution.mp4'


def validate_data():
    read=lambda name: json.loads((OUT/name).read_text())
    recorded=read('Fire-Live.json')
    data=read('Fire-Evolution.json')
    assert data['sources']==recorded['training']
    for key,name in [('route','before_eight.fire'),('stamps','stamps.fire')]:
        assert data['sources'][key]==hashlib.sha256((ROOT/'film'/name).read_bytes()).hexdigest()
    assert data['rule_patch_sha256']==hashlib.sha256((ROOT/'film/compiler_select.patch').read_bytes()).hexdigest()
    assert data['cases_per_compiler']==352 and len(data['builds'])==7
    for mask,row in data['builds'].items():
        assert row['object_sha256']==recorded['builds'][mask]['object_sha256']
        assert row['passed']==352 and row['deadline_rejected'] and row['self_rebuild_identical']
        assert row['total']==row['route']+row['stamps']
    generations=data['generations']
    assert [g['winner']['total'] for g in generations]==[34,21,9,9]
    for prev,g in zip(generations,generations[1:]):
        parent=prev['winner']
        assert g['parent']==parent['mask']
        assert [k['mask']^g['parent'] for k in g['candidates']]==[1,2,4]
        for k in g['candidates']:
            assert data['builds'][str(k['mask'])]['total']==k['total']
        best=min([parent]+g['candidates'],key=lambda c:c['total'])
        assert best['mask']==g['winner']['mask']
    assert verify(recorded['events'])==recorded['summary']
    builds=[e for e in recorded['events'] if e['event']=='compile']
    assert all(e['output']=='lanterns(19) = 2' for e in builds)
    assert len({e['source_sha256'] for e in builds})==1
    assert all(e['instructions']==(17 if e['request']<25 else 5) for e in builds)
    assert len(builds)==28
    print('Verified all seven builds, three rounds of selection and 28 held-out builds.')


def build(reuse):
    WORK.mkdir(parents=True,exist_ok=True)
    if not reuse:
        programs()
        for job in ('late_run','eight_model','compiler_stamps','compiler_press','evo_moth','evo_lanterns'):
            args=['--site-brand'] if job=='compiler_press' else []
            print('Rendering',job,flush=True)
            run(sys.executable,'-B','film/'+job+'.py',*args)
    from evo_music import score,check,MIX
    from evo_cut import frame,typeset,SAMPLES
    from render import encode,preview
    score()
    check()
    typeset()
    def picture(t):
        i=round(t*FPS)
        if i%120==0: print(i,'of',FPS*SECONDS,flush=True)
        return frame(t)
    encode(MOVIE,MIX,SECONDS,picture,CAPS)
    preview(MOVIE,SECONDS,MOVIE.with_suffix('.jpg'),SAMPLES+[74.1])


def check_sound():
    streams=json.loads(check_output(['ffprobe','-v','error','-show_streams','-of','json',MOVIE]))['streams']
    vid,=[s for s in streams if s['codec_type']=='video']
    aud,=[s for s in streams if s['codec_type']=='audio']
    assert all(float(s['duration'])==SECONDS and float(s['start_time'])==0 for s in (vid,aud))
    assert (vid['width'],vid['height'],vid['avg_frame_rate'],int(vid['nb_frames']))==(1920,1080,'24/1',1800)
    assert (aud['sample_rate'],aud['channels'])==('48000',2)
    lines=''.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{word}\n\n'
                  for i,(a,b,_,word) in enumerate(CAPS,1))
    assert lines==MOVIE.with_suffix('.srt').read_text()
    pcm=check_output(['ffmpeg','-v','error','-i',MOVIE,'-vn','-ac','1','-ar','24000','-f','f32le','-'])
    samples=np.frombuffer(pcm,dtype='<f4')[:SECONDS*24000]
    assert len(samples)==SECONDS*24000
    band=signal.butter(3,(350,3600),btype='bandpass',fs=24000,output='sos')
    ref=signal.sosfilt(band,performance())
    sound=signal.sosfilt(band,samples)
    correlations=[]
    for a,b,_,words in LINES:
        part=slice(round(a*24000),round(b*24000))
        corr=np.corrcoef(sound[part],ref[part])[0,1]
        assert corr>.8,(a,words,corr)
        correlations.append(corr)
    print(len(CAPS),'caption cues and',len(LINES),'lines in sync. Lowest correlation',round(min(correlations),3))


def check_visuals():
    cap=cv.VideoCapture(str(MOVIE),cv.CAP_FFMPEG)
    pairs=[(.16,1.8),(1.89,3.97),(8.68,11.12),(12.15,14.86),(16.1,18.84),
           (20,22.17),(22.51,24.05),(24.49,25.99),(26.12,28.02),(29.16,32.66),
           (33.74,35.81),(36.38,39.86),(41.74,45.11),(47.95,49.88),
           (51.41,53.84),(54.5,56.15),(57.92,60.07),(61.91,62.43),(64,66.39),(67.42,69.32)]
    needed={round(t*FPS) for a,b in pairs for t in (a,b)}
    expected={round(t*FPS):n for t,n in [(62.,17),(62.36,5)]}
    brand={round(t*FPS) for t in (7,72)}
    images={}
    try:
        for i in range(FPS*SECONDS):
            ok,img=cap.read()
            assert ok and img.shape==(1080,1920,3),i
            if i in needed: images[i]=cv.resize(img[:890],(456,212),interpolation=cv.INTER_AREA)
            if i in brand:
                icon=img[235:516,493:786]
                assert np.count_nonzero((icon[:,:,2]>214)&(icon[:,:,1]<176)&(icon[:,:,0]<88))>12000
            if i in expected:
                row=img[624,np.rint((360+(np.arange(17)-8)*17)*(1920/720)).astype(int)]
                assert np.sum((row[:,2]>194)&(row[:,1]>130))==expected[i]
        assert not cap.read()[0] and img.max()<6
    finally:
        cap.release()
    for a,b in pairs:
        diff=cv.absdiff(images[round(a*FPS)],images[round(b*FPS)]).max(axis=-1)
        assert np.mean(diff>16)>.002,(a,b)
    print('Decoded 1,800 frames and verified both brand cards, the live change and',len(pairs),'motion intervals.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    options=parser.add_mutually_exclusive_group()
    options.add_argument('--check-only',action='store_true')
    options.add_argument('--reuse-frames',action='store_true')
    args=parser.parse_args()
    validate_data()
    if not args.check_only: build(args.reuse_frames)
    check_sound()
    check_visuals()
