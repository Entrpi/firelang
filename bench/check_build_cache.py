#!/usr/bin/env python3
"""Check that `fire build` on a Mac reuses an unchanged program, and never a stale one.

The launcher runs in a private copy whose compiler notes each start. Every step says whether
the compiler must run, whether the output must be replaced, and what the program must print.

Run it after bootstrap/build.sh. Other systems have no build cache, so it does nothing there.
"""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
# A buffer needs the heap runtime, so these programs also test how it is found and linked.
ONE = 'def f(n: u64) : u64 := let b := buffer(5); if n < len(b) then get(b, n) + 3 else 0\n#eval f(1)\n'
TWO = ONE.replace('3', '4')


def install(root):
    """A copy of the launcher, with a compiler that writes one line for each start."""
    (root / '.fire-build').mkdir(parents=True)
    shutil.copy(ROOT / 'firec', root)
    shutil.copytree(ROOT / 'bootstrap', root / 'bootstrap')
    shutil.copytree(ROOT / 'runtime', root / 'runtime')
    (root / 'bench').mkdir()
    shutil.copy(ROOT / 'bench/levenshtein.m', root / 'bench')
    compiler = root / '.fire-build/firec'
    compiler.write_text(f'#!/bin/sh\necho start >> "{root}/starts"\nexec "{ROOT}/.fire-build/firec" "$@"\n')
    compiler.chmod(0o700)


def scenario(work, edit=None):
    root, project = work / 'fire', work / 'my project'
    install(root)
    if edit:
        path, old, new = edit
        text = (root / path).read_text()
        assert text.count(old) == 1, f'the planted fault no longer applies: {old}'
        (root / path).write_text(text.replace(old, new))
    project.mkdir()
    source, out, starts = project / 'p.fire', project / 'p', root / 'starts'
    source.write_text(ONE)
    env = {k: v for k, v in os.environ.items() if k not in ('FIRE_CACHE', 'MACOSX_DEPLOYMENT_TARGET', 'SDKROOT')}

    def step(name, prints, compiles, replaces, *options, code=0, **extra):
        starts.write_text('')
        before = out.stat().st_ino if out.exists() else None
        r = subprocess.run([root / 'firec', 'build', source, '-o', out, *options], env={**env, **extra},
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        assert r.returncode == code, f'{name}: {r}'
        assert bool(starts.read_text()) == compiles, f'{name}: the compiler {"did not run" if compiles else "ran"}'
        assert (out.stat().st_ino != before) == replaces, f'{name}: the output was {"kept" if replaces else "replaced"}'
        printed = subprocess.run([out], capture_output=True, text=True, timeout=60).stdout
        assert printed == prints, f'{name}: printed {printed!r}'

    def append(path, text):
        with open(path, 'a') as f:
            f.write(text)

    step('first build', 'f(1) = 3\n', True, True)
    step('nothing changed', 'f(1) = 3\n', False, False)
    source.write_text('-- a comment\n' + ONE)
    step('a comment', 'f(1) = 3\n', True, False)
    step('after the comment', 'f(1) = 3\n', False, False)
    source.write_text(TWO)
    step('a real change', 'f(1) = 4\n', True, True)
    source.write_text(TWO.replace('n < len(b)', 'n <= len(b)'))
    step('a proof that fails', 'f(1) = 4\n', True, False, code=1)
    step('it fails again', 'f(1) = 4\n', True, False, code=1)
    source.write_text(TWO)
    step('the change undone', 'f(1) = 4\n', False, False)
    step('another profile', 'f(1) = 4\n', True, True, '--release')
    step('the first profile', 'f(1) = 4\n', True, True)
    step('no cache', 'f(1) = 4\n', True, True, FIRE_CACHE='0')
    step('another deployment target', 'f(1) = 4\n', True, True, MACOSX_DEPLOYMENT_TARGET='15.0')
    step('the first target', 'f(1) = 4\n', True, True)
    append(out, 'x')
    step('a changed output', 'f(1) = 4\n', True, True)
    out.unlink()
    step('a missing output', 'f(1) = 4\n', True, True)
    out.write_text('#!/bin/sh\necho planted\n')
    step('a planted output', 'f(1) = 4\n', True, True)
    for receipt in (root / '.fire-build/cache').glob('*.ok'):
        append(receipt, 'x\n')
    step('a changed receipt', 'f(1) = 4\n', True, True)
    step('unchanged again', 'f(1) = 4\n', False, False)
    for path in ('runtime/os.c', 'runtime/heap.h', 'bootstrap/link.sh', 'bootstrap/build-cache.sh', '.fire-build/firec', 'firec'):
        append(root / path, '\n')
        step(f'a change in {path}', 'f(1) = 4\n', True, True)
        step(f'unchanged after {path}', 'f(1) = 4\n', False, False)


# Each of these launchers must fail the steps above.
FAULTS = {
    'the pattern of 0.0.3': ('firec', '    :build::darwin*)', '    build::darwin*)'),
    'the root of 0.0.3': ('bootstrap/link.sh', '[ "$prepared" = --prepared ] || root=', 'root='),
    'the output is not compared': ('bootstrap/build-cache.sh', '/dev/fd/3 /dev/fd/4 "$compiler"', '/dev/fd/3 "$compiler"'),
    'the source is not compared': ('bootstrap/build-cache.sh', '/dev/fd/3 /dev/fd/4 "$compiler"', '/dev/fd/4 "$compiler"'),
    'the compiler is not compared': ('bootstrap/build-cache.sh', '/dev/fd/3 /dev/fd/4 "$compiler"', '/dev/fd/3 /dev/fd/4'),
    'the target is not compared': ('bootstrap/build-cache.sh', '${HOSTTYPE-}:${MACOSX_DEPLOYMENT_TARGET-}:', '${HOSTTYPE-}:'),
    'the profile is not compared': ('bootstrap/build-cache.sh', '$digest-$profile-$optimization.ok', '$digest.ok'),
}


def main():
    if platform.system() != 'Darwin':
        print('SKIP: only the Mac launcher has a build cache')
        return
    with tempfile.TemporaryDirectory(prefix='fire-build-cache-') as tmp:
        scenario(Path(tmp).resolve() / 'right')
        for number, (name, edit) in enumerate(FAULTS.items()):
            try:
                scenario(Path(tmp).resolve() / str(number), edit)
            except AssertionError as error:
                print(f'noticed: {name} ({str(error)[:90]})')
            else:
                sys.exit(f'FAIL: not noticed: {name}')
    print('PASS: an unchanged program is reused, and a stale one never')


if __name__ == '__main__':
    main()
