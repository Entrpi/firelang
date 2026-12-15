"""Score a bounded set of ARM64 policies in a fresh, verified Fire checkout.

Invoke with /usr/bin/python3 -ISB tools/climb_trial.py 0 1 2 4.
Only policy IDs cross the trust boundary. No supplied code, scores or paths.
"""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
# Reviewed compiler, seed, build scripts, fixtures, mutation, tests and sandbox.
# A change to these inputs requires a separately reviewed challenge revision.
INPUTS = 'f47509b9b99df46079a56676221bf7cbd1c5c9d307c018160da8f512eb743095'
FIXED = (
    'bootstrap/build.sh', 'bootstrap/link.sh', 'bootstrap/seed.c',
    'bootstrap/console.tbd', 'bootstrap/build-cache.sh',
    'film/compiler_trial.py', 'film/evolution_trial.py', 'film/compiler_select.patch',
    'film/before_eight.fire', 'film/stamps.fire', 'tools/evolution.sb',
)


def git(*args, data=b''):
    env = dict(PATH='/usr/bin:/bin:/usr/sbin:/sbin', LC_ALL='C', HOME='/var/empty',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
               GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='')
    return subprocess.check_output(['/usr/bin/git', '--no-replace-objects', *args],
                                   cwd=ROOT, input=data, env=env, timeout=30)


def committed():
    """Resolve HEAD once. Read raw blobs directly, without filters or working edits."""
    objects = {}
    for entry in git('ls-tree', '-rz', 'HEAD', '--', 'bootstrap', *FIXED).split(b'\0'):
        if not entry:
            continue
        meta, path = entry.split(b'\t', 1)
        name = os.fsdecode(path)
        if name not in FIXED and not (name.startswith('bootstrap/') and
                                      name.count('/') == 1 and name.endswith('.fire')):
            continue
        mode, kind, oid = meta.split()
        if mode not in (b'100644', b'100755') or kind != b'blob':
            raise ValueError('expected regular committed trial inputs')
        objects[name] = oid
    if len(objects) != 46:
        raise ValueError('unexpected committed trial inputs')
    queries = b''.join(oid + b'\n' for oid in objects.values())
    blobs = io.BytesIO(git('cat-file', '--batch', data=queries))
    content = {}
    for name, oid in objects.items():
        returned, kind, size = blobs.readline().split()
        if returned != oid or kind != b'blob' or not 0 <= int(size) <= 1 << 20:
            raise ValueError('unexpected trial blob')
        content[name] = blobs.read(int(size))
        if blobs.read(1) != b'\n':
            raise ValueError('truncated trial blob')
    return content


def archived():
    """Also support an exported tree with no Git metadata."""
    for directory in ('bootstrap', 'tools', 'film'):
        if not stat.S_ISDIR((ROOT/directory).lstat().st_mode):
            raise ValueError('expected real trial input directories')
    names = [*FIXED, *(f'bootstrap/{p.name}' for p in (ROOT/'bootstrap').glob('*.fire'))]
    if len(names) != 46:
        raise ValueError('unexpected compiler source set')
    content = {}
    for name in names:
        with os.fdopen(os.open(ROOT/name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ValueError('expected regular trial inputs')
            data = f.read((1 << 20) + 1)
        content[name] = data
    return content


def snapshot():
    """Authenticate the exact bytes that will be used, before importing any of them."""
    content = committed() if os.path.lexists(ROOT/'.git') else archived()
    manifest = sha256()
    for name, data in sorted(content.items()):
        manifest.update(f'{sha256(data).hexdigest()}  {name}\n'.encode())
    if manifest.hexdigest() != INPUTS:
        raise ValueError('trial inputs changed; use a trusted revision of the challenge')
    return content


def score(root, content, masks):
    for directory in ('bootstrap', 'film', 'tmp'):
        (root/directory).mkdir()
    for name, data in content.items():
        path = root/('native.sb' if name == 'tools/evolution.sb' else name)
        path.write_bytes(data)

    # The trusted C seed builds its own compiler from the authenticated snapshot.
    # Neither the bootstrap nor the trial sees the user's credentials or caches.
    os.environ.clear()
    os.environ.update(PATH='/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin',
                      HOME=str(root), TMPDIR=str(root/'tmp'), LC_ALL='C',
                      FIRE_CACHE='0', FIRE_TRIAL_SANDBOX='1')
    subprocess.run(['/bin/sh', 'bootstrap/build.sh', '--seed'], cwd=root, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, timeout=120)

    # Reuse the native sandbox, fixed patch, self-rebuild, fallback checks,
    # postcondition rejection and instruction counter of the compiler experiment.
    sys.path.insert(0, str(root/'film'))
    import evolution_trial as trial
    compiler = trial.trial
    base = compiler.bundle(root/'bootstrap')
    sources = {key: (compiler.FILM/name).read_bytes()
               for key, (name, _) in trial.EXAMPLES.items()}
    tests = []
    for name, defs, cases, may_change in compiler.cases():
        src = (defs + '\n' + ''.join('#eval '+expr+'\n' for expr, _ in cases)).encode()
        expected = [f'{expr} = {value}' for expr, value in cases]
        tests.append((name, src, expected, not may_change))
    work = root/'.fire-build'/'climb'
    work.mkdir()
    patched = trial.changed_files(work, compiler.PATCH.read_bytes(), base)
    scores = {}
    for mask in masks:
        code = b''.join(trial.mutate(patched, mask).values()) if mask else base
        row = trial.evaluate(work/str(mask), mask, code, sources, tests)
        if not (row['passed'] == 352 and row['deadline_rejected'] and row['self_rebuild_identical']):
            raise RuntimeError('incomplete compiler validation')
        scores[str(mask)] = {k: row[k] for k in ('route', 'stamps', 'total', 'passed')}
    return scores


def main(args):
    if not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode:
        raise ValueError('invoke with /usr/bin/python3 -ISB')
    if args == ['--inputs']:
        snapshot()
        print(INPUTS)
        return
    if not 1 <= len(args) <= 8 or any(len(a) != 1 or a not in '01234567' for a in args):
        raise ValueError('expected one to eight policy IDs (0 through 7)')
    if len(set(args)) != len(args):
        raise ValueError('duplicate policy ID')
    if (platform.system(), platform.machine()) != ('Darwin', 'arm64'):
        raise ValueError('scoring requires native Apple Silicon macOS')
    content = snapshot()
    with tempfile.TemporaryDirectory(prefix='fire-climb.', dir='/private/tmp') as tmp:
        scores = score(Path(tmp), content, list(map(int, args)))
    print(json.dumps(dict(inputs=INPUTS, scores=scores), sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f'fire climb trial: {error}')
