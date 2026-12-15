"""Render a 16:9 chart of three Fire backends from one archived timing run."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import re

import numpy as np
from evo_identity import lockup
from PIL import Image, ImageDraw, ImageFont


STEM = Path(__file__).resolve().parents[1] / 'dist/in-this-town/Fire-Backends'
S = 3
WIDTH, HEIGHT = 1600, 900
IVORY = '#fff1da'
GOLD = '#f3bf78'
FLAME = '#ff7925'
BRASS = '#c8af89'


def extract(log):
    text = log.read_text()
    hardware, system = text.partition(', checked')[0].split(', ')
    if not ('1 warm-up + 12 rotated rounds; all distances checked.' in text and
            'warm buffers; includes packing, dispatch, wait and readback; excludes pipeline setup.' in text):
        raise ValueError('Unexpected timing method')
    legacy = text.split('\nlegacy: ', 1)[1]
    words, pairs, cells, total, minimum = [
        int(s.replace(',', '')) for s in re.findall(r'[0-9][0-9,]*', legacy.splitlines()[0])]
    if (words, pairs, cells, total, minimum) != (88, 7656, 455965030, 2908328, 7):
        raise ValueError('Unexpected legacy corpus')
    rows = []
    for tag, label in [('Fire scalar', 'Scalar CPU'), ('Fire NEON', 'SIMD CPU'), ('Fire+Metal', 'GPU')]:
        pattern = r'^' + re.escape(tag) + r'\s+median\s+([\d.]+) ms\s+range \[([\d.]+), ([\d.]+)\] ms'
        match, = re.findall(pattern, legacy, flags=re.M)
        mid, low, high = map(float, match)
        if not 0 < low <= mid <= high:
            raise ValueError('Invalid range for ' + tag)
        rows.append(dict(label=label, backend=tag, median_ms=mid, min_ms=low, max_ms=high))
    return dict(program='Fire Levenshtein distance', dataset='legacy', words=words, ordered_pairs=pairs,
                cells=cells, distance_sum=total, min_distance=minimum, every_distance_checked=True,
                hardware=hardware, system=system, warmups=1, rotated_rounds=12,
                comparison='Three backends running the same checked program.',
                gpu_timing='Warm buffers. Includes packing, dispatch, wait and readback. Excludes pipeline setup.',
                results=rows)


@lru_cache
def font(style, size):
    name, index = {'title': ('Baskerville', 0),
                   'regular': ('Avenir Next', 5), 'bold': ('Avenir Next', 2)}[style]
    return ImageFont.truetype(name + '.ttc', size*S, index=index)


def render(data):
    # A dark matte with a little reflected orange at the ends of the frame.
    y, x = np.ogrid[0:HEIGHT, 0:WIDTH]
    light = np.exp(-((x-1470)/430)**2-((y-20)/285)**2)
    light += .42*np.exp(-((x-390)/550)**2-((y-540)/380)**2)
    rgb = [9, 8, 7] + light[..., None]*[24, 10, 2]
    im = Image.fromarray(np.rint(rgb).astype('uint8')).resize((WIDTH*S, HEIGHT*S))
    draw = ImageDraw.Draw(im)

    def label(x, y, content, size, face='regular', fill=IVORY, align='left'):
        f = font(face, size)
        l, t, r, b = f.getbbox(content)
        X = x*S - {'left': l, 'right': r, 'center': (l+r)//2}[align]
        Y = y*S - (t+b)//2
        if X+l < 0 or X+r > WIDTH*S or Y+t < 0 or Y+b > HEIGHT*S:
            raise ValueError('Label exceeds frame: ' + content)
        draw.text((X,Y), content, fill=fill, font=f)

    def rule(x1, y1, x2, y2, color, width=1):
        draw.line((x1*S, y1*S, x2*S, y2*S), fill=color, width=round(width*S))

    label(80, 100, 'One program. Three backends.', 88, 'title')
    name=lockup(90*S)
    im.paste(name,(1516*S-name.width,101*S-name.height//2),name)
    label(83, 201, f"Levenshtein distance   ·   Legacy dataset   ·   {data['ordered_pairs']:,} ordered pairs"
                   f"   ·   {data['hardware']}", 37, fill=GOLD)
    rule(84, 258, 1516, 258, '#674325', 1.5)

    origin, scale = 390, 3.78
    for v in range(0, 201, 50):
        a = round(origin + v*scale)
        rule(a, 304, a, 629, '#795c3f' if not v else '#3e3022', 1.5)
        label(a, 660, str(v) if v < 200 else '200 ms', 29, fill=BRASS, align='center')

    for i, (record, color) in enumerate(zip(data['results'], ['#d6bf99', GOLD, FLAME], strict=True)):
        mid = record['median_ms']
        if not 0 < mid < 214:
            raise ValueError('Review axis scale for the new run')
        cy = 342 + 125*i
        x0, x1 = S*origin, round(S*(origin + scale*mid))
        # Half-open pixel intervals preserve a zero baseline and proportional areas.
        draw.rectangle((x0, (cy-20)*S, x1-1, (cy+20)*S-1), fill=color)
        label(84, cy, record['label'], 48, 'bold')
        value_color = FLAME if i == 2 else IVORY
        label(1436, cy-13, f'{mid:.2f}', 62, 'bold', value_color, 'right')
        label(1516, cy-7, 'ms', 41, 'regular', value_color, 'right')
        low, high = record['min_ms'], record['max_ms']
        label(1516, cy+34, f'Range {low:.2f}–{high:.2f}', 27, fill=BRASS, align='right')

    rule(84, 710, 1516, 710, '#674325', 1.5)
    label(84, 769, f"Median of {data['rotated_rounds']} timed rounds after one warm-up. Every distance checked.",
          35, 'bold')
    label(84, 830, 'GPU timing includes packing through readback with warm buffers. Pipeline setup excluded.',
          32, fill='#decaac')
    return im.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, help='Refresh the saved data from a benchmark log')
    args = parser.parse_args()
    data_path = STEM.with_suffix('.json')
    data = extract(args.results) if args.results else json.loads(data_path.read_text())
    chart = render(data)
    STEM.parent.mkdir(parents=True, exist_ok=True)
    if args.results:
        data_path.write_text(json.dumps(data, indent=2) + '\n')
    chart.save(STEM.with_suffix('.png'), optimize=True)
