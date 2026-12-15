"""Rebuild, measure and screen the 45-second Fire compiler film offline."""
import argparse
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
from run_animated import OUT, programs, run
import compiler_trial as trial
import compiler_voice as voice
from voices import stamp

MOVIE=OUT/'Fire-Compiler.mp4'
SHOTS=('valley3d','late_run','eight_model','late_sort','compiler_press','compiler_stamps')
FPS,SECONDS=voice.FPS,voice.SECONDS


def check_results(data):
    if data['target']!='macos-arm64' or data['patch_sha256']!=trial.digest(trial.PATCH.read_bytes()):
        raise ValueError('Review the compiler patch and its target')
    before,after=(data['compilers'][v] for v in ('before','after'))
    if (before['object_sha256']==after['object_sha256'] or
            not all(c['self_rebuild_identical'] for c in (before,after))):
        raise ValueError('Expected two distinct compiler builds that each rebuild themselves')
    if (sum(group['cases'] for group in data['checks'].values())!=data['cases_per_compiler']
            or data['cases_per_compiler']<352 or 'cannot prove' not in data['guards']['rejected_both']):
        raise ValueError('Review the regression test results')
    for name,file,result,n in [('route','before_eight.fire','route(11) = 10',4),
                               ('stamps','stamps.fire','stamps(25) = 2',5)]:
        item=data[name]
        if (item['output']!=result or item['source_sha256']!=trial.digest((ROOT/'film'/file).read_bytes())
                or (len(item['before']),len(item['after']))!=(17,n)
                or (item['before_bytes'],item['after_bytes'])!=(68,4*n)):
            raise ValueError('Review the spoken results for '+name)
    old=data['route']['before']
    if not (old[12].startswith('str ') and old[13].startswith('ldr ')
            and old[12].split('[')[-1]==old[13].split('[')[-1]
            and data['route']['after'][2].startswith('csel ')):
        raise ValueError('The animated operations disagree with the compiled route')
    print(data['cases_per_compiler'],'cases per compiler. Both examples match the narration.',flush=True)


def build(reuse):
    WORK.mkdir(parents=True,exist_ok=True)
    voice.performance()
    check_results(trial.run())
    # The older scene and compositing helpers read these two archives on import.
    if not (OUT/'routes.json').exists():
        run(sys.executable,'-B','film/sim.py',WORK/'native')
    if not (OUT/'proof.json').exists():
        run(sys.executable,'-B','film/route.py')
    if not reuse:
        programs()
        for job in SHOTS:
            print('Rendering',job,flush=True)
            run(sys.executable,'-B','film/'+job+'.py')
    from compiler_music import MIX, score
    from compiler_picture import typeset, frame, SAMPLES
    from render import encode, preview
    typeset()
    score()
    def picture(t):
        n=round(t*FPS)
        if n%120==0: print('Compositing',n,'of',SECONDS*FPS,flush=True)
        return frame(t)
    encode(MOVIE,MIX,SECONDS,picture,voice.CAPS)
    preview(MOVIE,SECONDS,MOVIE.with_suffix('.jpg'),SAMPLES)


def check_sound():
    streams=json.loads(check_output(['ffprobe','-v','error','-show_streams','-of','json',MOVIE]))['streams']
    video,=[s for s in streams if s['codec_type']=='video']
    audio,=[s for s in streams if s['codec_type']=='audio']
    if any(float(s['start_time'])!=0 or float(s['duration'])!=SECONDS for s in (audio,video)):
        raise ValueError('Audio and video must cover the same 45 seconds')
    if (video['width'],video['height'],video['avg_frame_rate'],int(video['nb_frames']))!=(
            1920,1080,f'{FPS}/1',FPS*SECONDS):
        raise ValueError('Check picture dimensions and frame rate')
    if (int(audio['sample_rate']),audio['channels'])!=(48000,2):
        raise ValueError('Expected 48 kHz stereo')
    srt=''.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n'
                for i,(a,b,_,text) in enumerate(voice.CAPS,1))
    if MOVIE.with_suffix('.srt').read_text()!=srt:
        raise ValueError('Subtitle mismatch')
    raw=check_output(['ffmpeg','-v','error','-nostdin','-i',MOVIE,'-vn','-f','f32le','-'])
    mix=np.frombuffer(raw,'<f4').reshape(-1,2)[:SECONDS*48000]
    if len(mix)!=SECONDS*48000 or not np.isfinite(mix).all() or abs(mix).max()>=1:
        raise ValueError('Check duration and clipping')
    hz=voice.RATE
    band=signal.butter(3,(350,3600),fs=hz,btype='bandpass',output='sos')
    dry=signal.sosfilt(band,voice.performance())
    actual=signal.sosfilt(band,signal.resample_poly(mix.mean(axis=1),hz,48000))
    scores=[]
    for a,b,_,line in voice.LINES:
        region=slice(round(a*hz),round(b*hz))
        score=np.corrcoef(dry[region],actual[region])[0,1]
        if not score>.8: raise ValueError(f'Check the recording at {a}s for {line}')
        scores.append(score)
    print(len(scores),'voice cues in sync, minimum correlation',round(min(scores),3),
          'and',len(voice.CAPS),'matching captions.')


def check_frames(data):
    pairs=[(.14,3.19),(3.82,8.84),(10.8,11.71),(12.25,16.45),(17.4,19.4),
           (20.9,22.41),(24.36,27),(28,30.38),(31,33.22),(33.68,35.39),
           (35.7,37.5),(38.65,40.18),(41.8,44.80)]
    indices=[(round(a*FPS),round(b*FPS)) for a,b in pairs]
    needed={n for pair in indices for n in pair}
    bars={round(t*FPS):(name,version) for name,times in [('route',(16.75,32.95)),
          ('stamps',(38.75,40.17))] for t,version in zip(times,['before','after'])}
    images={}
    cap=cv.VideoCapture(str(MOVIE),cv.CAP_FFMPEG)
    try:
        for n in range(SECONDS*FPS):
            ok,img=cap.read()
            if not ok or img.shape!=(1080,1920,3): raise ValueError(f'Bad frame {n}')
            if n in needed:
                images[n]=cv.resize(img[:900],(480,225),interpolation=cv.INTER_AREA)
            if n in bars:
                name,version=bars[n]
                x,y,spacing=(360,319,20) if name=='route' else (554,302,13)
                cols=np.rint((x+(np.arange(17)-8)*spacing)*1920/720).astype(int)
                colors=img[round(y*1920/720),cols]
                filled=(colors[:,2]>195)&(colors[:,1]>130)
                if not np.array_equal(filled,np.arange(17)<len(data[name][version])):
                    raise ValueError(f'Incorrect instruction count at frame {n}')
        if cap.read()[0] or img.max()>6: raise ValueError('Check the fade to black')
    finally:
        cap.release()
    for a,b in indices:
        delta=cv.absdiff(images[a],images[b]).max(axis=-1)
        if np.mean(delta>18)<.002: raise ValueError(f'Check motion between frames {a} and {b}')
    print(SECONDS*FPS,'frames decoded.',len(indices),'motion checks and four instruction rows passed.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    options=parser.add_mutually_exclusive_group()
    options.add_argument('--reuse-frames',action='store_true',help='Use existing 3D renders')
    options.add_argument('--check-only',action='store_true',help='Verify the existing report and film offline')
    args=parser.parse_args()
    if not args.check_only: build(args.reuse_frames)
    results=json.loads(trial.OUTPUT.read_text())
    check_results(results)
    check_sound()
    check_frames(results)
    print(MOVIE)
