"""Hill-climb Fire's ARM64 scalar loop choices on the small Levenshtein set.

Build variants in a private directory; never replace the installed compiler.
One neighbor changes one codegen decision. Keep legacy data for validation.
"""
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile

from levenshtein import BUILD, ROOT, build_fire, measure, prepare

CHOICES = {1: 'conditional increment', 2: 'rotated guard',
           4: 'in-place induction', 8: 'scaled addressing',
           16: 'conditional compare chains'}


def candidate(parent, source, mask):
    folder = parent / str(mask)
    folder.mkdir()
    text, count = re.subn(rb'(partial def loopPolicy\(\) : u64 := )[0-9]+',
                          lambda m: m[1] + str(mask).encode(), source)
    if count != 1:
        raise SystemExit('expected one loopPolicy definition')
    obj, compiler = folder / 'compiler.o', folder / 'compiler'
    with obj.open('wb') as output:
        subprocess.run([BUILD / 'firec', '--system'], input=text, stdout=output, check=True)
    subprocess.run(['/bin/sh', ROOT / 'bootstrap/link.sh', 'compiler', obj, compiler], check=True)
    return build_fire(folder, compiler)


def main():
    data = prepare('current')
    source = b'\n'.join(p.read_bytes() for p in sorted((ROOT / 'bootstrap').glob('*.fire')))
    with tempfile.TemporaryDirectory(dir=BUILD, prefix='tune-') as tmp:
        cache = {}
        # Start at both extremes. Some decisions interact: e.g. folding an
        # offset can free the register needed for a fused instruction.
        full = sum(CHOICES)
        for mask in (0, full):
            cache[mask] = candidate(Path(tmp), source, mask)
        seeds = measure(data, cache, 8)
        active = min(seeds, key=lambda m: median(seeds[m]))
        print(f'Seeds: 0 = {median(seeds[0]):.2f} ms, {full} = {median(seeds[full]):.2f} ms', flush=True)
        visited = set()
        while True:
            visited.add(active)
            options = [active] + [active ^ bit for bit in CHOICES if active ^ bit not in visited]
            if len(options) == 1:
                break
            for mask in options:
                if mask not in cache:
                    cache[mask] = candidate(Path(tmp), source, mask)
            times = measure(data, {mask: cache[mask] for mask in options}, len(options) * 2)
            scores = {mask: median(t) for mask, t in times.items()}
            print('  '.join(f'{k}: {v:.2f} ms' for k, v in scores.items()), flush=True)
            best = min(scores, key=scores.get)
            # Avoid chasing timing noise; confirm the best move head-to-head.
            if scores[best] >= scores[active] * .98:
                break
            check = measure(data, {best: cache[best], active: cache[active]}, 8)
            ratio = median(check[best]) / median(check[active])
            print(f'  {active} -> {best}: {CHOICES[active ^ best]}, confirmation {ratio:.3f}x time', flush=True)
            if ratio >= .98:
                break
            active = best
        print(f'Selected mask {active} from {len(cache)} builds; sources and installed compiler unchanged.')


if __name__ == '__main__':
    main()
