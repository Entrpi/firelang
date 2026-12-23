"""Test the folding of immediates and memory offsets on the general ARM64 path."""
import argparse
from pathlib import Path
import platform
import re
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'

PROGRAM = '''
partial def helper(x: u64) : u64 := x + 3

partial def sysModCall(x: u64) : u64 :=
  if sys_ext_mod(x) % 4294967296 = 0 then 0 else 1

partial def fallbackPow2(x: u64) : u64 :=
  let a := (helper(x) + 1) % 16;
  let b := (helper(x) + 7) / 8;
  a * 100 + b

partial def frameMemFold(p: u64, x: u64) : u64 :=
  let dummy := helper(x);
  let a := rtLoad(p + 72);
  let b := rtLoad(p);
  let s0 := rtStore(p + 16, dummy + a);
  let s1 := rtStore(p + 24, helper(x + 1));
  a + b
'''

SYSTEM_MAIN = PROGRAM + '''
partial def main(op: u64, p: u64, x: u64) : u64 :=
  if op = 0 then sysModCall(x) else
  if op = 1 then fallbackPow2(x) else
  frameMemFold(p, x)
'''


def verify_arm64(compiler, tmp):
    obj = tmp / 'frame_fold.o'
    obj.write_bytes(sp.check_output([compiler, '--macos-arm64', '--system', 'frame_fold_test'],
                                    input=SYSTEM_MAIN.encode(), timeout=30))
    asm = sp.check_output(['/usr/bin/otool', '-tv', str(obj)], text=True)
    assert '\tudiv\t' not in asm, f'unexpected udiv in ARM64 frame fold disassembly:\n{asm}'
    assert '\tmsub\t' not in asm, f'unexpected msub in ARM64 frame fold disassembly:\n{asm}'
    assert re.search(r'\band\tx\d+, x\d+, #0xffffffff\b', asm), f'missing sys_*() % 2^32 and mask:\n{asm}'
    assert re.search(r'\band\tx\d+, x\d+, #0xf\b', asm), f'missing fallback % 16 and mask:\n{asm}'
    assert re.search(r'\blsr\tx\d+, x\d+, #3\b', asm), f'missing fallback / 8 lsr #3:\n{asm}'
    assert re.search(r'\bldr\tx\d+, \[x\d+, #0x48\]', asm), f'missing folded ldr [x, #0x48]:\n{asm}'
    assert re.search(r'\bstr\tx\d+, \[x\d+, #0x10\]', asm), f'missing folded str [x, #0x10]:\n{asm}'
    assert re.search(r'\bstr\tx\d+, \[x\d+, #0x18\]', asm), f'missing folded str [x, #0x18]:\n{asm}'

    driver = tmp / 'driver.c'
    driver.write_text('''#include <assert.h>
#include <stdint.h>
#include <stdio.h>
uint64_t ext_mod(uint64_t x) { return (x == 0) ? 0xDEAD000000000000ULL : 0xDEAD000000000001ULL; }
extern uint64_t frame_fold_test(uint64_t op, uint64_t p, uint64_t x);
int main(void) {
    assert(frame_fold_test(0, 0, 0) == 0ULL);
    assert(frame_fold_test(0, 0, 1) == 1ULL);
    for (uint64_t x = 0; x < 64; x++) {
        uint64_t h = x + 3;
        uint64_t want = ((h + 1) % 16) * 100 + ((h + 7) / 8);
        assert(frame_fold_test(1, 0, x) == want);
    }
    uint64_t buf[16] = {0};
    buf[0] = 111;
    buf[9] = 222;
    uint64_t r = frame_fold_test(2, (uint64_t)buf, 10);
    assert(r == 333ULL);
    assert(buf[2] == 13ULL + 222ULL);
    assert(buf[3] == 14ULL);
    return 0;
}
''')
    exe = tmp / 'driver'
    sp.run(['cc', '-arch', 'arm64', '-O2', str(driver), str(obj), '-o', str(exe)], check=True)
    sp.run([str(exe)], check=True, timeout=30)


def check(compiler=FIREC):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('check_frame_fold.py requires macOS arm64')
    with tempfile.TemporaryDirectory(prefix='fire-frame-fold-') as scratch:
        verify_arm64(compiler, Path(scratch))
    print('PASS: folding of immediates and memory offsets on the general ARM64 path verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('compiler', nargs='?', type=Path, default=FIREC)
    check(parser.parse_args().compiler)
