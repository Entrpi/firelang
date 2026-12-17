"""Test 32-bit trusted memory intrinsics rtWord and rtSetWord on ARM64 and x64."""
import argparse
import ctypes as ct
from pathlib import Path
import platform
import re
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'

PROGRAM = '''
partial def helper(x: u64) : u64 := x + 1

-- Force stack-frame lowering via internal call.
partial def frameWordOps(p: u64, v: u64) : u64 :=
  let dummy := helper(1);
  let prev := rtWord(p);
  let wrote := rtSetWord(p + 4, v);
  prev + rtWord(p + 4) * 4294967296 + dummy - 2

-- Scalar / register-loop lowering (including folded scaled offsets and max disp).
partial def scalarWordSum(p: u64, v: u64) : u64 :=
  let wrote := rtSetWord(p + 12, v);
  rtWord(p) + rtWord(p + 4) * 4294967296 + rtWord(p + 12) + rtWord(p + 16380) + rtWord(p + 16384) + rtWord(p + 2)

partial def loopWordFill(p: u64, i: u64, n: u64, seed: u64) : u64 :=
  if i >= n then rtWord(p) else
  let w := rtSetWord(p + i * 4, seed + i * 17);
  loopWordFill(p, i + 1, n, seed)

partial def loopWordSum(p: u64, i: u64, n: u64, acc: u64) : u64 :=
  if i >= n then acc else
  loopWordSum(p, i + 1, n, acc + rtWord(p + i * 4))

partial def main(op: u64, p: u64, a: u64, b: u64) : u64 :=
  if op = 0 then frameWordOps(p, a) else
  if op = 1 then scalarWordSum(p, a) else
  if op = 2 then loopWordFill(p, 0, a, b) else
  loopWordSum(p, 0, a, 0)
'''


def verify_arm64(compiler, tmp):
    obj = tmp / 'word_arm64.o'
    dylib = tmp / 'word_arm64.dylib'
    obj.write_bytes(sp.check_output([compiler, '--macos-arm64', '--system', 'word_test'],
                                    input=PROGRAM.encode(), timeout=30))
    asm = sp.check_output(['/usr/bin/otool', '-tv', str(obj)], text=True)
    assert re.search(r'\bldr\tw\d+, \[x\d+\]', asm), f'missing 32-bit ldr w:\n{asm}'
    assert re.search(r'\bldr\tw\d+, \[x\d+, #0x4\]', asm), f'missing scaled offset ldr w [x, #4]:\n{asm}'
    assert re.search(r'\bldr\tw\d+, \[x\d+, #0x3ffc\]', asm), f'missing max scaled offset #0x3ffc:\n{asm}'
    assert re.search(r'\bstr\tw\d+, \[x\d+, #0xc\]', asm), f'missing scaled offset str w [x, #12]:\n{asm}'
    assert re.search(r'\bstr\tw\d+, \[x\d+(?:, x\d+(?:, lsl #2)?)?\]', asm), f'missing 32-bit str w:\n{asm}'

    sp.run(['cc', '-arch', 'arm64', '-dynamiclib', str(obj), '-o', str(dylib)], check=True)
    lib = ct.CDLL(str(dylib))
    fn = lib.word_test
    fn.argtypes = [ct.c_uint64, ct.c_uint64, ct.c_uint64, ct.c_uint64]
    fn.restype = ct.c_uint64

    buf = (ct.c_uint32 * 4100)()
    addr = ct.addressof(buf)

    # Frame path: check 32-bit zero-extension and non-clobbering of neighbors.
    buf[0] = 0xFFFFFFFF
    buf[1] = 0x11223344
    buf[2] = 0xAABBCCDD
    res = fn(0, addr, 0x123456789ABCDEF0, 0)
    assert res == (0x9ABCDEF0 << 32) + 0xFFFFFFFF, hex(res)
    assert buf[0] == 0xFFFFFFFF
    assert buf[1] == 0x9ABCDEF0
    assert buf[2] == 0xAABBCCDD

    # Scalar path: check folded offsets (+4, +12, +16380), unfolded (+16384), unaligned (+2).
    buf[0] = 0x80000001
    buf[1] = 0x00000002
    buf[3] = 0x99999999
    buf[4095] = 0x00000005  # offset 16380
    buf[4096] = 0x00000007  # offset 16384
    raw = ct.cast(buf, ct.POINTER(ct.c_uint8))
    res = fn(1, addr, 0xDEAD000000000003, 0)
    unaligned = int.from_bytes(bytes(raw[2:6]), 'little')
    want = (buf[0] + (buf[1] << 32) + 3 + buf[4095] + buf[4096] + unaligned) & ((1 << 64) - 1)
    assert buf[3] == 3
    assert res == want, (hex(res), hex(want))

    # Loop fill & sum.
    n = 256
    seed = 0xFFFFFFF0
    first = fn(2, addr, n, seed)
    assert first == seed
    total = fn(3, addr, n, 0)
    expected = sum((seed + i * 17) & 0xFFFFFFFF for i in range(n))
    assert total == expected, (total, expected)


def verify_x64(compiler, tmp):
    obj = tmp / 'word_x64.o'
    obj.write_bytes(sp.check_output([compiler, '--macos-x64', '--system', 'word_test'],
                                    input=PROGRAM.encode(), timeout=30))
    asm = sp.check_output(['/usr/bin/otool', '-tv', str(obj)], text=True)
    assert re.search(r'\bmovl\t', asm), f'missing 32-bit movl in x64 disassembly:\n{asm}'
    driver = tmp / 'x64_driver.c'
    driver.write_text('''#include <stdint.h>
#include <stdio.h>
#include <assert.h>
extern uint64_t word_test(uint64_t, uint64_t, uint64_t, uint64_t);
int main(void) {
    uint32_t buf[4100] = {0};
    uintptr_t addr = (uintptr_t)buf;
    buf[0] = 0xFFFFFFFFu;
    buf[1] = 0x11223344u;
    buf[2] = 0xAABBCCDDu;
    uint64_t r0 = word_test(0, addr, 0x123456789ABCDEF0ULL, 0);
    assert(r0 == ((0x9ABCDEF0ULL << 32) | 0xFFFFFFFFULL));
    assert(buf[1] == 0x9ABCDEF0u && buf[2] == 0xAABBCCDDu);
    buf[0] = 0x80000001u;
    buf[1] = 2u;
    buf[4095] = 5u;
    buf[4096] = 7u;
    uint32_t unaligned = 0;
    __builtin_memcpy(&unaligned, (uint8_t*)buf + 2, 4);
    uint64_t r1 = word_test(1, addr, 0xDEAD000000000003ULL, 0);
    uint64_t want = (uint64_t)buf[0] + ((uint64_t)buf[1] << 32) + 3ULL + 5ULL + 7ULL + unaligned;
    assert(r1 == want && buf[3] == 3u);
    uint64_t first = word_test(2, addr, 64, 0xFFFFFFF0ULL);
    assert(first == 0xFFFFFFF0ULL);
    uint64_t total = word_test(3, addr, 64, 0);
    uint64_t exp = 0;
    for (uint64_t i = 0; i < 64; i++) exp += (uint32_t)(0xFFFFFFF0ULL + i * 17ULL);
    assert(total == exp);
    return 0;
}
''')
    exe = tmp / 'x64_driver'
    sp.run(['clang', '-arch', 'x86_64', '-O2', str(driver), str(obj), '-o', str(exe)], check=True)
    sp.run([str(exe)], check=True, timeout=30)


def check(compiler=FIREC, *, arm64_only=False):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('check_word_mem.py requires macOS arm64')
    with tempfile.TemporaryDirectory(prefix='fire-word-') as scratch:
        tmp = Path(scratch)
        verify_arm64(compiler, tmp)
        if not arm64_only:
            verify_x64(compiler, tmp)
    targets = 'ARM64' if arm64_only else 'ARM64 and x64'
    print(f'PASS: rtWord and rtSetWord verified on {targets}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('compiler', nargs='?', type=Path, default=FIREC)
    parser.add_argument('--arm64-only', action='store_true', help='run without Rosetta')
    args = parser.parse_args()
    check(args.compiler, arm64_only=args.arm64_only)
