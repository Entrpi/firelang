"""Build Eleven Minutes Early with the saved postmaster performance, then check delivery."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import cv2 as cv
import numpy as np
import soundfile as sf

# An older cut also has folders named arthur and postmaster. Keep its frames intact.
ROOT = Path(__file__).resolve().parents[1]
scratch = Path(os.getenv('TOWN3D_WORK', ROOT/'.fire-build/town3d')).resolve()
if scratch in (ROOT/'.fire-build/animated', ROOT/'.fire-build/postman'):
    raise SystemExit('Choose a separate TOWN3D_WORK directory for this cut.')
os.environ['FILM_WORK'] = str(scratch)

from run_animated import OUT, WORK, programs, run, verify_search
from eleven import KNOCKS, LINES, SECONDS
from town_preview import FILM, preview
from town_voice import MIX, soundtrack
from voices import subtitles

FPS = 24


def assemble(reuse):
    print('Mixing the saved performance', flush=True)
    soundtrack()
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT/'routes.json').exists():
        verify_search()
    else:
        run(sys.executable, '-B', 'film/sim.py', WORK/'native')
    # The shared night module loads the route and proof archives on import.
    if not (OUT/'proof.json').exists():
        run(sys.executable, '-B', 'film/route.py')
    if not reuse:
        programs()
        atlas = WORK/'atlas'
        atlas.mkdir(exist_ok=True)
        run(os.environ['NANORENDER'], 'render', 'film/atlas.nr', '--anim', atlas,
            '--size', '1920x1080', '--samples', '24', '--fps', '12',
            '--ray-tracing', 'quick', '--frame-format', 'png')
        for name in ('valley3d', 'timepiece', 'perform3d', 'rounds3d', 'door3d'):
            print('Rendering', name, flush=True)
            run(sys.executable, '-B', f'film/{name}.py')
    run(sys.executable, '-B', 'film/town3d.py')


def check_picture():
    cap = cv.VideoCapture(str(FILM), cv.CAP_FFMPEG)
    pairs = {'valley': (24, 94), 'clock': (128, 212), 'Arthur': (276, 288),
             'map': (330, 396), 'postmaster': (804, 821), 'turn': (821, 844),
             'letter': (858, 919), 'door': (1043, 1060)}
    wanted = {i for pair in pairs.values() for i in pair}
    crops = {}
    n = FPS*SECONDS
    try:
        if cap.get(cv.CAP_PROP_FPS) != FPS:
            raise RuntimeError(f'Cannot open {FILM} at {FPS} fps')
        for i in range(n):
            ok, frame = cap.read()
            if not ok or frame.shape != (1080, 1920, 3):
                raise RuntimeError(f'Incorrect or missing frame {i}')
            if (1088 <= i <= 1125 or i in (0, n-1)) and frame.max() >= 6:
                raise RuntimeError(f'Expected black at frame {i}')
            if i in wanted:
                crops[i] = cv.cvtColor(frame[220:800, 520:1400], cv.COLOR_BGR2GRAY)
        if cap.read()[0]:
            raise RuntimeError('Extra frames after the fade')
    finally:
        cap.release()
    for shot, (a, b) in pairs.items():
        if cv.absdiff(crops[a], crops[b]).mean() < 2:
            raise RuntimeError(f'Check motion in {shot}, frames {a} and {b}')
    print(f'{n} frames at {FPS} fps. Motion and blackout checks passed.')


def check_audio(reference):
    streams = json.loads(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', FILM]))['streams']
    sound, = [s for s in streams if s['codec_type']=='audio']
    if (sound['channels'], int(sound['sample_rate']), float(sound['duration'])) != (2, 48000, SECONDS):
        raise RuntimeError('Expected a 55-second stereo mix at 48 kHz')
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', FILM, '-vn', '-f', 'f32le', '-'])
    mix, hz = sf.read(reference, dtype='float32')
    audio = np.frombuffer(raw, '<f4').reshape(-1, 2)[:len(mix)]
    if audio.shape != mix.shape or hz != 48000 or len(audio) != hz*SECONDS:
        raise RuntimeError('Incorrect decoded audio length')
    scores = []
    for a,b,_,line in LINES:
        region = slice(round(a*hz), round(b*hz))
        corr = np.corrcoef(audio[region].ravel(), mix[region].ravel())[0,1]
        if not corr >= .98:
            raise RuntimeError(f'Check the voice and timing at {a} seconds for {line}')
        scores.append(corr)
    print(f'{len(scores)} cues match the mix. Minimum correlation {min(scores):.5f}.')
    for t in KNOCKS:
        i = round((t-.09)*hz)
        hits = np.flatnonzero(np.abs(audio[i:i+9500]).max(axis=1)>.09)
        if not len(hits) or abs((i+hits[0])/hz-t) > .005:
            raise RuntimeError(f'Check the knock at {t} seconds')
        print('Knock at', round((i+hits[0])/hz,4))


def check(rebuild_mix):
    with tempfile.TemporaryDirectory() as tmp:
        srt = Path(tmp)/'check.srt'
        subtitles(srt, LINES+[(KNOCKS[0],45.91,None,'[Three knocks]')])
        if FILM.with_suffix('.srt').read_bytes() != srt.read_bytes():
            raise RuntimeError('Unexpected caption text or timing')
        reference = MIX
        if rebuild_mix:
            reference = Path(tmp)/'check.wav'
            soundtrack(reference)
        check_audio(reference)
        check_picture()
    print(FILM, flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--check-only', action='store_true', help='Check the MP4 and captions without rendering.')
    modes.add_argument('--reuse-frames', action='store_true', help='Mix and composite using the existing 3D renders.')
    args = parser.parse_args()
    if not args.check_only:
        WORK.mkdir(exist_ok=True, parents=True)
        assemble(args.reuse_frames)
    check(args.check_only)
    if not args.check_only:
        preview()
