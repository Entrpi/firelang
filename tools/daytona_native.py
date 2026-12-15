"""Smoke-test the supplied x64 Fire builds on private, disposable Daytona VMs.

uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' python -I -B tools/daytona_native.py

Append --os linux or --os windows to run just one target. --grid also checks
grid.fire against each local grid.o and times the prelinked grid executable.
Supply DAYTONA_API_KEY or enter it at the hidden prompt. Stdout and
.fire-build/x64/daytona.json contain
only the sanitized report. A pass requires confirmed sandbox destruction.
"""
import argparse
from contextlib import chdir
import getpass
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import signal
from statistics import median
import sys
import tempfile
import time
import warnings

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / '.fire-build' / 'x64'
TARGETS = {'linux': 'daytona-small', 'windows': 'windows-small'}
CHUNK = 768 * 1024
RING = ['next(6, 8) = 7', 'next(7, 8) = 0']
# Source order: dataset, pairs, cells, checked sum.
GRID_CASES = (('current', 2556, 44238515, 554324), ('legacy', 7656, 455965030, 2908328))
GRID_ROUNDS = 3
# The Windows Z3 wheel depends on the x64 Visual C++ runtime. Keep it
# app-local on the guest; do not install software or change its system PATH.
VC_RUNTIME = ('msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')


def inputs(system, grid=False):
    # Only the fixed allowlist may cross the boundary. Reference objects stay local.
    folder = BUILD / system
    binaries = (('firec.exe', 'ring.exe', 'libz3.dll', *VC_RUNTIME) if system == 'windows'
                else ('firec', 'ring', 'libz3.so'))
    files = [ROOT / 'examples' / 'ring.fire', ROOT / 'examples' / 'broken.fire', BUILD / 'compiler.fire']
    files.extend(folder / name for name in binaries)
    objects = (folder / 'ring.o', folder / 'compiler.o')
    if grid:
        files.extend((BUILD / 'grid.fire', folder / ('grid.exe' if system == 'windows' else 'grid')))
        objects += (folder / 'grid.o',)
    for path in (*files, *objects):
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            raise ValueError('invalid build input')
    return ({p.name: p.read_bytes() for p in files},
            [sha256(p.read_bytes()).hexdigest() for p in objects])


def toolbox_read(call, *args, **kwargs):
    # Retry transient toolbox startup failures, never creation, writes or native runs.
    from daytona.v0 import DaytonaError
    for attempt in range(5):
        try:
            return call(*args, **kwargs)
        except DaytonaError as exc:
            if exc.status_code not in (502, 503, 504) or attempt == 4:
                raise
            time.sleep(2 ** attempt)


def powershell(script):
    return ('powershell.exe -NoProfile -NonInteractive -Command "'
            "$ErrorActionPreference='Stop'; " + script + '"')


def upload(box, windows, name, data):
    if windows:
        # The pinned SDK's high-level method uses bulk-upload even for one file.
        return box.fs._api_client.upload_file(path=name, file=(name, data), _request_timeout=30.0)
    box.fs.upload_file(data, name, timeout=30)


def upload_checked(box, windows, cwd, name, data):
    # A gateway timeout can arrive after the file was saved. Check the
    # exact destination before retrying; never repeat an ambiguous write.
    for attempt in range(3):
        try:
            return upload(box, windows, name, data)
        except Exception as exc:
            status = getattr(exc, 'status_code', None) or getattr(exc, 'status', None)
            if status not in (502, 503, 504):
                raise
            probe = (powershell(f"if (Test-Path -LiteralPath '{name}') {{'present'}} else {{'absent'}}")
                     if windows else f'test -e {name} && echo present || echo absent')
            reply = toolbox_read(box.process.exec, probe, cwd=cwd, timeout=10)
            if reply.exit_code != 0:
                raise
            if reply.result.strip() == 'present':
                verify_hashes(box, windows, cwd, [name], [sha256(data).hexdigest()])
                return
            if reply.result.strip() != 'absent' or attempt == 2:
                raise


def upload_large(box, windows, cwd, name, data):
    compressed = gzip.compress(data, compresslevel=1, mtime=0)
    parts = []
    for start in range(0, len(compressed), CHUNK):
        part = f'{name}.{len(parts)}.part'
        upload_checked(box, windows, cwd, part, compressed[start:start + CHUNK])
        parts.append(part)
    if windows:
        command = powershell(
            '[Environment]::CurrentDirectory=$PWD.Path; $buf=[IO.MemoryStream]::new(); '
            f'for ($i=0; $i -lt {len(parts)}; $i++) {{'
            f"$p=[IO.File]::ReadAllBytes(('{name}.{{0}}.part' -f $i)); "
            '$buf.Write($p,0,$p.Length)}; $buf.Position=0; '
            '$gz=[IO.Compression.GzipStream]::new($buf,[IO.Compression.CompressionMode]::Decompress); '
            f"$out=[IO.File]::Create('{name}'); "
            'try {$gz.CopyTo($out)} finally {$out.Dispose(); $gz.Dispose(); $buf.Dispose()}')
    else:
        command = f"cat {' '.join(parts)} | gzip -dc > {name}"
    if box.process.exec(command, cwd=cwd, timeout=30).exit_code != 0:
        raise ValueError('assembly failed')


def verify_hashes(box, windows, cwd, names, expected):
    if windows:
        paths = ','.join(f"'{name}'" for name in names)
        command = powershell(f'(Get-FileHash -LiteralPath {paths} -Algorithm SHA256).Hash')
    else:
        command = 'sha256sum ' + ' '.join(names)
    result = toolbox_read(box.process.exec, command, cwd=cwd, timeout=20)
    actual = [line.partition(' ')[0].lower() for line in result.result.splitlines()]
    if result.exit_code != 0 or actual != expected:
        raise ValueError('checksum mismatch')


def grid_sample(output, backend):
    # Buffering can move traces ahead of stdout. Both streams retain source order.
    traces, sums = [], []
    for line in output.splitlines():
        (traces if line.startswith('pairs:') else sums).append(line)
    if sums[:2] != ['middle(0) = 20', 'middle(1) = 30']:
        raise ValueError('slice output mismatch')
    sums = sums[2:]
    if len(traces) != len(GRID_CASES) or len(sums) != len(GRID_CASES):
        raise ValueError('grid output mismatch')
    sample = {}
    for (name, pairs, cells, total), trace, line in zip(GRID_CASES, traces, sums, strict=True):
        match = re.fullmatch(
            rf'pairs: n={pairs} cells={cells} requested={backend} used={backend} ns=([1-9][0-9]{{0,19}})',
            trace)
        if not match or not line.endswith(f' = {total}'):
            raise ValueError('grid output mismatch')
        sample[name] = int(match[1])
    return sample


def benchmark_grid(run, record):
    timings = record['grid_median_ms'] = {}
    for backend in ('scalar', 'simd'):
        samples = []
        for i in range(GRID_ROUNDS + 1):
            stage = f'grid {backend} ' + (f'round {i}' if i else 'warm-up')
            sample = grid_sample(run(stage, 'grid', ' 2>&1', backend=backend), backend)
            if i:
                samples.append(sample)
        timings[backend] = {name: median(s[name] for s in samples) / 1_000_000
                            for name, *_ in GRID_CASES}
    record.update(slice_output=True, grid_output=True, grid_rounds=GRID_ROUNDS)


def stage_files(box, system, files, record, first_name):
    # Use a small, fixed-name first upload to locate the Windows work directory.
    windows = system == 'windows'
    record['stage'] = 'toolbox startup'
    cwd = toolbox_read(box.get_user_home_dir)
    record['stage'] = 'verify platform'
    if windows:
        # Older Windows PowerShell may lack RuntimeInformation. In that case
        # read the machine architecture, not that of a potentially WOW64 shell.
        probe = powershell(
            '[Environment]::OSVersion.Platform.ToString(); '
            "if ('System.Runtime.InteropServices.RuntimeInformation' -as [type]) {"
            '[Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()} '
            "elseif ([Environment]::GetEnvironmentVariable('PROCESSOR_ARCHITECTURE','Machine') -eq 'AMD64') {'X64'}")
        platform = ['Win32NT', 'X64']
    else:
        probe, platform = 'uname -sm', ['Linux x86_64']
    result = toolbox_read(box.process.exec, probe, cwd=cwd, timeout=15)
    if result.exit_code != 0 or result.result.splitlines() != platform:
        raise ValueError('wrong platform')
    record.update(os=system, arch='x86_64')

    if windows:
        record['stage'] = 'check system runtime'
        probe = powershell("@('msvcp140.dll','vcruntime140.dll','vcruntime140_1.dll') | "
                           "Where-Object { !(Test-Path -LiteralPath (Join-Path ([Environment]::SystemDirectory) $_)) }")
        result = toolbox_read(box.process.exec, probe, cwd=cwd, timeout=15)
        if result.exit_code == 0:
            record['missing_system_runtime'] = [n for n in VC_RUNTIME if n in result.result.splitlines()]

    record['stage'] = 'source upload'
    first = upload(box, windows, first_name, files[first_name])
    if windows:
        # Relative uploads may land in the work directory instead of the profile.
        # Never interpolate the provider's path into a shell command.
        record['stage'] = 'locate upload'
        parent = PureWindowsPath(first.path).parent
        for directory in (str(parent) if parent.is_absolute() else None, cwd):
            probe = toolbox_read(box.process.exec, f'cmd.exe /d /c "type {first_name} >nul"', cwd=directory, timeout=8)
            if probe.exit_code == 0:
                cwd = directory
                break
        else:
            raise ValueError('upload not found')
    for name, data in files.items():
        if name == first_name:
            continue
        record['stage'] = 'upload ' + name
        if len(data) > CHUNK:
            upload_large(box, windows, cwd, name, data)
        else:
            upload_checked(box, windows, cwd, name, data)
    record['stage'] = 'verify uploads'
    verify_hashes(box, windows, cwd, files, [sha256(data).hexdigest() for data in files.values()])
    return cwd


def exercise(box, system, files, expected, record):
    windows = system == 'windows'
    grid = 'grid.fire' in files
    cwd = stage_files(box, system, files, record, 'ring.fire')
    # The pinned Linux wheel ships an unversioned file with a versioned SONAME.
    executables = 'firec ring grid' if grid else 'firec ring'
    setup = f'chmod 700 {executables} && ln -s libz3.so libz3.so.4.13'
    if not windows and box.process.exec(setup, cwd=cwd, timeout=8).exit_code != 0:
        raise ValueError('runtime setup failed')

    def run(stage, program, args='', code=0, timeout=30, *, backend=None):
        record['stage'] = stage
        # cmd redirection preserves binary stdout; PowerShell pipelines may transcode it.
        if windows:
            # No spaces before &&: cmd's set would include them in the value.
            env = f'set FIRE_BACKEND={backend}&&set FIRE_TRACE=1&&' if backend else ''
            command = f'cmd.exe /d /c "{env}.\\{program}.exe{args}"'
        else:
            env = f'FIRE_BACKEND={backend} FIRE_TRACE=1 ' if backend else ''
            command = f'LD_LIBRARY_PATH=. {env}./{program}{args}'
        response = box.process.exec(command, cwd=cwd, timeout=timeout)
        if response.exit_code != code:
            record['exit_code'] = int(response.exit_code)
            if windows and response.exit_code & 0xffffffff == 0xc0000135:
                record['loader_error'] = 'DLL not found'
            raise ValueError('unexpected exit code')
        return response.result

    if run('run ring', 'ring').splitlines() != RING:
        raise ValueError('output mismatch')
    record['ring_output'] = True
    run('check ring', 'firec', ' --check < ring.fire')
    record['check_ring'] = True
    error = run('reject broken', 'firec', ' --check < broken.fire 2>&1', code=1)
    if 'cannot prove addition fits u64' not in error:
        raise ValueError('unexpected diagnostic')
    record['reject_broken'] = True
    run('compile ring', 'firec', ' < ring.fire > out.o')
    run('compile compiler', 'firec', ' --system < compiler.fire > self.o', timeout=90)
    checks = [('out.o', 'ring_sha256_match'), ('self.o', 'compiler_sha256_match')]
    if grid:
        run('check grid', 'firec', ' --check < grid.fire')
        record['check_grid'] = True
        run('compile grid', 'firec', ' < grid.fire > grid.o')
        checks.append(('grid.o', 'grid_sha256_match'))
    for (name, key), digest in zip(checks, expected, strict=True):
        record['stage'] = key
        verify_hashes(box, windows, cwd, [name], [digest])
        record[key] = True
    if grid:
        benchmark_grid(run, record)


def failure_reason(message):
    # Only these labels, never provider messages, commands, paths or identifiers.
    for label, terms in (
        ('access or tier restriction', ('tier', 'not enabled', 'not allowed', 'forbidden', 'permission', 'not authorized', 'does not have access')),
        ('capacity or placement', ('no available', 'no suitable', 'no runner', 'capacity', 'placement', 'region', 'unavailable runner')),
        ('network policy', ('network', 'firewall', 'egress')),
        ('resource limit', ('quota', 'insufficient', 'resource limit', 'balance')),
        ('snapshot', ('snapshot', 'image')),
        ('timeout', ('timeout', 'timed out', 'deadline')),
        ('virtual machine startup', ('boot', 'hypervisor', 'virtual machine', 'vm start')),
        ('unexpected exit code', ('exit code',)),
        ('checksum mismatch', ('checksum mismatch',)),
        ('unexpected output', ('wrong platform', 'output mismatch', 'unexpected diagnostic')),
    ):
        if any(term in message.lower() for term in terms):
            return label
    return 'unspecified'


def check_one(client, system, files, expected, record, *, test=exercise):
    from daytona.v0 import CreateSandboxFromSnapshotParams, DaytonaError
    owner = secrets.token_hex(16)
    name = 'fire-native-' + owner
    settings = CreateSandboxFromSnapshotParams(
        snapshot=TARGETS[system], name=name, labels={'fire-native': owner}, public=False,
        network_block_all=True, auto_stop_interval=2, auto_delete_interval=0, ttl_minutes=6)
    record.update(status='failed', stage='create', cleanup='unconfirmed')
    box = None
    try:
        box = client.create(settings, timeout=150 if system == 'windows' else 95)
        record['stage'] = 'verify isolation'
        if (box.public is not False or box.network_block_all is not True or
                box.auto_delete_interval != 0 or not box.auto_destroy_at):
            raise ValueError('isolation or expiry missing')
        test(box, system, files, expected, record)
        record.update(status='passed', stage='complete')
    except Exception as exc:
        record['error'] = type(exc).__name__
        record['reason'] = failure_reason(str(exc))
        # The generated Windows upload API uses status rather than status_code.
        http = exc.status_code if isinstance(exc, DaytonaError) else getattr(exc, 'status', None)
        if type(http) is int and 100 <= http <= 599:
            record['http'] = http
            if box is None and http in (401, 403, 422, 429):
                record['cleanup'] = 'create rejected'
    finally:
        # Never retry an ambiguous create. Only recover a VM with *both* our
        # fresh name and our ownership label, and wait for actual destruction.
        try:
            if box is None and record['cleanup'] == 'unconfirmed':
                try:
                    candidate = client.get(name, request_timeout=10)
                    if candidate.name == name and candidate.labels.get('fire-native') == owner:
                        box = candidate
                        reason = getattr(box, 'error_reason', None)
                        if isinstance(reason, str) and reason and failure_reason(reason) != 'unspecified':
                            record['reason'] = failure_reason(reason)
                except DaytonaError as exc:
                    if exc.status_code == 404:
                        record['cleanup'] = 'not found after failure'
            if box is not None:
                box.delete(wait=True, timeout=60)
                record['cleanup'] = 'destroyed'
        except Exception:
            record['cleanup'] = 'unconfirmed'


def check(targets, report, grid=False, *, load=inputs, test=exercise):
    key = os.environ.pop('DAYTONA_API_KEY', '')
    os.environ.clear()
    os.environ['PATH'] = '/usr/bin:/bin'
    # SDK 2.12 resolves this variable when constructing the root client's v0 namespace.
    os.environ['DAYTONA_V0_API_URL'] = 'https://app.daytona.io/api'
    builds = {}
    for system in targets:
        report['stage'] = 'local inputs: ' + system
        builds[system] = load(system, grid)
    report['stage'] = 'SDK setup'
    if version('daytona') != '2.12.0':
        raise ValueError('unexpected SDK version')
    from daytona import Daytona, DaytonaConfig
    report['stage'] = 'authentication'
    if not key and sys.stdin.isatty():
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            key = getpass.getpass('Daytona API key (hidden): ').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,256}', key):
        print('Set DAYTONA_API_KEY or run in a terminal for hidden input.', file=sys.stderr)
        return
    report['stage'] = 'native verification'
    client = Daytona(DaytonaConfig(api_key=key, otel_enabled=False))
    try:
        for system, (files, expected) in builds.items():
            record = report['results'][system] = {}
            if sys.stderr.isatty():
                print(f'{system} x64: starting the sandbox and running checks…', file=sys.stderr)
            check_one(client.v0, system, files, expected, record, test=test)
            if sys.stderr.isatty():
                print(f"{system} x64: {record['status']}; cleanup: {record['cleanup']}", file=sys.stderr)
            if record.get('http') == 401 or record['cleanup'] == 'unconfirmed':
                break
    finally:
        client.close()
    if all(r['status'] == 'passed' and r['cleanup'] == 'destroyed' for r in report['results'].values()):
        report.update(status='passed', stage='complete')


def main(*, build=BUILD, load=inputs, test=exercise):
    cli = argparse.ArgumentParser(description='Verify native Fire builds in private x64 Daytona sandboxes.')
    cli.add_argument('--os', choices=TARGETS, help='check just one OS (default: both)')
    if load is inputs:
        cli.add_argument('--grid', action='store_true', help='also verify and benchmark checked scalar and SIMD grids')
    args = cli.parse_args()
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    report = dict(status='failed', stage='setup', results={})
    try:
        # Keep SDK dotenv discovery out of the checkout.
        with tempfile.TemporaryDirectory(dir='/tmp', prefix='fire-native-') as work, chdir(work):
            check([args.os] if args.os else TARGETS, report, getattr(args, 'grid', False), load=load, test=test)
    except (KeyboardInterrupt, EOFError):
        report.update(status='failed', reason='cancelled')
    except Exception as exc:
        report.update(status='failed', reason=failure_reason(str(exc)))
    if any(r.get('cleanup') == 'unconfirmed' for r in report['results'].values()):
        print('Cleanup unconfirmed. Check Daytona for a pending sandbox (6 min TTL requested).', file=sys.stderr)
    text = json.dumps(report, indent=2) + '\n'
    # Atomic replacement, never follow a pre-existing report symlink.
    if build.resolve() != build:
        raise ValueError('invalid build directory')
    build.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=build) as work:
        path = Path(work) / 'daytona.json'
        path.write_text(text, encoding='ascii')
        os.replace(path, build / 'daytona.json')
    print(text, end='', flush=True)
    return int(report['status'] != 'passed')


def cli(**kwargs):
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        sys.exit(main(**kwargs))
    except (KeyboardInterrupt, EOFError):
        sys.exit('Cancelled. Check for any pending sandbox (6 min TTL requested).')
    except Exception:
        sys.exit('Check stopped; could not finish the sanitized report.')


if __name__ == '__main__':
    cli()
