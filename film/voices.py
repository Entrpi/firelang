"""Dialogue edit for The Postman. Keep the dry stem so the film can render offline."""
from pathlib import Path
import subprocess
import sys
import numpy as np
import soundfile as sf
from scipy import signal

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / 'dist/in-this-town'
RATE, LENGTH = 24000, 85
N, P, A = 'bm_george', 'bf_emma', 'bm_lewis'
LINES = [
    (.55, 3.8, N, "In this town, there's a postman named Arthur."),
    (4, 7.45, N, "Arthur has been delivering the mail for thirty-seven years."),
    (7.6, 9.66, N, "He's never been particularly fast."),
    (9.95, 12.63, N, "In fact, he's getting considerably slower."),
    (13.18, 16.95, N, "And yet, every day, he finishes a little earlier."),
    (18.17, 19.87, P, "Have you been exercising?"),
    (20.56, 21.84, A, "God, no."),
    (22.84, 26.82, N, "You see, every evening, when Arthur goes to sleep…"),
    (27.74, 29.97, N, "his route goes to work."),
    (31.58, 34.92, N, "Every night, it tries something a little different."),
    (35.6, 37.38, N, "It remembers what works."),
    (38, 39.86, N, "And builds upon it."),
    (41.05, 43.59, N, "There are, of course, rules."),
    (44.91, 48.07, N, "Sometimes, getting better becomes rather difficult."),
    (48.4, 51.72, N, "Particularly when you've reached the top of the wrong hill."),
    (52.31, 55.41, N, "So it dusts off an old route…"),
    (55.91, 58.25, N, "and tries a different climb."),
    (59.39, 62.36, N, "What if the software we wrote could do the same?"),
    (62.98, 64.55, N, "Introducing Fire."),
    (64.81, 68.49, N, "A programming language with an experimental evolutionary compiler."),
    (68.92, 70.51, N, "Write what must be true."),
    (70.7, 73.94, N, "Let the compiler explore how to get there."),
    (76.63, 79.25, P, "What are you going to do with the rest of your day?"),
]


def stamp(t):
    m, ms = divmod(round(1000 * t), 60000)
    return f'00:{m:02}:{ms // 1000:02},{ms % 1000:03}'


def subtitles(path, lines):
    path.write_text(''.join(
        f'{i}\n{stamp(a)} --> {stamp(b)}\n{s}\n\n' for i,(a,b,_,s) in enumerate(lines, 1)))


def record(models, lines=LINES, seconds=LENGTH, stem=HERE/'art/dialogue.flac',
           srt=OUT/'The-Postman.srt', speed=.98):
    from kokoro_onnx import Kokoro
    engine = Kokoro(str(models / 'kokoro-v1.0.int8.onnx'), str(models / 'voices-v1.0.bin'))
    dry = np.zeros(RATE * seconds, 'f')
    for t, end, voice, text in lines:
        x, sr = engine.create(text.replace('…', '.'), voice=voice, lang='en-gb', speed=speed)
        assert sr == RATE
        nz = np.flatnonzero(np.abs(x) > .003)
        x = x[max(0, nz[0] - 700):nz[-1] + 1400]
        fit = len(x) / ((end - t - .05) * RATE)
        if fit > 1:
            raw = ['-f', 'f32le', '-ar', str(RATE), '-ac', '1']
            cmd = ['ffmpeg', '-v', 'error', *raw, '-i', '-', '-af', f'atempo={fit:.5f}', *raw, '-']
            x = np.frombuffer(subprocess.check_output(cmd, input=x.astype('f').tobytes()), 'f')
        x = signal.sosfilt(signal.butter(2, 72, fs=RATE, btype='high', output='sos'), x)
        x = .84 * np.tanh(x * .16 / np.sqrt(np.mean(x*x)))
        x[:100] *= np.linspace(0, 1, 100)
        x[-240:] *= np.linspace(1, 0, 240)
        print(f'{t:5.2f} - {t+len(x)/RATE:5.2f} | {max(1,fit):.2f}x | {text}')
        assert len(x) <= round((end-t)*RATE)
        dry[round(t*RATE):round(t*RATE)+len(x)] = x
    sf.write(stem, dry, RATE)
    srt.parent.mkdir(parents=True, exist_ok=True)
    subtitles(srt, lines)


if __name__ == '__main__':
    record(Path(sys.argv[1]))
