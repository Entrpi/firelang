"""Export trusted ring leaves only in temporary benchmark objects."""
import re
import struct
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from arm64 import Arm64
from check import Checker
from leaf import emit_leaf
from macho import object_file
from syntax import Def, parse
from zig_port import port

declarations = parse((root / "examples/ring.fire").read_text())
checked = Checker().check(declarations)
step, = [d for d in declarations if isinstance(d, Def) and d.name == "next"]

arm = Arm64()
if not emit_leaf(arm, step, checked):
    raise SystemExit("ring.next did not lower to a native leaf")

Path(sys.argv[1]).write_bytes(
    object_file(arm.finish(), {"bench_native_next": 0}, arm.calls, arm.literals)
)

# firec emits a complete executable object. Only for this benchmark, repackage
# its first, straight-line leaf under a private name. Copy its code verbatim;
# never expose an unchecked function from the compiler's public API.
compiler = root / '.fire-build/firec'


def export_leaf(source, name, symbol, output):
    program = source.encode('utf8')
    first = parse(program.decode())[0]
    obj = subprocess.check_output([compiler], input=program, timeout=30)
    if not isinstance(first, Def) or first.name != name or obj[104:110] != b'__text':
        raise SystemExit(f'expected {name} at the start of the Fire compiler text section')
    size, offset, _, reloc, count = struct.unpack_from('<QIIII', obj, 144)
    text = obj[offset:offset + size]
    for i, (op,) in enumerate(struct.iter_unpack('<I', text)):
        if op == 0xd65f03c0:  # ret
            code = text[:4 * (i + 1)]
            break
        if op >> 26 in (5, 37) or op >> 24 in (0x54, 0xd6) or op & 0x7c000000 == 0x34000000:
            raise SystemExit(f'expected straight-line {name} without branches or calls')
    else:
        raise SystemExit(f'missing return in {name}')
    if any(struct.unpack_from('<I', obj, reloc + 8 * i)[0] < len(code) for i in range(count)):
        raise SystemExit(f'{name} unexpectedly requires relocation')
    Path(output).write_bytes(object_file(code, {symbol: 0}, [], []))
    return len(code)


def zig_bytes(lines, name):
    # otool can print Zig's module-qualified alias instead of the export.
    start = next(i + 1 for i, label in enumerate(lines)
                 if label == f'_{name}:' or label.endswith(f'.{name}:'))
    for count, line in enumerate(lines[start:], 1):
        match = re.match(r'^\s*[\da-f]+\s+(?:[\da-f]{8}\s+)?([a-z.0-9]+)\b', line)
        if not match or match[1].startswith(('b', 'cb', 'tb')):
            raise SystemExit(f'expected straight-line {name}, got {line}')
        if match[1] == 'ret':
            return 4 * count
    raise SystemExit(f'missing return in {name}')


export_leaf((root / 'examples/ring.fire').read_text(), 'next', 'bench_self_next', sys.argv[2])
# Time the checked conversion of the actual Zig baseline, not a hand port.
stride = port((root / 'bench/stride.zig').read_text()) + '\n#eval zig_stride_mod(994, 32, 1009)\n'
fire = export_leaf(stride, 'zig_stride_mod', 'bench_self_advance', sys.argv[3])
lines = subprocess.check_output(['otool', '-tvV', sys.argv[4]], text=True).splitlines()
print(f'Stride instruction bytes (including ret): Fire self {fire}, '
      f'Zig modulo {zig_bytes(lines, "zig_stride_mod")}, '
      f'Zig wrap {zig_bytes(lines, "zig_stride_wrap")}')
