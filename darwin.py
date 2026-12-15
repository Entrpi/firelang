"""Link Fire's completed Mach-O object, without a compiler driver or LTO."""
import os
import platform
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


def supported():
    return sys.platform == 'darwin' and platform.machine() == 'arm64'


def link(obj, target, gmp):
    def sdk(option):
        return subprocess.check_output(['/usr/bin/xcrun', '--sdk', 'macosx', option],
                                       text=True, timeout=10).strip()

    # Don't promise compatibility with older systems than the installed libraries.
    deployment = os.environ.get('MACOSX_DEPLOYMENT_TARGET') or platform.mac_ver()[0].split('.')[0] + '.0'
    flags = ['-arch', 'arm64', '-platform_version', 'macos', deployment, sdk('--show-sdk-version'),
             '-syslibroot', sdk('--show-sdk-path'), '-lSystem']
    if gmp:
        libs = subprocess.check_output(['pkg-config', '--libs', 'gmp'], text=True, timeout=10)
        flags.extend(shlex.split(libs))
    target = target.absolute()
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.fire-') as tmp:
        source = Path(tmp) / 'program.o'
        binary = Path(tmp) / 'program'
        source.write_bytes(obj)
        subprocess.run(['/usr/bin/ld', *flags, str(source), '-o', str(binary)],
                       check=True, timeout=30)
        binary.replace(target)
