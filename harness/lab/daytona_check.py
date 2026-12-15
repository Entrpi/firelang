"""Re-run the checked Fire Code search with disposable Daytona v0 Wasm workers.

uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' python -I -B harness/lab/daytona_check.py
"""
import argparse
import base64
import getpass
import gzip
import hashlib
import json
import logging
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

from daytona import Daytona, DaytonaConfig
from daytona.v0 import CreateSandboxFromSnapshotParams, DaytonaError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lab
import archive
import policy

TARGETS = {'linux': 'daytona-small', 'win32': 'windows-small'}
FLAGS = '--permission --no-addons --max-old-space-size=32'
# Only needed if the snapshot lacks a Node runtime with the permission API.
# Pinned to https://nodejs.org/dist/v24.14.1/SHASUMS256.txt. No guest downloads.
NODE = {
    'win32': ('win-x64/node.exe', '58e74bf02fc5bbacc41dcb8bef089961cd5bddd37830b87784e4fc624d145d1f'),
    'x86_64': ('node-v24.14.1-linux-x64.tar.xz', '84d38715d449447117d05c3e71acd78daa49d5b1bfa8aacf610303920c3322be'),
    'aarch64': ('node-v24.14.1-linux-arm64.tar.xz', '71e427e28b78846f201d4d5ecc30cb13d1508ca099ef3871889a1256c7d6f67e'),
}


def toolbox_read(call, *args, **kwargs):
    # A started VM can briefly return a gateway error while its toolbox starts.
    # Only repeat reads and the pure, permission-restricted Wasm computation.
    for attempt in range(5):
        try:
            return call(*args, **kwargs)
        except DaytonaError as exc:
            if exc.status_code not in (502, 503, 504) or attempt == 4:
                raise
            time.sleep(2 ** attempt)


def windows_upload(box, name, data):
    # The pinned SDK's high-level upload_file calls /files/bulk-upload even
    # for one file. Use its generated /files/upload-v2 API for Windows VMs.
    try:
        return box.fs._api_client.upload_file(path=name, file=(name, data), _request_timeout=30.0)
    except Exception as exc:
        if getattr(exc, 'status', None):
            raise DaytonaError('single-file upload failed', status_code=exc.status) from None
        raise


def windows_node(box, home, data, expected, record):
    # Keep the VM offline and avoid sending a 90 MB executable in one request.
    compressed = gzip.compress(data, compresslevel=1, mtime=0)
    chunk = 768 * 1024
    parts = range(0, len(compressed), chunk)
    for i, start in enumerate(parts):
        record['stage'] = f'runtime upload part {i + 1}'
        windows_upload(box, f'fire-node-{i}.part', compressed[start:start + chunk])
    record['stage'] = 'runtime assembly'
    command = (
        'powershell.exe -NoProfile -NonInteractive -Command "'
        "$ErrorActionPreference='Stop'; [Environment]::CurrentDirectory=$PWD.Path; "
        "$buf=[IO.MemoryStream]::new(); "
        f"for ($i=0; $i -lt {len(parts)}; $i++) {{"
        "$part=[IO.File]::ReadAllBytes(('fire-node-{0}.part' -f $i)); "
        "$buf.Write($part,0,$part.Length)}; "
        f"if ($buf.Length -ne {len(compressed)}) {{exit 11}}; "
        "$buf.Position=0; "
        "$gz=[IO.Compression.GzipStream]::new($buf,[IO.Compression.CompressionMode]::Decompress); "
        "$out=[IO.File]::Create('fire-node.exe'); "
        "try {$gz.CopyTo($out)} catch {exit 12} finally {$out.Dispose(); $gz.Dispose()}; "
        f"if ((Get-FileHash fire-node.exe -Algorithm SHA256).Hash -ne '{expected}') "
        '{exit 13}"')
    code = box.process.exec(command, cwd=home, timeout=30).exit_code
    if code != 0:
        record['stage'] = {11: 'runtime length', 12: 'runtime decompress',
                           13: 'runtime checksum'}.get(code, 'runtime assembly')
        raise ValueError('runtime assembly failed')
    return '.\\fire-node.exe'


def runtime(box, system, home, record):
    record['stage'] = 'runtime probe'
    probe = toolbox_read(box.process.exec, f'node {FLAGS} -p "process.platform"', cwd=home, timeout=8)
    if probe.exit_code == 0 and probe.result.strip() == system:
        return 'node'
    arch = 'win32' if system == 'win32' else box.process.exec('uname -m', cwd=home, timeout=5).result.strip()
    name, expected = NODE[arch]
    record['stage'] = 'runtime download and checksum'
    with urllib.request.urlopen('https://nodejs.org/dist/v24.14.1/' + name, timeout=25) as stream:
        data = stream.read(128 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('runtime integrity')
    record['stage'] = 'runtime upload'
    if system == 'win32':
        return windows_node(box, home, data, expected, record)
    box.fs.upload_file(data, 'fire-node.tar.xz', timeout=45)
    exe = name[:-7] + '/bin/node'
    if box.process.exec('tar -xJf fire-node.tar.xz ' + exe, cwd=home, timeout=20).exit_code != 0:
        raise ValueError('runtime unpack')
    return './' + exe


def worker_call(batch, execute, system):
    if not 1 <= len(batch) <= 8:
        raise ValueError('generation size')
    payload = json.dumps([policy.compile_policy(g) for g in batch]).encode('ascii')
    encoded = base64.b64encode(payload).decode('ascii')
    if len(encoded) > 6500:
        raise ValueError('oversized generation')
    response = execute(encoded)
    if len(response) > 2048:
        raise ValueError('oversized worker reply')
    result = json.loads(response)
    if result['os'] != system:
        raise ValueError('worker OS mismatch')
    return policy.validate(batch, result['results'])


def exercise(execute, system):
    def run(batch):
        return worker_call(batch, execute, system)
    run([policy.BASE])
    report, winner = lab.evolve(policy.BASE, run, argparse.Namespace(seed=42, generations=6))
    if not winner or report['holdout_after'] != '80/80':
        raise ValueError('failed fitness gate')
    return dict(os=system, mutations=len(report['trials']), train=report['train'],
                before=report['holdout_before'], after=report['holdout_after'],
                splits=''.join(map(str, winner)))


def failure_reason(message):
    # Classify locally: do not copy provider messages or identifiers into logs.
    for label, terms in (
        ('access or tier restriction', ('tier', 'not enabled', 'not allowed', 'forbidden', 'permission', 'not authorized', 'does not have access')),
        ('capacity or placement', ('no available', 'no suitable', 'no runner', 'capacity', 'placement', 'region', 'unavailable runner')),
        ('network policy', ('network', 'firewall', 'egress')),
        ('resource limit', ('quota', 'insufficient', 'resource limit', 'balance')),
        ('snapshot', ('snapshot', 'image')),
        ('timeout', ('timeout', 'timed out', 'deadline')),
        ('virtual machine startup', ('boot', 'hypervisor', 'virtual machine', 'vm start')),
        ('worker process', ('worker failed', 'exit code')),
    ):
        if any(term in message.lower() for term in terms):
            return label
    return 'unspecified'


def check_one(client, system):
    # A single create attempt. On an ambiguous failure only look up this new,
    # unguessable name and require its ownership label before any cleanup.
    owner = secrets.token_hex(16)
    name = 'fire-lab-' + owner
    settings = CreateSandboxFromSnapshotParams(
        snapshot=TARGETS[system], name=name, labels={'fire-lab': owner}, public=False,
        network_block_all=True, auto_stop_interval=2, auto_delete_interval=0, ttl_minutes=6)
    record = dict(status='failed', stage='create', cleanup='unconfirmed')
    box = None
    try:
        box = client.create(settings, timeout=95)
        record['stage'] = 'verify isolation'
        if (box.public is not False or box.network_block_all is not True or
                box.auto_delete_interval != 0 or not box.auto_destroy_at):
            raise ValueError('refusing sandbox without required isolation or expiry')
        record['stage'] = 'toolbox home directory'
        home = toolbox_read(box.get_user_home_dir)
        record['stage'] = 'worker upload'
        worker = (HERE / 'worker.js').read_bytes()
        if system == 'win32':
            uploaded = windows_upload(box, 'fire-worker.js', worker)
            # Windows relative uploads can land under the work dir, not the
            # user's profile. Pass cwd as data, never interpolate it in cmd.
            record['stage'] = 'locate worker'
            parent = PureWindowsPath(uploaded.path).parent
            for directory in (str(parent) if parent.is_absolute() else None, home):
                probe = toolbox_read(box.process.exec, 'type fire-worker.js >nul', cwd=directory, timeout=8)
                if probe.exit_code == 0:
                    home = directory
                    break
            else:
                raise ValueError('worker not found')
        else:
            box.fs.upload_file(worker, 'fire-worker.js', timeout=15)
        exe = runtime(box, system, home, record)

        def execute(encoded):
            result = toolbox_read(box.process.exec, f'{exe} {FLAGS} - {encoded} < fire-worker.js',
                                  cwd=home, timeout=10)
            if result.exit_code != 0:
                raise ValueError('worker failed')
            return result.result

        record['stage'] = 'Wasm evaluation'
        record.update(exercise(execute, system))
        record.update(status='passed', stage='complete')
    except Exception as exc:
        record.update(error=type(exc).__name__, reason=failure_reason(str(exc)))
        if isinstance(exc, DaytonaError):
            record['http'] = exc.status_code
            # Do not print raw SDK messages, HTTP bodies, commands or headers.
            if exc.status_code in (401, 403, 422, 429):
                if box is None:
                    record['cleanup'] = 'create rejected'
    finally:
        try:
            if box is None and record['cleanup'] == 'unconfirmed':
                try:
                    candidate = client.get(name, request_timeout=10)
                    if candidate.name == name and candidate.labels.get('fire-lab') == owner:
                        box = candidate
                        if box.error_reason:
                            record['reason'] = failure_reason(box.error_reason)
                except DaytonaError as exc:
                    if exc.status_code == 404:
                        record['cleanup'] = 'not found after failure'
            if box is not None:
                box.delete(wait=True, timeout=60)
                record['cleanup'] = 'destroyed'
        except Exception:
            record['cleanup'] = 'unconfirmed; check Daytona dashboard (6 min TTL requested)'
    return record


def main():
    cli = argparse.ArgumentParser(description='Fire Code lab: test checked Wasm on two private Daytona snapshots.')
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument('--local', action='store_true', help='exercise transport on this OS only; no Daytona calls')
    mode.add_argument('--os', choices=['linux', 'windows'], help='check only the specified remote OS')
    args = cli.parse_args()
    # Do not pass the SDK credential to Z3, the Wasm runtime, or any commands.
    key = os.environ.pop('DAYTONA_API_KEY', '')
    solver = shutil.which('z3')
    node = shutil.which('node')
    if not solver:
        cli.error('local Z3 is required')
    os.environ.clear()
    os.environ['PATH'] = str(Path(solver).absolute().parent) + ':/usr/bin:/bin'
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    with tempfile.TemporaryDirectory(dir='/private/tmp', prefix='fire-check-') as work:
        os.chdir(work)
        if args.local:
            def local(encoded):
                return subprocess.check_output([node, *FLAGS.split(), '-', encoded],
                                               input=(HERE / 'worker.js').read_bytes(), env={}, timeout=5)
            print('Local only:', exercise(local, sys.platform))
            return 0
        if not key and sys.stdin.isatty():
            key = getpass.getpass('Daytona API key (hidden): ').strip()
        if not key or not re.fullmatch(r'[A-Za-z0-9_-]{20,256}', key):
            cli.error('set DAYTONA_API_KEY or run in a terminal for hidden input')
        folder = archive.directory()
        client = Daytona(DaytonaConfig(api_key=key, otel_enabled=False))
        failed = False
        try:
            targets = TARGETS if not args.os else ['win32' if args.os == 'windows' else 'linux']
            for system in targets:
                print('Checking', TARGETS[system], flush=True)
                result = check_one(client.v0, system)
                filename = 'daytona-' + system + '-' + secrets.token_hex(6) + '.json'
                archive.create(folder, filename, json.dumps(result, indent=2) + '\n')
                print(f'{system}: {result}\n.fire-build/lab/{filename}', flush=True)
                failed |= result['status'] != 'passed' or result['cleanup'] != 'destroyed'
                if result.get('http') == 401 or result['cleanup'].startswith('unconfirmed'):
                    print('Stopping after authentication or cleanup failure.')
                    break
        finally:
            os.close(folder)
            client.close()
        return int(failed)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit('Cancelled. Check Daytona for any pending sandbox (6 min TTL requested).')
    except Exception as error:
        # Raw SDK exceptions can contain request metadata. Never print them.
        sys.exit('Check stopped: ' + type(error).__name__)
