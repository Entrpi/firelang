"""Trusted --system while/assignment desugar: loops, nesting, early return."""
from pathlib import Path
import platform
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build' / 'firec'

SRC = r'''
partial def zeros(n) :=
  let x := n;
  let v := 0;
  while x > 0 {
    x := x / 5;
    v += x
  };
  v

partial def nested(n) :=
  let i := 0;
  let s := 0;
  while i < n {
    j := 0;
    while j < i {
      s += 1;
      j += 1
    };
    i += 1
  };
  s

partial def primes(n: u64) : u64 :=
  let p := 2;
  while p * p <= n {
    if n % p = 0 then return 0 else {
      p := p + 1
    }
  };
  if n < 2 then 0 else 1

-- If-without-else must keep later assigns (x := x/2 after a body if).
partial def powmod(n: u64) : u64 :=
  let x := n;
  let b := 37;
  let r := 1;
  while x > 0 {
    if (x % 2 = 1) then { r := (r * b) % 1000003 };
    b := (b * b) % 1000003;
    x := x / 2
  };
  r

-- Return in a nested if must not drop statements after the enclosing if.
partial def dots(s: u64) : u64 :=
  let n := sys_strlen(s);
  let i := 0;
  let d := 0;
  while i < n {
    if s[i] = 46 then {
      if i = 0 then { return 9 };
      d := d + 1
    };
    i := i + 1
  };
  d

partial def words(n) :=
  let p := sys_calloc(1, 16);
  let a := p[[0]] := n;
  let b := p[[1]] := 3;
  let c := p[[0]] + p[[1]];
  let d := sys_free(p);
  c

partial def main() : u64 :=
  if zeros(100) != 24 then 1 else
  if nested(6) != 15 then 2 else
  if primes(11) != 1 then 3 else
  if primes(12) != 0 then 4 else
  if primes(1) != 0 then 5 else
  if powmod(10) != 708011 then 6 else
  if dots("a.b.c") != 2 then 7 else
  if dots(".a") != 9 then 8 else
  if words(10) != 13 then 9 else 0
'''


def check(compiler=FIREC):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('check_system_while.py requires macOS arm64')
    with tempfile.TemporaryDirectory(prefix='fire-while-') as scratch:
        tmp = Path(scratch)
        obj = tmp / 'while.o'
        obj.write_bytes(sp.check_output(
            [compiler, '--system'], input=SRC.encode(), timeout=60))
        exe = tmp / 'while_test'
        sp.run(['/bin/sh', str(ROOT / 'bootstrap/link.sh'), 'program', str(obj), str(exe)],
               check=True, timeout=60)
        sp.run([str(exe)], check=True, timeout=30)
    print('PASS: --system while desugar')


if __name__ == '__main__':
    check()
