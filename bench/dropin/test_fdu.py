"""Strict differential conformance suite for fdu (drop-in replacement for du)."""
import argparse
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


LINE_RE = re.compile(rb'^\d+\t.+\n$')


def resolve_bin(arg):
    path = Path(arg)
    if path.exists() or os.sep in arg:
        return path.resolve()
    found = shutil.which(arg)
    if not found:
        raise SystemExit(f'candidate binary not found: {arg}')
    return Path(found).resolve()


def find_ref_du():
    for name in ('/usr/bin/du', 'du'):
        found = shutil.which(name)
        if found:
            return Path(found).resolve()
    raise SystemExit('reference du binary not found')


def find_gnu_du(ref_du):
    gdu = shutil.which('gdu')
    if gdu:
        return Path(gdu).resolve()
    probe = subprocess.run([str(ref_du), '--version'], capture_output=True)
    if probe.returncode == 0 and b'GNU coreutils' in probe.stdout:
        return ref_du
    return None


def is_bsd_stock_du(candidate):
    stock = Path('/usr/bin/du')
    if sys.platform != 'darwin' or not stock.exists():
        return False
    return os.path.samefile(candidate, stock)


def make_env(empty_home):
    return {
        'PATH': '/usr/bin:/bin:/opt/homebrew/bin',
        'HOME': str(empty_home),
        'XDG_CONFIG_HOME': str(empty_home),
        'LC_ALL': 'C',
        'LANG': 'C',
    }


def run_tool(binary, args, cwd, env, stdin=b'', user=None):
    return subprocess.run(
        [str(binary), *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        timeout=30,
        user=user,
        group=user,
        extra_groups=None if user is None else [],
    )


def apparent_du_oracle(cwd, args):
    """GNU `du -b` where it is not installed: st_size of regular files and symlinks only (a
    directory adds nothing of its own, as in coreutils 9.4), each hard-linked file once."""
    summarize = False
    emit_all = False
    total = False
    max_depth = None
    paths = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == '-b':
            i += 1
        elif a == '-s':
            summarize = True
            i += 1
        elif a == '-a':
            emit_all = True
            i += 1
        elif a == '-c':
            total = True
            i += 1
        elif a == '-d':
            max_depth = int(args[i + 1])
            i += 2
        else:
            paths.append(a)
            i += 1
    if not paths:
        paths = ['.']
    if summarize:
        max_depth = 0

    seen_inodes = set()
    lines = []
    grand_total = 0

    def walk(fs_path, disp_path, depth):
        st = os.lstat(fs_path)
        if stat.S_ISDIR(st.st_mode):
            subtotal = 0
            with os.scandir(fs_path) as it:
                entries = sorted(it, key=lambda e: e.name)
            for entry in entries:
                child_disp = f'{disp_path}/{entry.name}' if disp_path != '.' else f'./{entry.name}'
                subtotal += walk(Path(entry.path), child_disp, depth + 1)
            if max_depth is None or depth <= max_depth:
                lines.append(f'{subtotal}\t{disp_path}\n'.encode())
            return subtotal
        inode = (st.st_dev, st.st_ino)
        if inode in seen_inodes:
            return 0
        seen_inodes.add(inode)
        size = st.st_size
        if emit_all and (max_depth is None or depth <= max_depth):
            lines.append(f'{size}\t{disp_path}\n'.encode())
        elif depth == 0:
            lines.append(f'{size}\t{disp_path}\n'.encode())
        return size

    for raw_arg in paths:
        target = cwd / raw_arg
        grand_total += walk(target, raw_arg, 0)
    if total:
        lines.append(f'{grand_total}\ttotal\n'.encode())
    return b''.join(lines)


def build_fixtures(root):
    (root / 'empty_dir').mkdir()

    tree = root / 'tree'
    tree.mkdir()
    (tree / 'small.txt').write_bytes(b'hello world!\n')
    (tree / 'exact4k.bin').write_bytes(b'A' * 4096)
    (tree / 'medium.bin').write_bytes(b'B' * 5000)
    (tree / 'zero.bin').write_bytes(b'')
    (tree / '.hidden').write_bytes(b'H' * 250)

    sub1 = tree / 'sub1'
    (sub1 / 'deep').mkdir(parents=True)
    (sub1 / 'a.dat').write_bytes(b'a' * 123)
    (sub1 / 'deep' / 'b.dat').write_bytes(b'b' * 9000)

    sub2 = tree / 'sub2'
    (sub2 / '.dotdir').mkdir(parents=True)
    (sub2 / '.dotdir' / 'c.dat').write_bytes(b'c' * 700)

    os.symlink('medium.bin', tree / 'sym_file')
    os.symlink('sub1', tree / 'sym_dir')
    os.symlink('does_not_exist_target', tree / 'broken_sym')

    hl_a = root / 'hl_a'
    hl_b = root / 'hl_b'
    hl_same = root / 'hl_same'
    hl_a.mkdir()
    hl_b.mkdir()
    hl_same.mkdir()
    (hl_a / 'shared.bin').write_bytes(b'S' * 6000)
    os.link(hl_a / 'shared.bin', hl_b / 'shared_link.bin')
    (hl_b / 'own.bin').write_bytes(b'O' * 300)
    (hl_same / 'one.bin').write_bytes(b'X' * 7000)
    os.link(hl_same / 'one.bin', hl_same / 'two.bin')

    # Names linked at several levels: which one gets the size depends on the traversal order.
    hl_deep = root / 'hl_deep'
    (hl_deep / 'x' / 'y').mkdir(parents=True)
    (hl_deep / 'z').mkdir()
    for i in range(12):
        (hl_deep / f'f{i}').write_bytes(b'L' * (4096 * (i + 1)))
        os.link(hl_deep / f'f{i}', hl_deep / 'x' / f'g{i}')
        os.link(hl_deep / f'f{i}', hl_deep / 'x' / 'y' / f'h{i}')
        os.link(hl_deep / f'f{i}', hl_deep / 'z' / f'k{i}')

    links = root / 'links'
    (links / 'a' / 'b').mkdir(parents=True)
    (links / 'a' / 'b' / 'data').write_bytes(b'D' * 10000)
    os.symlink('../..', links / 'a' / 'b' / 'up')
    os.symlink('.', links / 'a' / 'self')
    os.symlink('a/b/data', links / 'to_file')
    os.symlink('../tree', links / 'to_tree')
    os.symlink('../empty_dir', links / 'to_empty')

    odd = root / 'odd names'
    odd.mkdir()
    for name in ('sp ace', 'new\nline', '-dash', '[b]', 'back\\slash', 'caf\xe9', '...', '.x'):
        (odd / name).write_bytes(b'o' * 77)

    (root / 'patterns').write_bytes(b'*.bin  \n\nsub1\n')
    (root / 'list0').write_bytes(b'tree/sub1\0hl_a\0tree\0')


# Every GNU option fdu has, run on each of GNU_ROOTS. Units are explicit because the macOS
# default differs from GNU's; the plain default is compared with the host's own du above.
GNU_FLAGS = [
    ['-k'], ['-k', '-a'], ['-k', '-c'], ['-k', '-s'], ['-k', '-S'], ['-k', '-S', '-a'], ['-k', '-l'],
    ['-k', '-l', '-a'], ['-k', '-x'], ['-k', '-P'], ['-k', '-D'], ['-k', '-H'], ['-k', '-0'], ['-k', '-0', '-a'],
    ['-k', '--total'], ['-k', '--all'], ['-k', '--summarize'], ['-k', '--separate-dirs'],
    ['-k', '--count-links'], ['-k', '--one-file-system'], ['-k', '--null'], ['-k', '--no-dereference'],
    ['-k', '-L'], ['-k', '-L', '-a'], ['-k', '-L', '-l'], ['-k', '--dereference', '-c'],
    ['-m'], ['-m', '-a'], ['-h'], ['-h', '-a'], ['-h', '-a', '-l'], ['--si', '-a'], ['--human-readable'],
    ['-b'], ['-b', '-a'], ['--bytes', '-c'], ['--apparent-size', '-k', '-a'], ['--apparent-size', '-h', '-a'],
    ['--inodes'], ['--inodes', '-a'], ['--inodes', '-S'], ['--inodes', '-c', '-h'], ['--inodes', '-b'],
    ['--inodes', '-BkB'], ['--inodes', '-a', '-BMiB'], ['--inodes', '-BM'],
    ['-B', '1'], ['-B1000'], ['-B', '1K', '-a'], ['-BK'], ['-BM', '-a'], ['-BMB'], ['-BkB'], ['-BKiB'], ['-Bk'],
    ['-B', '3KB'], ['-B', '0x400'], ['-B', '02000'], ['-B', 'human-readable', '-a'], ['-B', 'si', '-a'],
    ['--block-size=G'], ['--block-size=512', '-a'], ['--block-size', '100'],
    ['-hk', '-a'], ['-kh', '-a'], ['-hb'], ['-kb'],
    ['-k', '-d0'], ['-k', '-d', '1'], ['-k', '-d1', '-a'], ['-k', '--max-depth=1'], ['-k', '--max-depth', '2'],
    ['-k', '-t', '10K'], ['-k', '-t', '-10K'], ['-k', '-a', '-t4097'], ['-k', '-a', '--threshold=12KB'],
    ['-k', '-a', '--threshold=-4096'], ['-k', '-a', '-t', '0'],
    ['-k', '-a', '--exclude=*.bin'], ['-k', '-a', '--exclude', 'sub1'], ['-k', '-a', '--exclude=tree/sub1'],
    ['-k', '-a', '--exclude=sub1/deep'], ['-k', '-a', '--exclude=*/deep/*'], ['-k', '-a', '--exclude=[a-m]*'],
    ['-k', '-a', '--exclude=[!a-z]*'], ['-k', '-a', '--exclude=[[:digit:][:upper:]]*'], ['-k', '-a', '--exclude=?ub[12]'],
    ['-k', '-a', '--exclude=\\[b\\]'], ['-k', '-a', '--exclude=['], ['-k', '-a', '--exclude=[]b]*'],
    ['-k', '-a', '--exclude=**a**'], ['-k', '-a', '--exclude=*'], ['-k', '-a', '--exclude=.*', '--exclude=f1*'],
    ['-k', '-a', '-X', 'patterns'], ['-k', '-a', '--exclude-from=patterns'], ['-k', '-a', '--exclude=tree'],
    ['-kac'], ['-ksc'], ['-kS', '-c'], ['--app', '-k'], ['--sum', '-k'], ['--sep', '-k'],
]
GNU_ROOTS = [
    ['tree'], ['hl_deep'], ['hl_a', 'hl_b'], ['tree/sub1', 'tree', 'tree/sub1/deep'], ['hl_deep/x', 'hl_deep'],
    ['hl_deep/f3', 'hl_deep', 'hl_deep/z/k3'], ['tree/', 'tree//'], ['links'], ['links/to_tree', 'tree'],
    ['./odd names'], ['empty_dir'], ['empty_dir//', 'hl_a/'], ['links/to_empty/'], ['tree/small.txt', 'tree/small.txt'],
]
# Exit status and stdout only: the messages differ in the program name and some details.
GNU_ERRORS = [
    ['-s', '-a', 'tree'], ['-s', '-d', '1', 'tree'], ['-dx', 'tree'], ['-d', '1K', 'tree'], ['-d'], ['--max-depth'],
    ['-t', '-0', 'tree'], ['-t', 'x', 'tree'], ['-t', '1Y', 'tree'], ['-B', 'foo', 'tree'], ['-B0', 'tree'],
    ['-B', '99999999Y', 'tree'], ['--s', 'tree'], ['--total=3', 'tree'], ['-q', 'tree'], ['--exclude'],
    ['-X', 'no_such_file', 'tree'], ['--files0-from=list0', 'tree'], ['--files0-from=no_such_file'],
    ['-kD', 'tree/broken_sym'], ['-kL', 'tree/broken_sym', 'hl_a'], ['-kaL', 'tree'], ['-k', '', 'hl_a'],
    ['-k', 'nope', 'hl_a', 'nope2'],
]
# How GNU du picks a unit when no option does. Linux only: fdu reads /proc/self/environ.
UNIT_ENVIRONMENTS = [
    {}, {'POSIXLY_CORRECT': '1'}, {'POSIXLY_CORRECT': ''}, {'DU_BLOCK_SIZE': '1'}, {'BLOCK_SIZE': 'human-readable'},
    {'BLOCKSIZE': '512'}, {'BLOCKSIZE': 'junk'}, {'BLOCKSIZE': 'junk', 'POSIXLY_CORRECT': '1'},
    {'DU_BLOCK_SIZE': 'junk', 'BLOCK_SIZE': '1'}, {'DU_BLOCK_SIZE': 'M', 'BLOCK_SIZE': '1'},
    {'BLOCK_SIZE': '1K', 'POSIXLY_CORRECT': '1'}, {'NOT_BLOCK_SIZE': '1'},
]


def run_gnu_cases(candidate, gnu_du, work, env):
    """Every option on every root, against GNU du. On Linux both list a directory in readdir
    order, so the output has to match line for line, including which name of a hard-linked file
    gets its size. On other systems GNU du may order entries differently, so lines are sorted."""
    exact = sys.platform.startswith('linux')

    def check(args, cwd=work, more_env=None, stdin=b'', out_only=False, user=None, exe=candidate):
        e = {**env, **(more_env or {})}
        ref = run_tool(gnu_du, args, cwd, e, stdin, user)
        cand = run_tool(exe, args, cwd, e, stdin, user)
        label = f'GNU {args} {more_env or ""}'
        if cand.returncode != ref.returncode:
            raise AssertionError(f'{label}: exit {cand.returncode}, expected {ref.returncode}; {cand.stderr!r} {ref.stderr!r}')
        if bool(cand.stderr) != bool(ref.stderr):
            raise AssertionError(f'{label}: stderr {cand.stderr!r}, expected like {ref.stderr!r}')
        a, b = cand.stdout, ref.stdout
        if not exact:
            a, b = sorted(a.split(b'\n')), sorted(b.split(b'\n'))
        if a != b:
            raise AssertionError(f'{label}: stdout mismatch\nexpected={ref.stdout!r}\ngot     ={cand.stdout!r}')
        return 1

    passed = 0
    for flags in GNU_FLAGS:
        for roots in GNU_ROOTS if exact else GNU_ROOTS[:1]:
            passed += check([*flags, *roots])
    for args in GNU_ERRORS:
        passed += check(args)
    passed += check(['-k', '--files0-from=list0'])
    passed += check(['-k', '-s', '--files0-from=-'], stdin=b'hl_a\0tree\0hl_a')
    passed += check(['-k', '-a', '-X', '-', 'tree'], stdin=b'*.dat\nsmall*')
    passed += check(['-k', '--', 'tree'])
    passed += check(['tree', '-k', '-a'])
    if not exact:
        return passed

    for extra in UNIT_ENVIRONMENTS:
        for args in (['tree'], ['-a', 'tree'], ['-k', 'tree'], ['--apparent-size', '-a', 'tree'], ['--inodes', 'tree']):
            passed += check(args, more_env=extra)
    for args in (['tree', '-a'], ['-a', '--', 'tree', '-k'], ['-a', '--exclude=[^s]*', 'tree/sub1'], ['-a', '--exclude=[!s]*', 'tree/sub1']):
        passed += check(args, more_env={'POSIXLY_CORRECT': '1'})

    # Above 10,000 entries GNU du goes by inode, unless the filesystem is tmpfs or a network one.
    large = work.parent / 'large'
    large.mkdir()
    for i in range(10100):
        name = large / f'{i * 7919 % 10007:05d}{i}'
        if i % 101 == 5:
            name.mkdir()
        elif i % 10 == 7:
            os.link(last, name)
        else:
            name.write_bytes(b'l' * (i % 3))
            last = name
    for args in (['-k', '-a', 'large'], ['-k', 'large'], ['-k', '-a', '-L', '--exclude=*3', 'large']):
        passed += check(args, cwd=work.parent)

    # Output that cannot be written.
    for args in (['tree'], ['-a', 'large'], ['--version'], ['nope']):
        for redirect in ('> /dev/full', '>&-'):
            codes = [subprocess.run(['sh', '-c', f'exec "$0" "$@" {redirect}', str(tool), *args], cwd=work.parent, env=env, stderr=subprocess.DEVNULL).returncode
                     for tool in (gnu_du, candidate)]
            if codes[0] != codes[1]:
                raise AssertionError(f'{args!r} {redirect}: exit {codes[1]}, expected {codes[0]}')
            passed += 1

    # Paths longer than PATH_MAX: both open directories relative to their parents.
    deep = work.parent / 'deep'
    here = os.open('.', os.O_RDONLY)
    try:
        deep.mkdir()
        os.chdir(deep)
        for level in range(130):
            name = f'{level:03d}' + 'x' * 97
            os.mkdir(name)
            os.chdir(name)
            Path('f').write_bytes(b'z' * (level * 50))
    finally:
        os.fchdir(here)
        os.close(here)
    passed += check(['-k', 'deep'], cwd=work.parent)
    passed += check(['-k', '-a', '-c', 'deep/'], cwd=work.parent)

    # A directory without search permission, one without read permission. Root ignores both.
    denied = work.parent / 'denied'
    for name in ('no_read', 'no_search', 'fine'):
        (denied / name / 'sub').mkdir(parents=True)
        (denied / name / 'file').write_bytes(b'p' * 5000)
    exe = work.parent / 'candidate'
    shutil.copy(candidate, exe)
    for path in (work.parent, exe):
        path.chmod(0o755)
    (denied / 'no_read').chmod(0o311)
    (denied / 'no_search').chmod(0o644)
    try:
        user = 65534 if os.geteuid() == 0 else None
        for args in (['-k', 'denied'], ['-k', '-a', 'denied'], ['-s', '-k', 'denied/no_read', 'denied/no_search']):
            passed += check(args, cwd=work.parent, user=user, exe=exe)
    finally:
        for name in ('no_read', 'no_search'):
            (denied / name).chmod(0o755)
    return passed


def verify_tab_lines(data, label):
    if not data:
        return
    for line in data.splitlines(keepends=True):
        if not LINE_RE.match(line):
            raise AssertionError(f'{label}: expected <size>\\t<path>\\n, got line {line!r}')


def compare_outputs(cand_out, ref_out, sort_mode, label):
    verify_tab_lines(cand_out, label)
    if sort_mode == 'exact':
        if cand_out != ref_out:
            raise AssertionError(f'{label}: stdout mismatch\nexpected={ref_out!r}\ngot     ={cand_out!r}')
        return
    if sort_mode == 'sorted':
        if sorted(cand_out.splitlines(keepends=True)) != sorted(ref_out.splitlines(keepends=True)):
            raise AssertionError(f'{label}: sorted lines mismatch\nexpected={ref_out!r}\ngot     ={cand_out!r}')
        return
    if sort_mode == 'sorted-then-total':
        c_lines = cand_out.splitlines(keepends=True)
        r_lines = ref_out.splitlines(keepends=True)
        if not c_lines or not r_lines or c_lines[-1] != r_lines[-1] or not c_lines[-1].endswith(b'\ttotal\n'):
            raise AssertionError(f'{label}: total line mismatch\nexpected={r_lines[-1:]!r}\ngot     ={c_lines[-1:]!r}')
        if sorted(c_lines[:-1]) != sorted(r_lines[:-1]):
            raise AssertionError(f'{label}: body lines mismatch\nexpected={ref_out!r}\ngot     ={cand_out!r}')
        return
    raise ValueError(f'unknown sort_mode: {sort_mode}')


def run_suite(candidate):
    ref_du = find_ref_du()
    gnu_du = find_gnu_du(ref_du)
    bsd_stock = is_bsd_stock_du(candidate)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work = root / 'work'
        home = root / 'home'
        work.mkdir()
        home.mkdir()
        build_fixtures(work)
        env = make_env(home)

        posix_cases = [
            ('default tree', ['tree'], work, 'sorted'),
            ('default cwd', [], work / 'hl_a', 'sorted'),
            ('-s tree', ['-s', 'tree'], work, 'exact'),
            ('-s empty_dir', ['-s', 'empty_dir'], work, 'exact'),
            ('-s zero file', ['-s', 'tree/zero.bin'], work, 'exact'),
            ('-k tree', ['-k', 'tree'], work, 'sorted'),
            ('-s -k tree', ['-s', '-k', 'tree'], work, 'exact'),
            ('-a tree', ['-a', 'tree'], work, 'sorted'),
            ('-a -k tree', ['-a', '-k', 'tree'], work, 'sorted'),
            ('-c tree', ['-c', 'tree'], work, 'sorted-then-total'),
            ('-s -c multi', ['-s', '-c', 'tree', 'empty_dir'], work, 'exact'),
            ('-c -k hardlink dirs', ['-c', '-k', 'hl_a', 'hl_b'], work, 'exact'),
            ('-d 0 tree', ['-d', '0', 'tree'], work, 'exact'),
            ('-d 1 tree', ['-d', '1', 'tree'], work, 'sorted'),
            ('-d 2 tree', ['-d', '2', 'tree'], work, 'sorted'),
            ('-d 1 -c tree', ['-d', '1', '-c', 'tree'], work, 'sorted-then-total'),
            ('multi-path args', ['-s', 'tree', 'empty_dir', 'tree/small.txt'], work, 'exact'),
            ('hardlink dedup dir order ab', ['-s', 'hl_a', 'hl_b'], work, 'exact'),
            ('hardlink dedup dir order ba', ['-s', 'hl_b', 'hl_a'], work, 'exact'),
            ('hardlink dedup same dir', ['-s', 'hl_same'], work, 'exact'),
            ('hardlink dedup file args', ['-s', 'hl_a/shared.bin', 'hl_b/shared_link.bin'], work, 'exact'),
            ('symlink dir not followed', ['-s', 'tree/sym_dir'], work, 'exact'),
            ('symlink file not followed', ['-s', 'tree/sym_file'], work, 'exact'),
            ('broken symlink ok', ['-s', 'tree/broken_sym'], work, 'exact'),
        ]

        if sys.platform.startswith('linux'):
            posix_cases = [(label, args, cwd, 'exact') for label, args, cwd, _ in posix_cases]

        passed = 0
        for label, args, cwd, sort_mode in posix_cases:
            ref = run_tool(ref_du, args, cwd, env)
            if ref.returncode != 0 or ref.stderr:
                raise RuntimeError(f'reference du failed on {label}: rc={ref.returncode} err={ref.stderr!r}')
            cand = run_tool(candidate, args, cwd, env)
            if cand.returncode != 0 or cand.stderr:
                raise AssertionError(f'{label}: expected rc=0, empty stderr; got rc={cand.returncode}, err={cand.stderr!r}')
            compare_outputs(cand.stdout, ref.stdout, sort_mode, label)
            passed += 1

        error_cases = [
            ('missing path', ['does_not_exist'], work, False),
            ('partial missing path', ['-s', 'tree', 'does_not_exist', 'empty_dir'], work, True),
            ('invalid flag', ['--nonexistent-du-flag-xyz', 'tree'], work, False),
        ]
        for label, args, cwd, allow_partial in error_cases:
            ref = run_tool(ref_du, args, cwd, env)
            cand = run_tool(candidate, args, cwd, env)
            if ref.returncode <= 0 or cand.returncode <= 0:
                raise AssertionError(f'{label}: expected rc > 0, got ref={ref.returncode}, cand={cand.returncode}')
            if not cand.stderr:
                raise AssertionError(f'{label}: expected non-empty stderr on error')
            if allow_partial:
                compare_outputs(cand.stdout, ref.stdout, 'exact', label)
            elif cand.stdout:
                raise AssertionError(f'{label}: expected empty stdout on error, got {cand.stdout!r}')
            passed += 1

        # `-b` is GNU only.
        b_cases = [
            ('-b tree default walk', ['-b', 'tree'], work, 'sorted'),
            ('-b -s tree', ['-b', '-s', 'tree'], work, 'exact'),
            ('-b -a tree', ['-b', '-a', 'tree'], work, 'sorted'),
            ('-b -s hardlink ab', ['-b', '-s', 'hl_a', 'hl_b'], work, 'exact'),
            ('-b -s hardlink ba', ['-b', '-s', 'hl_b', 'hl_a'], work, 'exact'),
            ('-b -s hardlink same', ['-b', '-s', 'hl_same'], work, 'exact'),
            ('-b -a sub1', ['-b', '-a', 'tree/sub1'], work, 'sorted'),
            ('-b -d 1 tree', ['-b', '-d', '1', 'tree'], work, 'sorted'),
            ('-b -s -c multi', ['-b', '-s', '-c', 'hl_a', 'hl_b', 'tree/sym_dir'], work, 'exact'),
        ]

        # Validate Python apparent-bytes oracle against exact invariants even when skipped for BSD du.
        oracle_ab = apparent_du_oracle(work, ['-b', '-s', 'hl_a', 'hl_b'])
        oracle_ba = apparent_du_oracle(work, ['-b', '-s', 'hl_b', 'hl_a'])
        ab_map = {p: int(sz) for sz, p in (ln.split('\t') for ln in oracle_ab.decode().splitlines())}
        ba_map = {p: int(sz) for sz, p in (ln.split('\t') for ln in oracle_ba.decode().splitlines())}
        assert ab_map == {'hl_a': 6000, 'hl_b': 300}
        assert ba_map == {'hl_b': 6000 + 300, 'hl_a': 0}
        oracle_same = apparent_du_oracle(work, ['-b', '-s', 'hl_same'])
        assert oracle_same == b'7000\thl_same\n'
        oracle_sym = apparent_du_oracle(work, ['-b', '-s', 'tree/sym_dir'])
        assert oracle_sym == f"{os.lstat(work / 'tree/sym_dir').st_size}\ttree/sym_dir\n".encode()

        if bsd_stock and gnu_du is None:
            print(f'NOTE: candidate is macOS stock /usr/bin/du (lacks GNU -b); skipped {len(b_cases)} GNU -b cases '
                  '(enforced via Python GNU-du -b oracle for fdu and all other candidates).')
        else:
            for label, args, cwd, sort_mode in b_cases:
                if gnu_du is not None:
                    ref = run_tool(gnu_du, args, cwd, env)
                    if ref.returncode != 0 or ref.stderr:
                        raise RuntimeError(f'reference gdu failed on {label}: rc={ref.returncode} err={ref.stderr!r}')
                    expected_out = ref.stdout
                else:
                    expected_out = apparent_du_oracle(cwd, args)
                cand = run_tool(candidate, args, cwd, env)
                if cand.returncode != 0 or cand.stderr:
                    raise AssertionError(f'{label}: expected rc=0, empty stderr; got rc={cand.returncode}, err={cand.stderr!r}')
                compare_outputs(cand.stdout, expected_out, sort_mode, label)
                passed += 1

        if gnu_du is not None and not bsd_stock:
            passed += run_gnu_cases(candidate, gnu_du, work, env)

    print(f'test_fdu: {passed}/{passed} checks passed for {candidate}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', help='Path or name of candidate du/fdu binary')
    args = parser.parse_args()
    run_suite(resolve_bin(args.candidate))


if __name__ == '__main__':
    main()
