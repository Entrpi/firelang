#!/usr/bin/env python3
"""Check the source checkout's advisory on interactive stderr."""
import errno
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WARNING = 'fire: the compiler may be out of date; run sh bootstrap/build.sh --seed'


def check(kit, source, *, terminal=True, ci=False):
    env = os.environ.copy()
    env.pop('CI', None)
    if ci:
        env['CI'] = 'true'
    args = [kit / 'fire', 'check', source]
    if not terminal:
        result = subprocess.run(args, text=True, capture_output=True, env=env, timeout=20)
        assert result.returncode == 0, result
        return result.stderr.splitlines()
    import pty

    master, slave = pty.openpty()
    try:
        try:
            result = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=slave, env=env, timeout=20)
        finally:
            os.close(slave)
        assert result.returncode == 0, result
        chunks = []
        try:
            while data := os.read(master, 4096):
                chunks.append(data)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
        return b''.join(chunks).decode().splitlines()
    finally:
        os.close(master)


def main():
    if os.name != 'posix':
        print('SKIP: freshness check uses a Unix pseudo-terminal')
        return
    with tempfile.TemporaryDirectory(prefix='fire-freshness-') as folder:
        kit = Path(folder)
        for name in ('fire', 'firec'):
            shutil.copy2(ROOT / name, kit / name)
        for name in ('bootstrap', 'std'):
            shutil.copytree(ROOT / name, kit / name)
        (kit / '.fire-build').mkdir()
        for name in ('firec', 'firec.sources'):
            p = ROOT / '.fire-build' / name
            if p.exists():
                shutil.copy2(p, kit / '.fire-build' / name)
        source = kit / 'test.fire'
        source.write_text('theorem t() : 1 + 1 = 2 := by decide\n')
        assert check(kit, source) == []
        edited = kit / 'bootstrap/core.fire'
        original = edited.read_bytes()
        times = edited.stat()
        edited.write_bytes(original.replace(b'1048576', b'1048575', 1))
        assert edited.read_bytes() != original
        os.utime(edited, ns=(times.st_atime_ns, times.st_mtime_ns))
        actual = check(kit, source)
        assert actual == [WARNING], actual
        assert check(kit, source, terminal=False) == []
        assert check(kit, source, ci=True) == []
        edited.write_bytes(original)
        assert check(kit, source) == []
        edited.write_bytes(original + b'\ndef changed() := 1\n')
        (kit / 'THIRD_PARTY_NOTICES.txt').touch()
        assert check(kit, source) == []
    print('PASS: one warning for changed sources, silent after restoring them and in kits, CI and captured stderr')


if __name__ == '__main__':
    main()
