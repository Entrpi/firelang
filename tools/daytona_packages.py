"""Smoke-test trusted, allowlist-staged Fire package bundles on disposable x64 guests.

uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' python -I -B tools/daytona_packages.py

Append --os linux or --os windows to run just one target. Stage smoke.zip in
.fire-build/pkg-lab/<os>/ with the drivers, .fire-build compiler and Z3 runtime,
vendored demo, app and bounce at archive root. Only use reviewed test bundles:
the zip is uploaded in full and its programs execute in a network-blocked guest.
No guest install, package download or linker. The sanitized report replaces
.fire-build/pkg-lab/daytona.json after the native runner's cleanup checks.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PureWindowsPath
import stat
import sys
from zipfile import ZipFile

# -I omits the script directory. Add it only to import the sibling runner.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import daytona_native as native
finally:
    sys.path.pop(0)

BUILD = native.ROOT / '.fire-build' / 'pkg-lab'


def inputs(system, _grid=False):
    path = BUILD / system / 'smoke.zip'
    if path.resolve() != path or not path.is_file():
        raise ValueError('invalid bundle path')
    data = path.read_bytes()
    windows = system == 'windows'
    suffix = '.exe' if windows else ''
    required = {'demo/fire.lock', 'demo/fire.toml', 'demo/src/main.fire',
                'bootstrap/driver.ps1' if windows else 'firec',
                '.fire-build/firec' + suffix, '.fire-build/firepkg' + suffix, 'app' + suffix, 'bounce' + suffix}
    # Inspect the exact bytes sent; never unpack or run the bundle locally.
    with ZipFile(BytesIO(data)) as archive:
        for entry in archive.infolist():
            member = PureWindowsPath(entry.filename)
            if member.anchor or '..' in member.parts or stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError('invalid bundle member')
        if not required.issubset(archive.namelist()) or archive.testzip() is not None:
            raise ValueError('incomplete or corrupt bundle')
    # The small marker locates the upload directory before chunked transfer.
    return {'smoke.sha256': sha256(data).hexdigest().encode('ascii'), 'smoke.zip': data}, None


def exercise(box, system, files, _expected, record):
    cwd = native.stage_files(box, system, files, record, 'smoke.sha256')
    if system == 'windows':
        extract = native.powershell("Expand-Archive -LiteralPath 'smoke.zip' -DestinationPath 'smoke'")
        def fire(args):
            return ('cmd.exe /d /c "cd smoke && powershell.exe -NoProfile -ExecutionPolicy Bypass '
                    f'-File bootstrap/driver.ps1 {args}"')
        tamper = native.powershell("Set-Content -LiteralPath 'smoke/demo/fire.lock' -Encoding Ascii -Value 'invalid'")
        app = r'cmd.exe /d /c ".\smoke\app.exe"'
        bounce = r'cmd.exe /d /c ".\smoke\bounce.exe"'
    else:
        # The pinned wheel may ship the library without its versioned SONAME.
        extract = ('set -e; if command -v python3 >/dev/null; then '
                   'python3 -I -B -m zipfile -e smoke.zip smoke; else unzip -q smoke.zip -d smoke; fi; '
                   'cd smoke; chmod 700 firec .fire-build/firec .fire-build/firepkg bounce app; '
                   'if test -f .fire-build/libz3.so && ! test -f .fire-build/libz3.so.4.13; then '
                   'ln -s libz3.so .fire-build/libz3.so.4.13; fi')
        def fire(args):
            return f'cd smoke && LD_LIBRARY_PATH="$PWD/.fire-build" /bin/sh firec {args}'
        tamper = 'echo invalid > smoke/demo/fire.lock'
        app, bounce = './smoke/app', './smoke/bounce'

    def run(stage, command, codes=(0,)):
        record['stage'] = stage
        reply = box.process.exec(command, cwd=cwd, timeout=45)
        if reply.exit_code not in codes:
            record['exit_code'] = int(reply.exit_code)
            raise ValueError('unexpected exit code')
        return reply.result

    def verify(stage, ok):
        result = json.loads(run(stage, fire('-C demo check --json'), (0,) if ok else (1, 2)))
        if not isinstance(result, dict) or result.get('command') != 'check' or result.get('ok') is not ok:
            raise ValueError('check output mismatch')

    run('extract bundle', extract)
    verify('check vendored project', True)
    record['package_check'] = True
    run('create package', fire('pkg init localmath'))
    run('pack library', fire('-C localmath pack'))
    preview = json.loads(run('preview publication', fire('-C localmath publish --dry-run')))
    if (preview['name'] != 'localmath' or preview['version'] != '0.1.0' or
            preview['sha256'] != sha256(preview['source'].encode('utf-8')).hexdigest()):
        raise ValueError('preview output mismatch')
    run('install package', fire('-C demo add ../localmath/localmath-0.1.0.firepkg'))
    run('verify installed proofs', fire('-C demo pkg verify'))
    verify('check after add', True)
    record['pack_preview_add_verify'] = True
    run('tamper lock', tamper)
    verify('reject tampered lock', False)
    record['reject_tampered_lock'] = True
    if run('run app', app).splitlines() != ['main() = 42']:
        raise ValueError('app output mismatch')
    record['app_output'] = True
    if run('run bounce', bounce).splitlines() != ['bounce() = 1331']:
        raise ValueError('bounce output mismatch')
    record['bounce_output'] = True


if __name__ == '__main__':
    native.cli(build=BUILD, load=inputs, test=exercise)
