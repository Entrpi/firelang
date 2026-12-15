"""Make, replay and check Eleven Minutes Early. Run from anywhere with Python 3.12."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import cv2 as cv
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'dist/in-this-town'
BASE=OUT/'Eleven-Minutes-Early.mp4'
FILM=OUT/'Eleven-Minutes-Early-Animated.mp4'
TURN=OUT/'Eleven-Minutes-Early-Cast.mp4'
WORK=Path(os.getenv('FILM_WORK',ROOT/'.fire-build/animated')).resolve()
os.environ['FILM_WORK']=str(WORK)


def programs():
    # Prefer explicit paths. Earlier production environments are also usable.
    for name in ('NANORENDER','ffmpeg','ffprobe'):
        tool=name.lower()
        options=[os.environ.get(name),shutil.which(tool)]
        if tool=='nanorender':
            options += sorted((ROOT/'.fire-build').glob('film.*/nanorender/zig-out/bin/nanorender'))
            options.append(ROOT.parent/'nanorender/zig-out/bin/nanorender')
        actual=next((Path(a).resolve() for a in options if a and os.access(a,os.X_OK)),None)
        if actual is None: raise SystemExit(f'Cannot locate {tool}')
        os.environ[name]=str(actual)
        print(tool,actual,flush=True)


def run(*args,cwd=ROOT):
    subprocess.run(args,check=True,cwd=cwd)


def verify_search():
    # sim.py writes dist relative to the current directory. Compare that fresh
    # trace before letting the cut read the preserved route archive.
    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        trial=Path(temp)
        for src in ['film','bootstrap','runtime','.fire-build/firec']:
            (trial/src).parent.mkdir(exist_ok=True)
            (trial/src).symlink_to(ROOT/src)
        run(sys.executable,'-B','film/sim.py',trial/'native',cwd=trial)
        result=trial/'dist/in-this-town/routes.json'
        if json.loads(result.read_text())!=json.loads((OUT/'routes.json').read_text()):
            raise RuntimeError('The newly computed routes disagree with this cut. Review postman.fire.')


def assemble():
    programs()
    verify_search()
    atlas=WORK/'atlas'
    atlas.mkdir(exist_ok=True)
    run(os.environ['NANORENDER'],'render','film/atlas.nr','--anim',atlas,
        '--size','1920x1080','--samples','24','--fps','12','--ray-tracing','quick','--frame-format','png')
    for name,options in [('rewind',[]),('cast',['--samples','32']),('animated',[]),('double_take',[])]:
        run(sys.executable,'-B','film/'+name+'.py',*options)
    palette=('fps=12,scale=640:-2:flags=lanczos,split[fr][a];[a]palettegen=max_colors=192:'
             'stats_mode=full[p];[fr][p]paletteuse=dither=bayer:bayer_scale=3')
    run('ffmpeg','-v','error','-y','-i',TURN,'-vf',palette,'-loop','0',TURN.with_suffix('.gif'))


def check():
    assert BASE.with_suffix('.srt').read_bytes()==FILM.with_suffix('.srt').read_bytes()
    for movie,n in [(FILM,1320),(TURN,144)]:
        cap=cv.VideoCapture(str(movie),cv.CAP_FFMPEG)
        assert cap.get(cv.CAP_PROP_FPS)==24
        samples={}
        for i in range(n):
            ok,im=cap.read()
            assert ok and im.shape==(1080,1920,3),(movie,i)
            if movie==FILM:
                if 1088<=i<=1125 or i==n-1 or i==0: assert im.max()<6
                if i in (276,282,292,804,820,844):
                    samples[i]=cv.cvtColor(im[250:772,600:1320],cv.COLOR_BGR2GRAY)
        assert not cap.read()[0]
        cap.release()
        if movie==FILM:
            for a,b in [(276,282),(282,292),(804,820),(820,844)]:
                assert cv.absdiff(samples[a],samples[b]).mean()>3
        print(movie.name,n,'frames at 24 fps')
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',FILM]))
    sound=next(s for s in probe['streams'] if s['codec_type']=='audio')
    assert sound['channels']==2 and int(sound['sample_rate'])==48000 and float(sound['duration'])==55
    def decode(movie):
        data=subprocess.check_output(['ffmpeg','-v','error','-i',movie,'-vn','-f','f32le',
                                      '-ac','2','-ar','48000','-'])
        return np.frombuffer(data,'<f4').reshape(-1,2)
    audio=decode(FILM)
    for t in (43.48,44.05,45.29):
        i=round((t-.09)*48000)
        onset=(i+np.where(abs(audio[i:i+9500]).max(axis=1)>.09)[0][0])/48000
        assert abs(onset-t)<.005
        print('knock',round(onset,4))
    print('Reference mix matches exactly' if np.array_equal(audio,decode(BASE)) else
          'Decoded audio differs from the reference. Check the encoder version and the mix.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only',action='store_true')
    args=parser.parse_args()
    WORK.mkdir(exist_ok=True,parents=True)
    if not args.check_only: assemble()
    check()
