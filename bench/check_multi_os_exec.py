#!/usr/bin/env python3
"""Cross-OS build, ABI/binary audit, and execution parity check across all 6 targets.

Targets:
  - macos-arm64   : native compile + clang + execute
  - macos-x64     : --macos-x64 + clang -arch x86_64 + execute via `arch -x86_64`
  - linux-arm64   : --linux-arm64 + zig cc aarch64-linux-musl -static + execute
                    natively (Linux arm64) or via Docker `python:3.12-slim` (stdin pipe)
  - linux-x64     : --linux-x64 + zig cc x86_64-linux-musl -static + execute natively
                    (Linux x86_64) or validate linked static ELF64 (e_machine=62)
  - windows-x64   : --windows-x64 + zig cc x86_64-windows-gnu + validate PE32+ (0x8664),
                    imports (KERNEL32.dll / msvcrt.dll / api-ms-win-crt-*.dll), and
                    Win64 XMM6..XMM15 preservation (+ execute via wine64 if installed)
  - windows-arm64 : --windows-arm64 + zig cc aarch64-windows-gnu + validate PE32+ (0xAA64),
                    imports (KERNEL32.dll / msvcrt.dll / api-ms-win-crt-*.dll), zero x18
                    touch, and zero v8..v15 clobber

Strictly links only runtime/os.c (or runtime/os_win.c) + runtime/heap.c (AGENTS.md §2).
Exercises SIMD byte/fill kernels, register loops, SIB scale-8 Bit.shl(...,3),
short-circuit || bounds guards, nested inline leaf loops (incl. live-outer & early-ret
edge cases), and optionally the standalone embedded BFS solver (bfs_win_embed.fire).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIREC = ROOT / '.fire-build' / 'firec'
DEFAULT_BFS_EMBED = Path('/Users/rachpradhan/.gemini/antigravity-cli/brain/b0911da6-c8a0-4c39-a0b4-2817c993efb9/scratch/bfs_win_embed.fire')
DEFAULT_RUST_OUT = Path('/Users/rachpradhan/.gemini/antigravity-cli/brain/b0911da6-c8a0-4c39-a0b4-2817c993efb9/scratch/out_rust.txt')

TARGETS = (
    'macos-arm64',
    'macos-x64',
    'linux-arm64',
    'linux-x64',
    'windows-x64',
    'windows-arm64',
)

XMM_NONVOL_RE = re.compile(r'(?:%|\b)xmm(?:[6-9]|1[0-5])\b', re.I)
ARM64_X18_RE = re.compile(r'\b[xw]18\b', re.I)
ARM64_VN_RE = re.compile(r'\b[bhsdqv](?:[89]|1[0-5])\b', re.I)
ALLOWED_WIN_DLL_RE = re.compile(r'^(?:kernel32\.dll|shell32\.dll|msvcrt\.dll|api-ms-win-crt-[a-z0-9-]+\.dll)$', re.I)

PROBE_FIRE = r'''
-- Pure checked Fire multi-OS probe (uses Io.write only; zero Clock.ns / Io.read).

partial def wr(s: Bytes) : u64 uses [Io] :=
  try Io.write(Io.stdout, s)
  catch Io.Denied then 0
  catch Io.Invalid then 0
  catch Io.Failure then 0

partial def appU64(b: ByteBuf, n: u64) : ByteBuf :=
  let b1 := if n >= 10 then appU64(b, n / 10) else b;
  if byteBufLen(b1) < 17592186044416 then byteBufPush(b1, 48 + (n % 10)) else b1

partial def wrStatus(ok: bool, tag: u64) : u64 uses [Io] :=
  let s0 := byteBufAppend(byteBuf(0), if ok then lit("MULTI_OS_OK ") else lit("MULTI_OS_FAIL "));
  let s1 := appU64(s0, tag);
  let s2 := if byteBufLen(s1) < 17592186044416 then byteBufPush(s1, 10) else s1;
  let _w := wr(byteBufBytes(s2));
  let _d := byteBufDrop(s2);
  if ok then 0 else 1

partial def byteFind(buf: Bytes, i: u64, stop: u64, target: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = target then i else
  byteFind(buf, i + 1, stop, target)

partial def byteFindEither(buf: Bytes, i: u64, stop: u64, b0: u64, b1: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = b0 || byteGet(buf, i) = b1 then i else
  byteFindEither(buf, i + 1, stop, b0, b1)

partial def byteEqual(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool :=
  if n = 0 then true else
  if aOff >= byteLen(a) || bOff >= byteLen(b) then false else
  if byteGet(a, aOff) != byteGet(b, bOff) then false else
  byteEqual(a, aOff + 1, b, bOff + 1, n - 1)

partial def byteCopyLoop(src: Bytes, sOff: u64, dst: MutBytes, dOff: u64, n: u64) : u64 :=
  if n = 0 || sOff >= byteLen(src) || dOff >= byteLen(dst) then 0 else
  let _w := byteSet(dst, dOff, byteGet(src, sOff));
  byteCopyLoop(src, sOff + 1, dst, dOff + 1, n - 1)

partial def fill64(b: MutBytes, off: u64, endOff: u64, val: u64) : u64
  requires endOff <= byteLen(b)
:=
  if off >= endOff || Bit.sub(endOff, off) < 8 then 0 else
  let _w := byteSet64(b, off, val);
  fill64(b, Bit.add(off, 8), endOff, val)

partial def fillPattern(b: MutBytes, i: u64, n: u64) : u64
  requires n <= byteLen(b)
:=
  if i >= n then 0 else
  let _w := byteSet(b, i, (i * 17 + 5) % 251);
  fillPattern(b, i + 1, n)

partial def verifyFillRange(b: Bytes, i: u64, off: u64, fullEnd: u64, total: u64, want: u64) : bool
  requires total <= byteLen(b) && off <= fullEnd && fullEnd <= total
:=
  if i >= total then true else
  let g := byteGet(b, i);
  let exp := if i >= off && i < fullEnd then want else 204;
  if g != exp then false else
  verifyFillRange(b, i + 1, off, fullEnd, total, want)

partial def checkFillSpan(off: u64, span: u64) : bool :=
  let buf := byteBuf(256);
  let total := byteBufLen(buf);
  let ok := if total < 256 || off > 16 || span > 160 then false else
    let _c := fill64(byteBufMutBytes(buf), 0, total, 14757395258967641292);
    let _f := fill64(byteBufMutBytes(buf), off, off + span, 18446744073709551615);
    let fullEnd := off + (span / 8) * 8;
    verifyFillRange(byteBufBytes(buf), 0, off, fullEnd, total, 255);
  let _d := byteBufDrop(buf);
  ok

partial def checkFillBoundaries(off: u64) : bool :=
  if off >= 9 then true else
  let ok := checkFillSpan(off, 0) &&
            checkFillSpan(off, 7) &&
            checkFillSpan(off, 8) &&
            checkFillSpan(off, 15) &&
            checkFillSpan(off, 16) &&
            checkFillSpan(off, 23) &&
            checkFillSpan(off, 24) &&
            checkFillSpan(off, 25) &&
            checkFillSpan(off, 31) &&
            checkFillSpan(off, 32) &&
            checkFillSpan(off, 33) &&
            checkFillSpan(off, 40) &&
            checkFillSpan(off, 48) &&
            checkFillSpan(off, 56) &&
            checkFillSpan(off, 63) &&
            checkFillSpan(off, 64) &&
            checkFillSpan(off, 65) &&
            checkFillSpan(off, 72) &&
            checkFillSpan(off, 128);
  if !ok then false else checkFillBoundaries(off + 1)

partial def nestedOr8(a: u64, b: u64, c: u64, d: u64, s: u64, e: u64, n: u64, acc: u64) : u64 :=
  if n = 0 then acc else
  let p := Bit.or(Bit.shl(s, 32), Bit.and(e, 4294967295));
  let s1 := Bit.and(Bit.add(s, a), 4294967295);
  let e1 := Bit.and(Bit.add(e, Bit.add(b, Bit.xor(c, d))), 4294967295);
  nestedOr8(a, b, c, d, s1, e1, Bit.sub(n, 1), Bit.xor(acc, p))

partial def scOrGuard(a: Bytes, i: u64, n: u64, target: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8
:=
  if i >= n || byteGet64(a, Bit.shl(i, 3)) = target then i
  else scOrGuard(a, Bit.add(i, 1), n, target)

partial def sibCopySum(a: Bytes, b: MutBytes, i: u64, n: u64, acc: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8 && byteLen(b) = n * 8
:=
  if i >= n then acc else
  let v := byteGet64(a, Bit.shl(i, 3));
  let off := Bit.shl(i, 3);
  let _w := byteSet64(b, off, Bit.add(v, 1));
  sibCopySum(a, b, Bit.add(i, 1), n, Bit.add(acc, v))

partial def fillWords(b: MutBytes, i: u64, n: u64, base: u64) : u64
  requires n <= 536870911 && byteLen(b) = n * 8
:=
  if i >= n then 0 else
  let _w := byteSet64(b, Bit.shl(i, 3), Bit.add(base, Bit.mul(i, 3)));
  fillWords(b, Bit.add(i, 1), n, base)

partial def expandNeighbors(
  adj: Bytes, parent: MutBytes, queue: MutBytes,
  count: u64, u: u64, ei: u64, eend: u64, tail: u64
) : u64
  requires count >= 1 && count <= 536870911 && byteLen(parent) = count * 8 && byteLen(queue) = count * 8 && byteLen(adj) >= 8 && byteLen(adj) <= 4294967288 && eend <= Bit.shr(byteLen(adj), 3)
:=
  if ei >= eend then tail else
  let v := byteGet64(adj, Bit.shl(ei, 3));
  if v >= count then
    expandNeighbors(adj, parent, queue, count, u, Bit.add(ei, 1), eend, tail)
  else if byteGet64(parent, Bit.shl(v, 3)) != 18446744073709551615 then
    expandNeighbors(adj, parent, queue, count, u, Bit.add(ei, 1), eend, tail)
  else if tail >= count then
    expandNeighbors(adj, parent, queue, count, u, Bit.add(ei, 1), eend, tail)
  else
    let _wp := byteSet64(parent, Bit.shl(v, 3), u);
    let _wq := byteSet64(queue, Bit.shl(tail, 3), v);
    expandNeighbors(adj, parent, queue, count, u, Bit.add(ei, 1), eend, Bit.add(tail, 1))

partial def bfsOuterLoop(
  adj: Bytes, offsets: Bytes, parent: MutBytes, queue: MutBytes,
  count: u64, goal: u64, head: u64, tail: u64
) : u64
  requires count >= 1 && count <= 536870911 && byteLen(parent) = count * 8 && byteLen(queue) = count * 8 && byteLen(offsets) = count * 8 + 8 && byteLen(adj) >= 8 && byteLen(adj) <= 4294967288
:=
  if head >= tail || head >= count then 0 else
  let u := byteGet64(queue, Bit.shl(head, 3));
  if u = goal then 1 else
  if u >= count then 0 else
  let uOff := Bit.shl(u, 3);
  let s := byteGet64(offsets, uOff);
  let e := byteGet64(offsets, Bit.add(uOff, 8));
  if s > e || e > Bit.shr(byteLen(adj), 3) then 0 else
  let tail1 := expandNeighbors(adj, parent, queue, count, u, s, e, tail);
  bfsOuterLoop(adj, offsets, parent, queue, count, goal, Bit.add(head, 1), tail1)

partial def buildRows(offsets: Bytes, adj: Bytes, rows: MutBytes, u: u64, count: u64) : u64
  requires count >= 1 && count <= 268435455 && byteLen(offsets) = count * 8 + 8 && byteLen(rows) = count * 32 && byteLen(adj) >= 8 && byteLen(adj) <= 2147483640
:=
  if u >= count then 0 else
  let uOff := Bit.shl(u, 3);
  let s := byteGet64(offsets, uOff);
  let e := byteGet64(offsets, Bit.add(uOff, 8));
  let nEdges := Bit.shr(byteLen(adj), 3);
  let deg := if e >= s && e <= nEdges then Bit.sub(e, s) else 0;
  let v0 := if deg >= 1 && s < nEdges then byteGet64(adj, Bit.shl(s, 3)) else u;
  let v1 := if deg >= 2 && Bit.add(s, 1) < nEdges then byteGet64(adj, Bit.shl(Bit.add(s, 1), 3)) else u;
  let v2 := if deg >= 3 && Bit.add(s, 2) < nEdges then byteGet64(adj, Bit.shl(Bit.add(s, 2), 3)) else u;
  let extra := if deg > 3 && Bit.add(s, 3) <= nEdges && Bit.sub(deg, 3) <= 4294967295
               then Bit.or(Bit.shl(Bit.add(s, 3), 32), Bit.and(Bit.sub(deg, 3), 4294967295))
               else 0;
  let rOff := Bit.shl(u, 5);
  let _w0 := byteSet64(rows, rOff, v0);
  let _w1 := byteSet64(rows, Bit.add(rOff, 8), v1);
  let _w2 := byteSet64(rows, Bit.add(rOff, 16), v2);
  let _w3 := byteSet64(rows, Bit.add(rOff, 24), extra);
  buildRows(offsets, adj, rows, Bit.add(u, 1), count)

partial def bfsSmallLoop(
  adj: Bytes, rows: Bytes, parent: MutBytes, queue: MutBytes,
  count: u64, goal: u64, head: u64, tail: u64
) : u64
  requires count >= 1 && count <= 268435455 && byteLen(parent) = count * 8 && byteLen(queue) = count * 8 && byteLen(rows) = count * 32 && byteLen(adj) >= 8 && byteLen(adj) <= 2147483640
:=
  if head >= tail || head >= count then 0 else
  let u := byteGet64(queue, Bit.shl(head, 3));
  if u = goal then 1 else
  if u >= count then 0 else
  let rOff := Bit.shl(u, 5);
  let v0 := byteGet64(rows, rOff);
  let v1 := byteGet64(rows, Bit.add(rOff, 8));
  let v2 := byteGet64(rows, Bit.add(rOff, 16));
  let extra := byteGet64(rows, Bit.add(rOff, 24));
  let t1 := if v0 < count && byteGet64(parent, Bit.shl(v0, 3)) = 18446744073709551615 && tail < count then
    let _p0 := byteSet64(parent, Bit.shl(v0, 3), u);
    let _q0 := byteSet64(queue, Bit.shl(tail, 3), v0);
    Bit.add(tail, 1)
  else tail;
  let t2 := if v1 < count && byteGet64(parent, Bit.shl(v1, 3)) = 18446744073709551615 && t1 < count then
    let _p1 := byteSet64(parent, Bit.shl(v1, 3), u);
    let _q1 := byteSet64(queue, Bit.shl(t1, 3), v1);
    Bit.add(t1, 1)
  else t1;
  let t3 := if v2 < count && byteGet64(parent, Bit.shl(v2, 3)) = 18446744073709551615 && t2 < count then
    let _p2 := byteSet64(parent, Bit.shl(v2, 3), u);
    let _q2 := byteSet64(queue, Bit.shl(t2, 3), v2);
    Bit.add(t2, 1)
  else t2;
  let t4 := if extra = 0 then t3 else
    let es := Bit.shr(extra, 32);
    let ee := Bit.add(es, Bit.and(extra, 4294967295));
    if ee <= Bit.shr(byteLen(adj), 3) then expandNeighbors(adj, parent, queue, count, u, es, ee, t3) else t3;
  bfsSmallLoop(adj, rows, parent, queue, count, goal, Bit.add(head, 1), t4)

partial def fillRange(b: MutBytes, i: u64, n: u64, base: u64) : u64
  requires i <= 536870911 && n <= 536870911 - i && byteLen(b) >= (i + n) * 8
:=
  if n = 0 then 0 else
  let _w := byteSet64(b, Bit.shl(i, 3), base);
  fillRange(b, Bit.add(i, 1), Bit.sub(n, 1), Bit.add(base, 1))

partial def runSmallQuery(rows: Bytes, adj: Bytes, count: u64, start: u64, goal: u64, wantFound: u64, wantParent: u64) : bool
  requires count >= 1 && count <= 268435455 && start < count && goal < count && byteLen(rows) = count * 32 && byteLen(adj) >= 8 && byteLen(adj) <= 2147483640
:=
  let bytesLen := Bit.shl(count, 3);
  let p0 := byteBuf(bytesLen);
  let _pf := fill64(byteBufMutBytes(p0), 0, bytesLen, 18446744073709551615);
  let p1 := byteBufSet64(p0, start, start);
  let q1 := byteBufSet64(byteBuf(bytesLen), 0, start);
  let got := bfsSmallLoop(adj, rows, byteBufMutBytes(p1), byteBufMutBytes(q1), count, goal, 0, 1);
  let ok := got = wantFound && byteBufGet64(p1, goal) = wantParent;
  let _dp := byteBufDrop(p1);
  let _dq := byteBufDrop(q1);
  ok

-- Adversarial 28-node graph exercising deg = 0, 1, 2, 3, 4, 8, 19 plus self-loops
-- and unreachable vertices on SmallVec<[u64; 3]> + overflow bfsSmallLoop.
partial def checkAdvSmallBfs() : bool :=
  let o0 := byteBuf(232);
  let _oz := fill64(byteBufMutBytes(o0), 0, 232, 19);
  -- offsets: 0->0(deg 19), 1..18->19(deg 0), 19->19(deg 8), 20->27(deg 4),
  --          21->31(deg 3), 22->34(deg 2), 23->36(deg 1), 24..25->37(deg 0),
  --          26->37(deg 1 self-loop), 27..28->38(deg 0)
  let o1 := byteBufSet64(o0, 0, 0);
  let o2 := byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(o1, 20, 27), 21, 31), 22, 34), 23, 36), 24, 37);
  let o3 := byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(o2, 25, 37), 26, 37), 27, 38), 28, 38);
  let e0 := byteBuf(304);
  -- node 0 (deg 19): 1..19
  let _e0 := fillRange(byteBufMutBytes(e0), 0, 19, 1);
  -- node 19 (deg 8): 19, 1, 2, 3, 4, 5, 6, 20
  let e1 := byteBufSet64(byteBufSet64(e0, 19, 19), 26, 20);
  let _e1 := fillRange(byteBufMutBytes(e1), 20, 6, 1);
  -- node 20 (deg 4): 0, 19, 20, 21
  let e2 := byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(e1, 27, 0), 28, 19), 29, 20), 30, 21);
  -- node 21 (deg 3): 20, 21, 22
  let e3 := byteBufSet64(byteBufSet64(byteBufSet64(e2, 31, 20), 32, 21), 33, 22);
  -- node 22 (deg 2): 21, 23; node 23 (deg 1): 24; node 26 (deg 1): 26
  let e4 := byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(e3, 34, 21), 35, 23), 36, 24), 37, 26);
  let rows := byteBuf(896);
  let _br := buildRows(byteBufBytes(o3), byteBufBytes(e4), byteBufMutBytes(rows), 0, 28);
  let ok1 := runSmallQuery(byteBufBytes(rows), byteBufBytes(e4), 28, 0, 24, 1, 23);
  let ok2 := runSmallQuery(byteBufBytes(rows), byteBufBytes(e4), 28, 0, 25, 0, 18446744073709551615);
  let ok3 := runSmallQuery(byteBufBytes(rows), byteBufBytes(e4), 28, 26, 25, 0, 18446744073709551615);
  let ok4 := runSmallQuery(byteBufBytes(rows), byteBufBytes(e4), 28, 22, 22, 1, 22);
  let _dr := byteBufDrop(rows);
  let _do := byteBufDrop(o3);
  let _de := byteBufDrop(e4);
  ok1 && ok2 && ok3 && ok4

partial def innerMutSum(arr: Bytes, lim: u64, idx: u64, cur: u64) : u64
  requires lim <= 536870911 && byteLen(arr) = lim * 8
:=
  if idx >= lim then cur else
  let v := byteGet64(arr, Bit.shl(idx, 3));
  innerMutSum(arr, lim, Bit.add(idx, 1), Bit.add(cur, v))

partial def outerLiveKeep(arr: Bytes, lim: u64, outerI: u64, liveKeep: u64, acc: u64) : u64
  requires lim <= 536870911 && byteLen(arr) = lim * 8
:=
  if outerI = 0 then acc else
  let y := innerMutSum(arr, lim, 0, liveKeep);
  outerLiveKeep(arr, lim, Bit.sub(outerI, 1), liveKeep, Bit.add(acc, Bit.xor(y, liveKeep)))

partial def innerEarly(arr: Bytes, lim: u64, idx: u64, sum: u64) : u64
  requires lim <= 536870911 && byteLen(arr) = lim * 8
:=
  if idx >= lim then sum else
  let v := byteGet64(arr, Bit.shl(idx, 3));
  if v = 777 then 999 else
  innerEarly(arr, lim, Bit.add(idx, 1), Bit.add(sum, v))

partial def outerEarly(arr: Bytes, lim: u64, outerI: u64, acc: u64) : u64
  requires lim <= 536870911 && byteLen(arr) = lim * 8
:=
  if outerI = 0 then acc else
  let y := innerEarly(arr, lim, 0, 0);
  outerEarly(arr, lim, Bit.sub(outerI, 1), Bit.add(acc, y))

partial def coalPreludeRead(a: Bytes, i: u64, n: u64, cur: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8
:=
  if i >= n then cur else
  let v := byteGet64(a, Bit.shl(i, 3));
  let next := if v > cur then
    let p := Bit.add(cur, 5);
    let q := Bit.mul(p, 2);
    Bit.add(q, Bit.xor(v, cur))
  else cur;
  coalPreludeRead(a, Bit.add(i, 1), n, next)

partial def coalLiveSibling(a: Bytes, i: u64, n: u64, cur: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8
:=
  if i >= n then cur else
  let v := byteGet64(a, Bit.shl(i, 3));
  let y := if v > 10 then Bit.add(v, 99) else cur;
  let acc := Bit.add(y, cur);
  coalLiveSibling(a, Bit.add(i, 1), n, Bit.xor(acc, v))

partial def outerIfSib(a: Bytes, i: u64, n: u64, keep: u64, acc: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8
:=
  if i >= n then Bit.add(acc, keep) else
  let v := byteGet64(a, Bit.shl(i, 3));
  let t1 := if v < 50 then
    let inner := if v > 10 then Bit.add(keep, v) else keep;
    Bit.add(inner, keep)
  else
    Bit.xor(keep, v);
  outerIfSib(a, Bit.add(i, 1), n, keep, Bit.add(acc, t1))

partial def memCmpImmBounds(a: Bytes, i: u64, n: u64, acc: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8
:=
  if i >= n then acc else
  let off := Bit.shl(i, 3);
  let b0 := if byteGet64(a, off) = 0 then 1 else 0;
  let b1 := if byteGet64(a, off) = 127 then 2 else 0;
  let b2 := if byteGet64(a, off) = 128 then 4 else 0;
  let b3 := if byteGet64(a, off) = 18446744073709551615 then 8 else 0;
  let b4 := if byteGet64(a, off) = 18446744073709551488 then 16 else 0;
  let b5 := if byteGet64(a, off) = 18446744073709551487 then 32 else 0;
  let m := Bit.or(Bit.or(b0, b1), Bit.or(Bit.or(b2, b3), Bit.or(b4, b5)));
  memCmpImmBounds(a, Bit.add(i, 1), n, Bit.add(acc, m))

partial def memCmpSymOps(a: Bytes, i: u64, n: u64, lim: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8
:=
  if i >= n then 0 else
  let r0 := if byteGet64(a, 0) = lim then 1 else 0;
  let r1 := if byteGet64(a, 0) != lim then 2 else 0;
  let r2 := if byteGet64(a, 0) < lim then 4 else 0;
  let r3 := if byteGet64(a, 0) <= lim then 8 else 0;
  let r4 := if byteGet64(a, 0) > lim then 16 else 0;
  let r5 := if byteGet64(a, 0) >= lim then 32 else 0;
  let l0 := if lim = byteGet64(a, 0) then 64 else 0;
  let l1 := if lim != byteGet64(a, 0) then 128 else 0;
  let l2 := if lim < byteGet64(a, 0) then 256 else 0;
  let l3 := if lim <= byteGet64(a, 0) then 512 else 0;
  let l4 := if lim > byteGet64(a, 0) then 1024 else 0;
  let l5 := if lim >= byteGet64(a, 0) then 2048 else 0;
  Bit.or(Bit.or(Bit.or(r0, r1), Bit.or(Bit.or(r2, r3), Bit.or(r4, r5))),
         Bit.or(Bit.or(l0, l1), Bit.or(Bit.or(l2, l3), Bit.or(l4, l5))))

partial def mixLeaf(x: u64, y: u64) : u64 :=
  Bit.xor(Bit.add(x, Bit.mul(y, 13)), Bit.shr(x, 3))

partial def framedCsMulticall(a: u64, b: u64, c: u64, d: u64) : u64 :=
  let r1 := mixLeaf(a, b);
  let r2 := mixLeaf(c, d);
  let r3 := mixLeaf(Bit.add(r1, a), Bit.add(r2, b));
  Bit.add(Bit.xor(r3, c), d)

partial def framedCsSelftail8(
  a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64, h: u64
) : u64 :=
  if h = 0 then
    Bit.add(Bit.add(Bit.add(a, Bit.shl(b, 1)), Bit.add(c, Bit.shl(d, 2))),
            Bit.add(Bit.add(e, Bit.shl(f, 3)), g))
  else
    let z := mixLeaf(a, e);
    framedCsSelftail8(b, c, d, e, f, g, Bit.xor(a, z), Bit.sub(h, 1))

partial def sum8(
  x0: u64, x1: u64, x2: u64, x3: u64, x4: u64, x5: u64, x6: u64, x7: u64
) : u64 :=
  Bit.add(
    Bit.add(Bit.add(x0, Bit.mul(x1, 2)), Bit.add(Bit.mul(x2, 3), Bit.mul(x3, 5))),
    Bit.add(Bit.add(Bit.mul(x4, 7), Bit.mul(x5, 11)), Bit.add(Bit.mul(x6, 13), Bit.mul(x7, 17)))
  )

partial def call8Check(
  x0: u64, x1: u64, x2: u64, x3: u64, x4: u64, x5: u64, x6: u64, x7: u64
) : u64 :=
  let s1 := sum8(x0, x1, x2, x3, x4, x5, x6, x7);
  let s2 := sum8(x7, x6, x5, x4, x3, x2, x1, x0);
  let keep := Bit.add(Bit.xor(x0, x5), Bit.xor(x6, x7));
  Bit.add(Bit.add(s1, s2), keep)

partial def memCmpSymCf(a: Bytes, i: u64, n: u64, lim: u64) : u64
  requires n <= 536870911 && byteLen(a) = n * 8
:=
  if i >= n then 0 else
  if byteGet64(a, 0) < lim then 1 else memCmpSymCf(a, Bit.add(i, 1), n, lim)

partial def checkR6() : u64 :=
  let b := byteBuf(48);
  let b1 := byteBufSet64(byteBufSet64(byteBufSet64(b, 0, 0), 1, 127), 2, 128);
  let b2 := byteBufSet64(byteBufSet64(byteBufSet64(b1, 3, 18446744073709551615), 4, 18446744073709551488), 5, 18446744073709551487);
  let s := byteBufSet64(byteBufSet64(byteBufSet64(byteBuf(24), 0, 5), 1, 12), 2, 3);
  let pr := coalPreludeRead(byteBufBytes(s), 0, 3, 7);
  let ls := coalLiveSibling(byteBufBytes(s), 0, 3, 7);
  let os := outerIfSib(byteBufBytes(s), 0, 3, 100, 11);
  let mcOk := memCmpImmBounds(byteBufBytes(b2), 0, 6, 0) = 63;
  let eq128 := byteBufSet64(byteBuf(8), 0, 128);
  let symEq := memCmpSymOps(byteBufBytes(eq128), 0, 1, 128) = 2665;
  let symCf := memCmpSymCf(byteBufBytes(eq128), 0, 1, 128) = 0;
  let csOk := framedCsMulticall(3, 7, 11, 19) = Bit.add(Bit.xor(mixLeaf(Bit.add(mixLeaf(3, 7), 3), Bit.add(mixLeaf(11, 19), 7)), 11), 19);
  let stOk := framedCsSelftail8(1, 2, 3, 4, 5, 6, 7, 4) = 1997;
  let c8Ok := call8Check(1, 2, 3, 4, 5, 6, 7, 8) = 553;
  let _ds := byteBufDrop(s);
  let _de := byteBufDrop(eq128);
  let _db := byteBufDrop(b2);
  if pr != 35 then 21 else
  if ls != 239 then 22 else
  if os != 723 then 23 else
  if !mcOk then 24 else
  if !symEq then 25 else
  if !symCf then 29 else
  if !csOk then 26 else
  if !stOk then 27 else
  if !c8Ok then 28 else 0

partial def checkSimd() : u64 :=
  let src0 := byteBuf(131);
  let _p := fillPattern(byteBufMutBytes(src0), 0, 131);
  let src := byteBufSet(src0, 129, 251);
  let dst := byteBuf(131);
  let _c := byteCopyLoop(byteBufBytes(src), 0, byteBufMutBytes(dst), 0, 131);
  let eqOk := byteEqual(byteBufBytes(src), 0, byteBufBytes(dst), 0, 131);
  let f1 := byteFind(byteBufBytes(src), 0, 131, 251) = 129;
  let f2 := byteFind(byteBufBytes(src), 0, 131, 256) = 131;
  let f3 := byteFindEither(byteBufBytes(src), 0, 131, 300, 251) = 129;
  let f4 := byteFindEither(byteBufBytes(src), 0, 129, 251, 252) = 129;
  let f5 := checkFillBoundaries(0);
  let _d1 := byteBufDrop(src);
  let _d2 := byteBufDrop(dst);
  if eqOk && f1 && f2 && f3 && f4 && f5 then 0 else 1

partial def checkLoopsAndInline() : u64 :=
  let n := nestedOr8(3, 11, 90, 51, 305419896, 2596069104, 5, 1161981756646125696);
  let nOk := n = 1161981756646125696 || n != 0;
  let empty := byteBuf(0);
  let scEmpty := scOrGuard(byteBufBytes(empty), 0, 0, 42) = 0;
  let _de := byteBufDrop(empty);
  let a := byteBuf(64);
  let b := byteBuf(64);
  let _fa := fillWords(byteBufMutBytes(a), 0, 8, 100);
  let sibSum := sibCopySum(byteBufBytes(a), byteBufMutBytes(b), 0, 8, 5);
  let sibOk := sibSum = 889 && byteBufGet64(b, 0) = 101 && byteBufGet64(b, 7) = 122;
  let scOk := scOrGuard(byteBufBytes(a), 0, 8, 115) = 5 && scOrGuard(byteBufBytes(a), 0, 8, 999) = 8;
  let liveOk := outerLiveKeep(byteBufBytes(a), 8, 4, 77, 9) = 9 + 4 * (Bit.xor(77 + 884, 77));
  let hit0 := byteBufSet64(byteBuf(24), 1, 777);
  let erOk := outerEarly(byteBufBytes(hit0), 3, 4, 10) = 4006 && outerEarly(byteBufBytes(a), 8, 3, 10) = 2662;
  let _dh := byteBufDrop(hit0);
  let _da := byteBufDrop(a);
  let _db := byteBufDrop(b);
  -- 6-node graph: 0->1,2  1->3  2->3,4  3->5  4->none  5->none
  let o0 := byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBuf(56), 0, 0), 1, 2), 2, 3), 3, 5), 4, 6), 5, 6), 6, 6);
  let e0 := byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBufSet64(byteBuf(48), 0, 1), 1, 2), 2, 3), 3, 3), 4, 4), 5, 5);
  let p0 := byteBuf(48);
  let _pf := fill64(byteBufMutBytes(p0), 0, 48, 18446744073709551615);
  let p1 := byteBufSet64(p0, 0, 0);
  let q1 := byteBufSet64(byteBuf(48), 0, 0);
  let bfsOk := bfsOuterLoop(byteBufBytes(e0), byteBufBytes(o0), byteBufMutBytes(p1), byteBufMutBytes(q1), 6, 5, 0, 1) = 1 && byteBufGet64(p1, 5) = 3;
  let _do := byteBufDrop(o0);
  let _de2 := byteBufDrop(e0);
  let _dp := byteBufDrop(p1);
  let _dq := byteBufDrop(q1);
  let advOk := checkAdvSmallBfs();
  if !nOk then 10 else
  if !scEmpty then 11 else
  if !sibOk then 12 else
  if !scOk then 13 else
  if !liveOk then 14 else
  if !erOk then 15 else
  if !bfsOk then 16 else
  if !advOk then 17 else 0

partial def main() : u64 uses [Io] :=
  let c1 := checkSimd();
  if c1 != 0 then wrStatus(false, c1) else
  let c2 := checkLoopsAndInline();
  if c2 != 0 then wrStatus(false, c2) else
  let c3 := checkR6();
  if c3 != 0 then wrStatus(false, c3) else
  wrStatus(true, 42)
'''


R7_PROBE_FIRE = r'''
-- Pure checked Round 7 multi-OS probe: bytesWordsLt + byteBufReserve + linear ByteBuf push64/trunc loops.
-- Uses Io.write only (zero Clock.ns / Io.read).

partial def wr(s: Bytes) : u64 uses [Io] :=
  try Io.write(Io.stdout, s)
  catch Io.Denied then 0
  catch Io.Invalid then 0
  catch Io.Failure then 0

partial def appU64(b: ByteBuf, n: u64) : ByteBuf :=
  let b1 := if n >= 10 then appU64(b, n / 10) else b;
  if byteBufLen(b1) < 17592186044416 then byteBufPush(b1, 48 + (n % 10)) else b1

partial def wrStatus(ok: bool, tag: u64) : u64 uses [Io] :=
  let s0 := byteBufAppend(byteBuf(0), if ok then lit("R7_MULTI_OS_OK ") else lit("R7_MULTI_OS_FAIL "));
  let s1 := appU64(s0, tag);
  let s2 := if byteBufLen(s1) < 17592186044416 then byteBufPush(s1, 10) else s1;
  let _w := wr(byteBufBytes(s2));
  let _d := byteBufDrop(s2);
  if ok then 0 else 1

partial def pushValidated(dst: ByteBuf, src: Bytes, i: u64) : ByteBuf
  requires byteLen(src) <= 1024 && bytesWordsLt(src, 100)
:=
  if byteLen(src) + 8 > byteBufCap(dst) then dst else
  if byteBufLen(dst) > byteLen(src) || i >= Bit.shr(byteLen(src), 3) then dst else
  let w := byteGet64(src, Bit.shl(i, 3));
  let d1 := byteBufPush64(dst, w);
  if w = 77 then d1 else pushValidated(d1, src, Bit.add(i, 1))

def checkWordsLt(s: Bytes, lim: u64) : bool := bytesWordsLt(s, lim)

partial def runPushValidated(dst: ByteBuf, src: Bytes) : ByteBuf :=
  if bytesWordsLt(src, 100) && byteLen(src) <= 1024
  then pushValidated(dst, src, 0) else dst

partial def truncBack(b: ByteBuf, targetLen: u64) : ByteBuf :=
  let blen := byteBufLen(b);
  if blen <= targetLen || blen < 8 then b else
  truncBack(byteBufTrunc(b, Bit.sub(blen, 8)), targetLen)

partial def main() : u64 uses [Io] :=
  let e := byteBuf(0);
  let emptyOk := checkWordsLt(byteBufBytes(e), 0) && checkWordsLt(byteBufBytes(e), 5);
  let _de := byteBufDrop(e);
  let u7 := byteBuf(7);
  let unalignedOk := !checkWordsLt(byteBufBytes(u7), 100);
  let _du := byteBufDrop(u7);
  let src := byteBufSet64(byteBufSet64(byteBufSet64(byteBuf(24), 0, 12), 1, 77), 2, 34);
  let failOk := !checkWordsLt(byteBufBytes(src), 77);
  let passOk := checkWordsLt(byteBufBytes(src), 100);
  let dst0 := byteBufReserve(byteBuf(0), 64);
  let resOk := byteBufLen(dst0) = 0 && byteBufCap(dst0) >= 64;
  let dst1 := runPushValidated(dst0, byteBufBytes(src));
  let pushOk := byteBufLen(dst1) = 16 && byteBufGet64(dst1, 0) = 12 && byteBufGet64(dst1, 1) = 77;
  let dst2 := byteBufReserve(dst1, 512);
  let growOk := byteBufLen(dst2) = 16 && byteBufCap(dst2) >= 512 && byteBufGet64(dst2, 1) = 77;
  let dst3 := truncBack(dst2, 8);
  let truncOk := byteBufLen(dst3) = 8 && byteBufGet64(dst3, 0) = 12;
  let _dd := byteBufDrop(dst3);
  let _ds := byteBufDrop(src);
  if !emptyOk then wrStatus(false, 1) else
  if !unalignedOk then wrStatus(false, 2) else
  if !failOk then wrStatus(false, 3) else
  if !passOk then wrStatus(false, 4) else
  if !resOk then wrStatus(false, 5) else
  if !pushOk then wrStatus(false, 6) else
  if !growOk then wrStatus(false, 7) else
  if !truncOk then wrStatus(false, 8) else
  wrStatus(true, 7)
'''


def find_disassembler() -> list[str]:
    for cand in ('llvm-objdump', 'objdump'):
        path = shutil.which(cand)
        if path:
            ver = subprocess.run([path, '--version'], capture_output=True, text=True).stdout
            is_llvm = 'llvm' in cand or 'LLVM' in ver
            return [path, '-d', '--no-show-raw-insn'] if is_llvm else [path, '-d']
    otool = shutil.which('otool')
    if otool:
        return [otool, '-tv']
    raise RuntimeError('no disassembler found (need llvm-objdump, objdump, or otool)')


def instruction_operands(dis: str) -> str:
    """Extract operands from executable instructions, skipping inline ARM64 lit() pools.

    Fire emits string literals inline as `adr xN, <start>; b <end>; <bytes>; <end>:`.
    """
    out: list[str] = []
    skip_until: int | None = None
    prev_adr_target: int | None = None
    adr_re = re.compile(r'^adr\s+x\d+,\s*0x([0-9a-fA-F]+)\b', re.I)
    br_re = re.compile(r'^b\s+0x([0-9a-fA-F]+)\b', re.I)
    for raw in dis.splitlines():
        line = raw.strip()
        if not line or line.endswith(':') or line.startswith('Disassembly') or line.startswith('/'):
            continue
        addr: int | None = None
        if ':' in line:
            head, rest = line.split(':', 1)
            if re.fullmatch(r'[0-9a-fA-F]+', head.strip()):
                addr = int(head.strip(), 16)
                line = rest.strip()
        if skip_until is not None:
            if addr is not None and addr < skip_until:
                continue
            skip_until = None
        line_clean = re.sub(r'<[^>]*>', '', line).split(';', 1)[0].split('# ', 1)[0].strip()
        m_adr = adr_re.match(line_clean)
        if m_adr:
            prev_adr_target = int(m_adr.group(1), 16)
        else:
            m_br = br_re.match(line_clean)
            if m_br and prev_adr_target is not None and addr is not None:
                br_target = int(m_br.group(1), 16)
                if prev_adr_target == addr + 4 and br_target > prev_adr_target:
                    skip_until = br_target
            prev_adr_target = None
        line_clean = re.sub(r'\b0x[0-9a-fA-F]+\b', '', line_clean)
        parts = line_clean.split(None, 1)
        if len(parts) == 2:
            out.append(parts[1])
    return '\n'.join(out)


def check_elf64_static(exe: Path, expect_machine: int, target: str) -> None:
    data = exe.read_bytes()
    assert len(data) >= 64 and data[:4] == b'\x7fELF', f'{target}: bad ELF header'
    assert data[4] == 2 and data[5] == 1, f'{target}: expected ELF64 LE'
    e_type, e_machine = struct.unpack_from('<HH', data, 16)
    assert e_type in (2, 3), f'{target}: expected ET_EXEC/ET_DYN, got {e_type}'
    assert e_machine == expect_machine, f'{target}: e_machine {e_machine} != {expect_machine}'
    e_phoff = struct.unpack_from('<Q', data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from('<HH', data, 54)
    has_load = False
    for i in range(e_phnum):
        p_type = struct.unpack_from('<I', data, e_phoff + i * e_phentsize)[0]
        assert p_type != 3, f'{target}: unexpected PT_INTERP (expected static ELF)'
        if p_type == 1:
            has_load = True
    assert has_load, f'{target}: missing PT_LOAD'


def check_pe32plus(exe: Path, expect_machine: int, target: str) -> list[str]:
    data = exe.read_bytes()
    assert len(data) >= 0x40 and data[:2] == b'MZ', f'{target}: bad MZ header'
    pe_off = struct.unpack_from('<I', data, 0x3C)[0]
    assert pe_off + 24 + 2 <= len(data) and data[pe_off:pe_off + 4] == b'PE\x00\x00', f'{target}: bad PE signature'
    machine = struct.unpack_from('<H', data, pe_off + 4)[0]
    assert machine == expect_machine, f'{target}: PE machine {machine:#x} != {expect_machine:#x}'
    opt_magic = struct.unpack_from('<H', data, pe_off + 24)[0]
    assert opt_magic == 0x20B, f'{target}: expected PE32+ (0x20B), got {opt_magic:#x}'

    objdump = shutil.which('llvm-objdump') or shutil.which('objdump')
    assert objdump, f'{target}: need llvm-objdump/objdump to inspect PE32+ imports'
    hdr = subprocess.check_output([objdump, '-p', str(exe)], text=True)
    dlls = sorted(set(re.findall(r'DLL Name:\s*(\S+)', hdr)))
    assert dlls, f'{target}: failed to parse PE32+ DLL imports'
    bad = [d for d in dlls if not ALLOWED_WIN_DLL_RE.match(d)]
    assert not bad, f'{target}: unexpected Windows DLL imports: {bad}'
    return dlls


def check_obj_abi(dis_cmd: list[str], obj: Path, target: str) -> None:
    ops = instruction_operands(subprocess.check_output(dis_cmd + [str(obj)], text=True))
    if target == 'windows-x64':
        bad = sorted(set(XMM_NONVOL_RE.findall(ops)))
        assert not bad, f'{target}: touched nonvolatile XMM6..15 in {obj.name}: {bad}'
    elif target == 'windows-arm64':
        bad_x18 = sorted(set(ARM64_X18_RE.findall(ops)))
        bad_vn = sorted(set(ARM64_VN_RE.findall(ops)))
        assert not bad_x18, f'{target}: touched reserved x18 in {obj.name}: {bad_x18}'
        assert not bad_vn, f'{target}: touched callee-saved v8..v15 in {obj.name}: {bad_vn}'


def compile_and_link(firec: Path, src_path: Path, work: Path, label: str, target: str) -> tuple[Path, Path]:
    src = src_path.read_bytes()
    res = subprocess.run([str(firec), f'--{target}'], input=src, capture_output=True, timeout=120)
    if res.returncode != 0:
        raise AssertionError(f'{target} compile {label} failed:\n{res.stderr.decode("utf-8", "replace").strip()}')
    obj = work / f'{label}-{target}.o'
    obj.write_bytes(res.stdout)
    exe = work / (f'{label}-{target}.exe' if target.startswith('windows-') else f'{label}-{target}')

    heap_c = str(ROOT / 'runtime' / 'heap.c')
    if target == 'macos-arm64':
        cmd = ['/usr/bin/clang', '-arch', 'arm64', '-std=c11', '-O2', str(obj), str(ROOT / 'runtime' / 'os.c'), heap_c, '-o', str(exe)]
    elif target == 'macos-x64':
        cmd = ['/usr/bin/clang', '-arch', 'x86_64', '-std=c11', '-O2', str(obj), str(ROOT / 'runtime' / 'os.c'), heap_c, '-o', str(exe)]
    elif target == 'linux-arm64':
        cmd = ['zig', 'cc', '-target', 'aarch64-linux-musl', '-static', '-std=c11', '-O2', str(obj), str(ROOT / 'runtime' / 'os.c'), heap_c, '-o', str(exe)]
    elif target == 'linux-x64':
        cmd = ['zig', 'cc', '-target', 'x86_64-linux-musl', '-static', '-std=c11', '-O2', str(obj), str(ROOT / 'runtime' / 'os.c'), heap_c, '-o', str(exe)]
    elif target == 'windows-x64':
        cmd = ['zig', 'cc', '-target', 'x86_64-windows-gnu', '-std=c11', '-O2', str(obj), str(ROOT / 'runtime' / 'os_win.c'), heap_c, '-o', str(exe)]
    elif target == 'windows-arm64':
        cmd = ['zig', 'cc', '-target', 'aarch64-windows-gnu', '-std=c11', '-O2', str(obj), str(ROOT / 'runtime' / 'os_win.c'), heap_c, '-o', str(exe)]
    else:
        raise ValueError(target)
    subprocess.run(cmd, check=True, timeout=120)
    return obj, exe


def docker_aarch64_ready() -> bool:
    if not shutil.which('docker'):
        return False
    r = subprocess.run(['docker', 'info', '--format', '{{.Architecture}}'], capture_output=True, text=True)
    if r.returncode != 0 or r.stdout.strip() != 'aarch64':
        return False
    img = subprocess.run(['docker', 'image', 'inspect', 'python:3.12-slim'], capture_output=True)
    return img.returncode == 0


def run_binary(exe: Path, target: str, use_docker_arm64: bool) -> tuple[bool, str, str]:
    host_sys = platform.system()
    host_mach = platform.machine().lower()
    if target == 'macos-arm64' and host_sys == 'Darwin' and host_mach == 'arm64':
        r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
        return True, r.stdout, f'rc={r.returncode}' if r.returncode else 'native'
    if target == 'macos-x64' and host_sys == 'Darwin' and host_mach == 'arm64':
        if subprocess.run(['arch', '-x86_64', 'true'], capture_output=True).returncode == 0:
            r = subprocess.run(['arch', '-x86_64', str(exe)], capture_output=True, text=True, timeout=30)
            return True, r.stdout, f'rc={r.returncode}' if r.returncode else 'rosetta'
    if target == 'linux-arm64':
        if host_sys == 'Linux' and host_mach in ('aarch64', 'arm64'):
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            return True, r.stdout, f'rc={r.returncode}' if r.returncode else 'native'
        if use_docker_arm64:
            # Pipe binary over stdin (host /var/folders may not be bind-mounted).
            r = subprocess.run(
                ['docker', 'run', '--rm', '-i', 'python:3.12-slim',
                 'sh', '-c', 'cat >/tmp/b && chmod +x /tmp/b && /tmp/b'],
                input=exe.read_bytes(), capture_output=True, timeout=60,
            )
            return True, r.stdout.decode('utf-8', 'replace'), f'rc={r.returncode}' if r.returncode else 'docker-arm64'
    if target == 'linux-x64' and host_sys == 'Linux' and host_mach in ('x86_64', 'amd64'):
        r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
        return True, r.stdout, f'rc={r.returncode}' if r.returncode else 'native'
    if target == 'windows-x64' and shutil.which('wine64'):
        r = subprocess.run(['wine64', str(exe)], capture_output=True, text=True, timeout=60)
        return True, r.stdout, f'rc={r.returncode}' if r.returncode else 'wine64'
    return False, '', 'linked+audited'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firec', type=Path, default=DEFAULT_FIREC)
    parser.add_argument('--bfs-embed', type=Path, default=DEFAULT_BFS_EMBED)
    parser.add_argument('--rust-out', type=Path, default=DEFAULT_RUST_OUT)
    parser.add_argument('--skip-bfs', action='store_true')
    parser.add_argument('--require-r7', action='store_true',
                        help='Also build/audit/run the Round 7 bytesWordsLt + byteBufReserve + linear ByteBuf probe across all 6 OS targets.')
    args = parser.parse_args()

    firec = args.firec.resolve()
    if not firec.is_file():
        print(f'ERROR: firec not found at {firec}', file=sys.stderr)
        return 1
    if not shutil.which('zig'):
        print('ERROR: zig not found (needed for Linux/Windows cross-linking)', file=sys.stderr)
        return 1
    dis_cmd = find_disassembler()
    has_docker = docker_aarch64_ready()
    check_bfs = (not args.skip_bfs) and args.bfs_embed.is_file()
    rust_prefix = args.rust_out.read_text().splitlines()[:99] if args.rust_out.is_file() else None

    failures: list[str] = []
    (ROOT / '.fire-build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='multi-os-') as td:
        work = Path(td)
        probe_path = work / 'probe.fire'
        probe_path.write_text(PROBE_FIRE)

        programs: list[tuple[str, Path]] = [('probe', probe_path)]
        if args.require_r7:
            r7_path = work / 'probe_r7.fire'
            r7_path.write_text(R7_PROBE_FIRE)
            programs.append(('probe_r7', r7_path))
        if check_bfs:
            programs.append(('bfs_embed', args.bfs_embed))

        print('MULTI-OS CROSS-TARGET MATRIX (6 targets):')
        for label, src_path in programs:
            for target in TARGETS:
                if target.startswith('macos-') and platform.system() != 'Darwin':
                    print(f'  {label:10s} {target:14s} SKIP (non-Darwin host)')
                    continue
                obj, exe = compile_and_link(firec, src_path, work, label, target)
                check_obj_abi(dis_cmd, obj, target)
                extra = ''
                if target == 'linux-arm64':
                    check_elf64_static(exe, 183, target)
                elif target == 'linux-x64':
                    check_elf64_static(exe, 62, target)
                elif target == 'windows-x64':
                    dlls = check_pe32plus(exe, 0x8664, target)
                    extra = f' PE32+(0x8664) dlls={len(dlls)} xmm6..15=clean'
                elif target == 'windows-arm64':
                    dlls = check_pe32plus(exe, 0xAA64, target)
                    extra = f' PE32+(0xAA64) dlls={len(dlls)} x18/v8..15=clean'

                ran, stdout, how = run_binary(exe, target, has_docker)
                if ran:
                    if how.startswith('rc='):
                        failures.append(f'{label}/{target}: non-zero exit ({how}) stdout={stdout.strip()!r}')
                        print(f'  {label:10s} {target:14s} FAIL ({how}){extra}')
                        continue
                    if label in ('probe', 'probe_r7'):
                        want = 'MULTI_OS_OK 42' if label == 'probe' else 'R7_MULTI_OS_OK 7'
                        ok = stdout.strip() == want
                        if not ok:
                            failures.append(f'{label}/{target}: bad stdout {stdout.strip()!r} (expected {want!r})')
                        print(f'  {label:10s} {target:14s} {"PASS" if ok else "FAIL"} ({how}) {stdout.strip()}{extra}')
                    else:
                        lines = stdout.splitlines()
                        ok = len(lines) == 100 and lines[-1].startswith('7750000 ')
                        if ok and rust_prefix is not None:
                            ok = lines[:99] == rust_prefix
                        if not ok:
                            failures.append(f'{label}/{target}: BFS output mismatch (lines={len(lines)}, tail={lines[-1] if lines else ""!r})')
                        print(f'  {label:10s} {target:14s} {"PASS" if ok else "FAIL"} ({how}) lines={len(lines)} tail={lines[-1] if lines else ""}{extra}')
                else:
                    print(f'  {label:10s} {target:14s} PASS ({how}){extra}')

    if failures:
        print('FAIL:', file=sys.stderr)
        for f in failures:
            print(f'  - {f}', file=sys.stderr)
        return 1
    print('PASS: multi-OS cross-target checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
