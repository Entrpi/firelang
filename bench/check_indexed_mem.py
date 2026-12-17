"""Verify ARM64 indexed and unscaled loop memory, and parameters stepped in place."""
import argparse
import ctypes as ct
from pathlib import Path
import platform
import random
import re
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'

PROGRAM = '''
partial def fillByte(p: u64, i: u64, n: u64) : u64 :=
  if i >= n then i else
  let w := rtSetByte(p + i, (i * 7 + 3) % 256);
  fillByte(p, i + 1, n)

partial def sumByte(p: u64, i: u64, n: u64, acc: u64) : u64 :=
  if i >= n then acc else
  sumByte(p, i + 1, n, acc + rtByte(p + i))

partial def fillHalf(p: u64, i: u64, n: u64) : u64 :=
  if i >= n then i else
  let w := rtSetHalf(p + i * 2, (i * 13 + 5) % 65536);
  fillHalf(p, i + 1, n)

partial def sumHalfFlipped(p: u64, i: u64, n: u64, acc: u64) : u64 :=
  if i >= n then acc else
  sumHalfFlipped(p, i + 1, n, acc + rtHalf(2 * i + p))

partial def fillLoadCompound(p: u64, i: u64, n: u64, baseVal: u64) : u64 :=
  if i >= n then i else
  let w := rtStore((p + 8) + (i - 1) * 8, baseVal + i * 11);
  fillLoadCompound(p, i + 1, n, baseVal)

partial def sumLoad(p: u64, i: u64, n: u64, acc: u64) : u64 :=
  if i >= n then acc else
  sumLoad(p, i + 1, n, acc + rtLoad(p + i * 8))

partial def sumLoadFlipped(p: u64, i: u64, n: u64, acc: u64) : u64 :=
  if i >= n then acc else
  sumLoadFlipped(p, i + 1, n, acc + rtLoad(8 * i + p))

-- Backward offsets inside LDUR/STUR's 256 bytes, and one past it.
partial def sumBack(p: u64, i: u64, n: u64, acc: u64) : u64 :=
  if i >= n then acc else
  sumBack(p, i + 1, n, acc * 3 + rtByte(p + i - 1) + rtByte(p + i - 256) + rtByte(p + i - 257) + rtHalf(p + i * 2 - 2))

partial def storeBack(p: u64, i: u64, n: u64) : u64 :=
  if i >= n then i else
  let w := rtStore(p + i * 8 - 8, rtLoad(p + i * 8 - 256) + rtLoad(p + i * 8 - 264) + i);
  storeBack(p, i + 1, n)

-- Steps by a later parameter that also changes, and by an earlier one.
partial def stepLater(a: u64, b: u64, left: u64, s: u64) : u64 :=
  if left = 0 then a * 1000003 + b else stepLater(a + s, b - s, left - 1, s + 3)

partial def stepEarlier(s: u64, a: u64, left: u64) : u64 :=
  if left = 0 then a else stepEarlier(s + 5, a + s, left - 1)

partial def main(op: u64, p: u64, a: u64, b: u64) : u64 :=
  if op = 0 then fillByte(p, 0, a) else
  if op = 1 then sumByte(p, 0, a, 0) else
  if op = 2 then fillHalf(p, 0, a) else
  if op = 3 then sumHalfFlipped(p, 0, a, 0) else
  if op = 4 then fillLoadCompound(p, 1, a, b) else
  if op = 5 then sumLoad(p, 0, a, 0) else
  if op = 6 then sumLoadFlipped(p, 0, a, 0) else
  if op = 7 then sumBack(p, a, b, 0) else
  if op = 8 then storeBack(p, a, b) else
  if op = 9 then stepLater(a, b, 50, 7) else
  stepEarlier(a, b, 50)
'''
MASK = (1 << 64) - 1


def check_backward(fn, buf):
    addr, size = ct.addressof(buf), ct.sizeof(buf)
    ct.memmove(addr, random.Random(7).randbytes(size), size)
    mem = bytearray(buf)

    def word(at, width=8):
        return int.from_bytes(mem[at:at + width], 'little')

    acc = 0
    for i in range(257, 700):
        acc = (acc * 3 + mem[i - 1] + mem[i - 256] + mem[i - 257] + word(i * 2 - 2, 2)) & MASK
    assert fn(7, addr, 257, 700) == acc

    for i in range(33, 200):
        value = (word(i * 8 - 256) + word(i * 8 - 264) + i) & MASK
        mem[i * 8 - 8:i * 8] = value.to_bytes(8, 'little')
    assert fn(8, addr, 33, 200) == 200
    assert bytes(buf) == bytes(mem)


def check_steps(fn):
    for a, b in [(0, 0), (1, 5), (MASK, 3), (12345, MASK - 9)]:
        x, y, step = a, b, 7
        for _ in range(50):
            x, y, step = x + step, y - step, step + 3
        assert fn(9, 0, a, b) == (x * 1000003 + y) & MASK
        step, x = a, b
        for _ in range(50):
            step, x = step + 5, x + step
        assert fn(10, 0, a, b) == x & MASK


def check(compiler=FIREC):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('check_indexed_mem.py requires macOS arm64')
    with tempfile.TemporaryDirectory(prefix='fire-idx-') as scratch:
        tmp = Path(scratch)
        obj = tmp / 'idx.o'
        dylib = tmp / 'idx.dylib'
        obj.write_bytes(sp.check_output([compiler, '--macos-arm64', '--system', 'idx_test'],
                                        input=PROGRAM.encode(), timeout=30))
        asm = sp.check_output(['/usr/bin/otool', '-tv', str(obj)], text=True)
        for pat in (
            r'\bstrb\tw\d+, \[x\d+, x\d+\]',
            r'\bldrb\tw\d+, \[x\d+, x\d+\]',
            r'\bstrh\tw\d+, \[x\d+, x\d+, lsl #1\]',
            r'\bldrh\tw\d+, \[x\d+, x\d+, lsl #1\]',
            r'\bstr\tx\d+, \[x\d+, x\d+, lsl #3\]',
            r'\bldr\tx\d+, \[x\d+, x\d+, lsl #3\]',
            r'\bldurb\tw\d+, \[x\d+, #-0x1\]',
            r'\bldurb\tw\d+, \[x\d+, #-0x100\]',
            r'\bldurh\tw\d+, \[x\d+, #-0x2\]',
            r'\bldur\tx\d+, \[x\d+, #-0x100\]',
            r'\bstur\tx\d+, \[x\d+, #-0x8\]',
        ):
            assert re.search(pat, asm), f'missing memory instruction matching {pat}:\n{asm}'

        sp.run(['cc', '-arch', 'arm64', '-dynamiclib', str(obj), '-o', str(dylib)], check=True)
        lib = ct.CDLL(str(dylib))
        fn = lib.idx_test
        fn.argtypes = [ct.c_uint64, ct.c_uint64, ct.c_uint64, ct.c_uint64]
        fn.restype = ct.c_uint64

        buf = (ct.c_uint64 * 256)()
        addr = ct.addressof(buf)

        assert fn(0, addr, 100, 0) == 100
        assert fn(1, addr, 100, 0) == sum((i * 7 + 3) % 256 for i in range(100))

        assert fn(2, addr, 100, 0) == 100
        assert fn(3, addr, 100, 0) == sum((i * 13 + 5) % 65536 for i in range(100))

        ct.memset(addr, 0, ct.sizeof(buf))
        assert fn(4, addr, 65, 1000) == 65
        assert fn(5, addr, 65, 0) == sum(1000 + i * 11 for i in range(1, 65))
        assert fn(6, addr, 65, 0) == sum(1000 + i * 11 for i in range(1, 65))
        check_backward(fn, buf)
        check_steps(fn)
    print('PASS: ARM64 indexed and unscaled loop memory verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('compiler', nargs='?', type=Path, default=FIREC)
    check(parser.parse_args().compiler)
