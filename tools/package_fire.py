"""Package just the portable Fire compiler as a reproducible Python zip application."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ('fire', 'VERSION', 'syntax.py', 'check.py', 'proof.py', 'verify.py', 'proofs/Replay.lean',
           'lint.py', 'backend.py',
           'native.py', 'leaf.py', 'arm64.py', 'macho.py', 'darwin.py',
           'zig_port.py', 'zig_bindings.py', 'wasm.py', 'wasm_bindings.py', 'LICENSE')


def package():
    # Do not recurse through the checkout: no build state, credentials or caches.
    buf = BytesIO()
    with ZipFile(buf, 'w') as app:
        for name in SOURCES:
            entry = ZipInfo('__main__.py' if name == 'fire' else name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            app.writestr(entry, (ROOT / name).read_text(encoding='utf8'))
    return buf.getvalue()


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('output', type=Path, help='new file, e.g. dist/fire.pyz')
    path = cli.parse_args().output
    data = package()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('xb') as out:
            out.write(data)
    except FileExistsError:
        cli.error(f'{path} exists; choose a fresh path')
    print(f'{sha256(data).hexdigest()}  {path.name}')
