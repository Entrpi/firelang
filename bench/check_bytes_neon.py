#!/usr/bin/env python3
"""Differential verifier for compiler-emitted checked Bytes NEON kernels:
compiles the exact same Z3-checked Fire code with --lib (NEON) and
--lib-reference (scalar), verifies identical results across edge cases
and random fuzz inputs, and inspects macOS/Linux ARM64 disassembly.
"""
from pathlib import Path
import platform
import random
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'

KERNELS_FIRE = '''
partial def byteFind(buf: Bytes, i: u64, stop: u64, target: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = target then i else
  byteFind(buf, i + 1, stop, target)

partial def byteFind2(buf: Bytes, i: u64, stop: u64, delta: u64, b0: u64, b1: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) || delta >= byteLen(buf) - i then stop else
  if byteGet(buf, i) = b0 && byteGet(buf, i + delta) = b1 then i else
  byteFind2(buf, i + 1, stop, delta, b0, b1)

partial def byteCopy(src: Bytes, sOff: u64, dst: MutBytes, dOff: u64, n: u64) : u64 :=
  if n = 0 || sOff >= byteLen(src) || dOff >= byteLen(dst) then n else
  let w := byteSet(dst, dOff, byteGet(src, sOff));
  byteCopy(src, sOff + 1, dst, dOff + 1, n - 1)

partial def byteEqual(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool :=
  if n = 0 then true else
  if aOff >= byteLen(a) || bOff >= byteLen(b) then false else
  if byteGet(a, aOff) != byteGet(b, bOff) then false else
  byteEqual(a, aOff + 1, b, bOff + 1, n - 1)

partial def plainEnd(buf: Bytes, i: u64, stop: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then i else
  let c := byteGet(buf, i);
  if c < 32 || c = 34 || c = 92 || c >= 128 then i else
  plainEnd(buf, i + 1, stop)

partial def verifyTile(buf: Bytes, want: Bytes, dig: Bytes, i: u64, stop: u64, k: u64, tileLen: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) || k >= byteLen(want) || k >= byteLen(dig) then i else
  let c := byteGet(buf, i);
  let ok := if byteGet(dig, k) != 0 then (c >= 48 && c <= 57) else (c = byteGet(want, k));
  if !ok then i else
  verifyTile(buf, want, dig, i + 1, stop, if k + 1 = tileLen then 0 else k + 1, tileLen)

partial def verifyClassTile(buf: Bytes, cls: Bytes, i: u64, stop: u64, k: u64, tileLen: u64, sep: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) || k >= byteLen(cls) then i else
  let c := byteGet(buf, i);
  let blank := if sep = 0 then (c = 32 || (c >= 9 && c <= 13)) else c = sep;
  let cl := (if blank then 1 else 0) + (if c = 13 then 2 else 0) + (if c = 10 then 4 else 0);
  if c = 0 || cl != byteGet(cls, k) then i else
  verifyClassTile(buf, cls, i + 1, stop, if k + 1 = tileLen then 0 else k + 1, tileLen, sep)

partial def countLines4(buf: Bytes, i: u64, stop: u64, pat: u64, width: u64, count: u64, hit: u64) : u64
  requires hit <= 1
  requires i <= byteLen(buf)
  requires count <= i + 1000000
:=
  if i >= stop || i >= byteLen(buf) || width > byteLen(buf) - i then count + hit else
  let c := byteGet(buf, i);
  let m := c != 10 && hit = 0 &&
           c = pat % 256 &&
           (width < 2 || byteGet(buf, i + 1) = (pat / 256) % 256) &&
           (width < 3 || byteGet(buf, i + 2) = (pat / 65536) % 256) &&
           (width < 4 || byteGet(buf, i + 3) = (pat / 16777216) % 256);
  countLines4(buf, i + 1, stop, pat, width,
              if c = 10 then count + hit else count,
              if c = 10 then 0 else if m then 1 else hit)

partial def copyPlainQuote(buf: Bytes, p: u64, stop: u64, out: MutBytes, used: u64) : u64 :=
  if p >= stop || p >= byteLen(buf) || used >= byteLen(out) then p else
  let c := byteGet(buf, p);
  if c < 32 || c = 34 || c = 92 || c >= 128 then p else
  let w := byteSet(out, used, c);
  copyPlainQuote(buf, p + 1, stop, out, used + 1)

partial def byteCopy(src: Bytes, sOff: u64, dst: MutBytes, dOff: u64, n: u64) : u64 :=
  if n = 0 || sOff >= byteLen(src) || dOff >= byteLen(dst) then n else
  let w := byteSet(dst, dOff, byteGet(src, sOff));
  byteCopy(src, sOff + 1, dst, dOff + 1, n - 1)
partial def copyFixedRows(buf: Bytes, out: MutBytes, pos: u64, stop: u64, rowLen: u64, fSpan: u64, used: u64) : u64
  requires stop <= 16777215 && stop <= byteLen(buf)
  requires byteLen(out) <= 16777215
  requires pos <= stop && used <= byteLen(out)
  requires rowLen > 0 && rowLen <= 64
:=
  let fStart := fSpan / 256;
  let fW := fSpan % 256;
  let cap := byteLen(out);
  if pos >= stop || rowLen > stop - pos || fStart > rowLen || fW > rowLen - fStart ||
     used >= cap || fW >= cap - used then pos * 16777216 + used else
  let cp := if fW = 0 then 0 else byteCopy(buf, pos + fStart, out, used, fW);
  let lf := byteSet(out, used + fW, 10);
  copyFixedRows(buf, out, pos + rowLen, stop, rowLen, fSpan, used + fW + 1)

partial def parseFixedDec(buf: Bytes, p: u64, end: u64, acc: u64) : u64 :=
  if p >= end || p >= byteLen(buf) then acc else
  let c := byteGet(buf, p);
  if c < 48 || c > 57 || acc > 999999999999999999 then 18446744073709551615 else
  parseFixedDec(buf, p + 1, end, acc * 10 + (c - 48))
partial def sumFixedField(buf: Bytes, pos: u64, stop: u64, rowLen: u64, fSpan: u64, tot: u64, lNum: u64, st: AtomicWords) : u64 uses [Atomic]
  requires atomicLen(st) >= 11
  requires rowLen > 0 && rowLen <= 64
  requires stop <= 17592186044416 && stop <= byteLen(buf)
  requires pos <= stop
:=
  let fStart := fSpan / 256;
  let fWidth := fSpan % 256;
  if pos >= stop || rowLen > stop - pos || fStart > rowLen || fWidth > rowLen - fStart ||
     fWidth = 0 || fWidth > 8 then (
    let s3 := atomicStore(st, 3, lNum);
    let s4 := atomicStore(st, 4, tot);
    pos
  ) else
  let val := parseFixedDec(buf, pos + fStart, pos + fStart + fWidth, 0);
  if val = 18446744073709551615 || val > 18446744073709551615 - tot then (
    let s3 := atomicStore(st, 3, lNum);
    let s4 := atomicStore(st, 4, tot);
    pos
  ) else
  let nextL := if lNum < 17592186044416 then lNum + 1 else lNum;
  sumFixedField(buf, pos + rowLen, stop, rowLen, fSpan, tot + val, nextL, st)

partial def byteEqual(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool :=
  if n = 0 then true else
  if aOff >= byteLen(a) || bOff >= byteLen(b) then false else
  if byteGet(a, aOff) != byteGet(b, bOff) then false else
  byteEqual(a, aOff + 1, b, bOff + 1, n - 1)
partial def plainEnd(buf: Bytes, i: u64, stop: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then i else
  let c := byteGet(buf, i);
  if c < 32 || c = 34 || c = 92 || c >= 128 then i else
  plainEnd(buf, i + 1, stop)
partial def copyPlainQuote(buf: Bytes, p: u64, stop: u64, out: MutBytes, used: u64) : u64 :=
  if p >= stop || p >= byteLen(buf) || used >= byteLen(out) then p else
  let c := byteGet(buf, p);
  if c < 32 || c = 34 || c = 92 || c >= 128 then p else
  let w := byteSet(out, used, c);
  copyPlainQuote(buf, p + 1, stop, out, used + 1)
partial def jqFinishQuote(out: MutBytes, used: u64, vLen: u64) : u64 :=
  let cap := byteLen(out);
  if cap > 17592186044416 || used >= cap || vLen >= cap - used then 0 else
  let lf := byteSet(out, used + vLen, 10);
  used + vLen + 1
partial def jqPlainSkipInt(buf: Bytes, p: u64, lim: u64, cnt: u64) : u64
  requires lim <= byteLen(buf)
:=
  if p >= lim then (if cnt > 0 then p else 0) else
  let c := byteGet(buf, p);
  if c >= 48 && c <= 57 then (
    if cnt >= 15 then 0 else jqPlainSkipInt(buf, p + 1, lim, cnt + 1)
  ) else
  if cnt > 0 then p else 0
partial def jqPlainKeyEnd(buf: Bytes, q: u64, lim: u64) : u64
  requires lim <= byteLen(buf)
  requires q <= lim
:=
  let c0 := if q < lim then byteGet(buf, q) else 0;
  if c0 = 34 then q else
  if q + 1 < lim && c0 >= 32 && c0 != 92 && c0 < 128 then (
    let c1 := byteGet(buf, q + 1);
    if c1 = 34 then q + 1 else
    if q + 2 < lim && c1 >= 32 && c1 != 92 && c1 < 128 then (
      let c2 := byteGet(buf, q + 2);
      if c2 = 34 then q + 2 else
      if q + 3 < lim && c2 >= 32 && c2 != 92 && c2 < 128 then (
        let c3 := byteGet(buf, q + 3);
        if c3 = 34 then q + 3 else
        if q + 4 < lim && c3 >= 32 && c3 != 92 && c3 < 128 && byteGet(buf, q + 4) = 34 then q + 4
        else plainEnd(buf, q, lim)
      ) else plainEnd(buf, q, lim)
    ) else plainEnd(buf, q, lim)
  ) else plainEnd(buf, q, lim)
partial def jqPlainSkip(buf: Bytes, p: u64, lim: u64, kind: u64, depth: u64) : u64
  requires lim <= byteLen(buf)
:=
  if p >= lim then 0 else
  if kind = 1 then (
    let next := jqPlainSkip(buf, p, lim, 0, depth);
    if next <= p || next >= lim then 0 else
    let ch := byteGet(buf, next);
    if ch = 44 then jqPlainSkip(buf, next + 1, lim, 1, depth)
    else if ch = 93 then next + 1 else 0
  ) else
  if kind = 2 then (
    if byteGet(buf, p) != 34 then 0 else
    let kEnd := jqPlainKeyEnd(buf, p + 1, lim);
    if kEnd < p + 1 || kEnd >= lim || byteGet(buf, kEnd) != 34 then 0 else
    if 1 >= lim - kEnd || byteGet(buf, kEnd + 1) != 58 then 0 else
    let vEnd := jqPlainSkip(buf, kEnd + 2, lim, 0, depth);
    if vEnd <= kEnd + 2 || vEnd >= lim then 0 else
    let ch := byteGet(buf, vEnd);
    if ch = 44 then jqPlainSkip(buf, vEnd + 1, lim, 2, depth)
    else if ch = 125 then vEnd + 1 else 0
  ) else
  let c := byteGet(buf, p);
  if c = 34 then (
    let e := plainEnd(buf, p + 1, lim);
    if e < p + 1 || e >= lim || byteGet(buf, e) != 34 then 0 else e + 1
  ) else
  if c = 48 then (
    if 1 < lim - p && byteGet(buf, p + 1) >= 48 && byteGet(buf, p + 1) <= 57 then 0 else p + 1
  ) else
  if c >= 49 && c <= 57 then jqPlainSkipInt(buf, p, lim, 0) else
  if depth >= 64 then 0 else
  if c = 123 then (
    if 1 < lim - p && byteGet(buf, p + 1) = 125 then p + 2 else jqPlainSkip(buf, p + 1, lim, 2, depth + 1)
  ) else
  if c = 91 then (
    if 1 < lim - p && byteGet(buf, p + 1) = 93 then p + 2 else jqPlainSkip(buf, p + 1, lim, 1, depth + 1)
  ) else 0
partial def jqPlainCloseLevels(buf: Bytes, p: u64, lim: u64, left: u64, depth: u64) : u64
  requires lim <= byteLen(buf)
:=
  if left = 0 then p else
  if p >= lim then 0 else
  let c := byteGet(buf, p);
  if c = 125 then (
    let nd := if depth > 0 then depth - 1 else 0;
    jqPlainCloseLevels(buf, p + 1, lim, left - 1, nd)
  ) else
  if c != 44 then 0 else
  let endO := jqPlainSkip(buf, p + 1, lim, 2, depth);
  if endO <= p + 1 then 0 else
  let nd := if depth > 0 then depth - 1 else 0;
  jqPlainCloseLevels(buf, endO, lim, left - 1, nd)
partial def jqPlainRun(buf: Bytes, p: u64, pref: Bytes, out: MutBytes, st: AtomicWords, levels: u64, depth: u64, used: u64) : u64 uses [Atomic]
  requires atomicLen(st) >= 12
  requires levels <= 64 && depth <= 64 - levels
:=
  let lim := byteLen(buf);
  let pLen := byteLen(pref);
  if lim > 17592186044416 || p >= lim || pLen = 0 || pLen > lim - p ||
     !byteEqual(buf, p, pref, 0, pLen) then (
    let s1 := atomicStore(st, 1, used);
    0
  ) else
  let vStart := p + pLen;
  let stop := copyPlainQuote(buf, vStart, lim, out, used);
  if stop < vStart || stop >= lim || byteGet(buf, stop) != 34 then 0 else
  let nextU := jqFinishQuote(out, used, stop - vStart);
  if nextU = 0 then 0 else
  let after := stop + 1;
  if levels = 1 && after + 1 < lim && byteGet(buf, after) = 125 then (
    let sep := byteGet(buf, after + 1);
    if sep = 44 then jqPlainRun(buf, after + 2, pref, out, st, levels, depth, nextU)
    else if sep = 93 then (let s1 := atomicStore(st, 1, nextU); after + 2)
    else 0
  ) else
  let closed := jqPlainCloseLevels(buf, after, lim, levels, depth + levels);
  if closed <= after || closed >= lim then 0 else
  let sep := byteGet(buf, closed);
  if sep = 44 then jqPlainRun(buf, closed + 1, pref, out, st, levels, depth, nextU)
  else if sep = 93 then (let s1 := atomicStore(st, 1, nextU); closed + 1)
  else 0
'''

WRAPPERS = {
    'find': ('find', 'partial def main(buf: Bytes, i: u64, stop: u64, target: u64) : u64 := byteFind(buf, i, stop, target)'),
    'find2': ('find2', 'partial def main(buf: Bytes, i: u64, stop: u64, d: u64, b0: u64, b1: u64) : u64 := byteFind2(buf, i, stop, d, b0, b1)'),
    'copy': ('copy', 'partial def main(src: Bytes, sOff: u64, dst: MutBytes, dOff: u64, n: u64) : u64 := byteCopy(src, sOff, dst, dOff, n)'),
    'equal': ('equal', 'partial def main(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool := byteEqual(a, aOff, b, bOff, n)'),
    'plain': ('plain', 'partial def main(buf: Bytes, i: u64, stop: u64) : u64 := plainEnd(buf, i, stop)'),
    'tile': ('tile', 'partial def main(buf: Bytes, want: Bytes, dig: Bytes, i: u64, stop: u64, k: u64, tl: u64) : u64 := verifyTile(buf, want, dig, i, stop, k, tl)'),
    'ctile': ('ctile', 'partial def main(buf: Bytes, cls: Bytes, i: u64, stop: u64, k: u64, tl: u64, sep: u64) : u64 := verifyClassTile(buf, cls, i, stop, k, tl, sep)'),
    'clines': ('clines', 'partial def main(buf: Bytes, i: u64, stop: u64, pat: u64, width: u64, count: u64, hit: u64) : u64\n  requires hit <= 1\n  requires i <= byteLen(buf)\n  requires count <= i + 1000000\n:= countLines4(buf, i, stop, pat, width, count, hit)'),
    'cpq': ('cpq', 'partial def main(buf: Bytes, p: u64, stop: u64, out: MutBytes, used: u64) : u64 := copyPlainQuote(buf, p, stop, out, used)'),
    'cfrows': ('cfrows', 'partial def main(buf: Bytes, out: MutBytes, pos: u64, stop: u64, rowLen: u64, fSpan: u64, used: u64) : u64\n  requires stop <= 16777215 && stop <= byteLen(buf)\n  requires byteLen(out) <= 16777215\n  requires pos <= stop && used <= byteLen(out)\n  requires rowLen > 0 && rowLen <= 64\n:= copyFixedRows(buf, out, pos, stop, rowLen, fSpan, used)'),
    'sfield': ('sfield', 'partial def main(buf: Bytes, pos: u64, stop: u64, rowLen: u64, fSpan: u64, tot: u64, lNum: u64, st: AtomicWords) : u64 uses [Atomic]\n  requires atomicLen(st) >= 11\n  requires rowLen > 0 && rowLen <= 64\n  requires stop <= 17592186044416 && stop <= byteLen(buf)\n  requires pos <= stop\n:= sumFixedField(buf, pos, stop, rowLen, fSpan, tot, lNum, st)'),
    'jqrun': ('jqrun', 'partial def main(buf: Bytes, p: u64, pref: Bytes, out: MutBytes, st: AtomicWords, levels: u64, depth: u64, used: u64) : u64 uses [Atomic]\n  requires atomicLen(st) >= 12\n  requires levels <= 64 && depth <= 64 - levels\n:= jqPlainRun(buf, p, pref, out, st, levels, depth, used)'),
}

DIFF_C = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { uint64_t value; uint64_t ok; } FireResult;
typedef struct { const uint8_t *ptr; uint64_t len; } Bytes;
typedef struct { uint8_t *ptr; uint64_t len; } MutBytes;
typedef struct { uint64_t *ptr; uint64_t len; } AtomicWords;

#define DECL(kind) \
  extern FireResult neon_##kind##_fn(); \
  extern FireResult ref_##kind##_fn();

extern FireResult neon_find(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t target);
extern FireResult ref_find(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t target);
extern FireResult neon_find2(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t d, uint64_t b0, uint64_t b1);
extern FireResult ref_find2(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t d, uint64_t b0, uint64_t b1);
extern FireResult neon_copy(const Bytes *src, uint64_t sOff, MutBytes *dst, uint64_t dOff, uint64_t n);
extern FireResult ref_copy(const Bytes *src, uint64_t sOff, MutBytes *dst, uint64_t dOff, uint64_t n);
extern FireResult neon_equal(const Bytes *a, uint64_t aOff, const Bytes *b, uint64_t bOff, uint64_t n);
extern FireResult ref_equal(const Bytes *a, uint64_t aOff, const Bytes *b, uint64_t bOff, uint64_t n);
extern FireResult neon_plain(const Bytes *buf, uint64_t i, uint64_t stop);
extern FireResult ref_plain(const Bytes *buf, uint64_t i, uint64_t stop);
extern FireResult neon_tile(const Bytes *buf, const Bytes *want, const Bytes *dig, uint64_t i, uint64_t stop, uint64_t k, uint64_t tl);
extern FireResult ref_tile(const Bytes *buf, const Bytes *want, const Bytes *dig, uint64_t i, uint64_t stop, uint64_t k, uint64_t tl);
extern FireResult neon_ctile(const Bytes *buf, const Bytes *cls, uint64_t i, uint64_t stop, uint64_t k, uint64_t tl, uint64_t sep);
extern FireResult ref_ctile(const Bytes *buf, const Bytes *cls, uint64_t i, uint64_t stop, uint64_t k, uint64_t tl, uint64_t sep);
extern FireResult neon_clines(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t pat, uint64_t width, uint64_t count, uint64_t hit);
extern FireResult ref_clines(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t pat, uint64_t width, uint64_t count, uint64_t hit);
extern FireResult neon_cpq(const Bytes *buf, uint64_t p, uint64_t stop, MutBytes *out, uint64_t used);
extern FireResult ref_cpq(const Bytes *buf, uint64_t p, uint64_t stop, MutBytes *out, uint64_t used);
extern FireResult neon_cfrows(const Bytes *buf, MutBytes *out, uint64_t pos, uint64_t stop, uint64_t rowLen, uint64_t fSpan, uint64_t used);
extern FireResult ref_cfrows(const Bytes *buf, MutBytes *out, uint64_t pos, uint64_t stop, uint64_t rowLen, uint64_t fSpan, uint64_t used);
extern FireResult neon_sfield(const Bytes *buf, uint64_t pos, uint64_t stop, uint64_t rowLen, uint64_t fSpan, uint64_t tot, uint64_t lNum, AtomicWords *st);
extern FireResult ref_sfield(const Bytes *buf, uint64_t pos, uint64_t stop, uint64_t rowLen, uint64_t fSpan, uint64_t tot, uint64_t lNum, AtomicWords *st);
extern FireResult neon_jqrun(const Bytes *buf, uint64_t p, const Bytes *pref, MutBytes *out, AtomicWords *st, uint64_t levels, uint64_t depth, uint64_t used);
extern FireResult ref_jqrun(const Bytes *buf, uint64_t p, const Bytes *pref, MutBytes *out, AtomicWords *st, uint64_t levels, uint64_t depth, uint64_t used);

static uint64_t rng = 0x9e3779b97f4a7c15ULL;
static uint64_t next64(void) {
    rng ^= rng >> 12;
    rng ^= rng << 25;
    rng ^= rng >> 27;
    return rng * 0x2545F4914F6CDD1DULL;
}

static void check_find(void) {
    uint8_t buf[600];
    size_t lens[] = {0, 1, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128, 191, 255, 513};
    for (size_t li = 0; li < sizeof(lens)/sizeof(lens[0]); li++) {
        size_t len = lens[li];
        memset(buf, 'a', sizeof(buf));
        for (size_t align = 0; align < 8 && align < sizeof(buf) - len; align++) {
            uint8_t *p = buf + align;
            Bytes b = { p, len };
            size_t hits[] = {0, 1, 15, 16, 31, 32, 63, 64, len ? len - 1 : 0};
            for (size_t hi = 0; hi < sizeof(hits)/sizeof(hits[0]); hi++) {
                memset(p, 'a', len);
                if (len > 0 && hits[hi] < len) p[hits[hi]] = '\n';
                for (size_t i = 0; i <= 17 && i <= len + 2; i += 7) {
                    uint64_t stops[] = {len, len > 2 ? len - 2 : 0, len + 10};
                    for (int si = 0; si < 3; si++) {
                        uint64_t tgts[] = {'\n', 'z', 256, 256 + '\n'};
                        for (int ti = 0; ti < 4; ti++) {
                            FireResult a = neon_find(&b, i, stops[si], tgts[ti]);
                            FireResult c = ref_find(&b, i, stops[si], tgts[ti]);
                            assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                        }
                    }
                }
            }
        }
    }
}

static void check_find2(void) {
    uint8_t buf[600];
    size_t lens[] = {0, 1, 16, 63, 64, 65, 128, 257, 513};
    size_t deltas[] = {0, 1, 2, 7, 15, 16, 31, 63, 100};
    for (size_t li = 0; li < sizeof(lens)/sizeof(lens[0]); li++) {
        size_t len = lens[li];
        for (size_t di = 0; di < sizeof(deltas)/sizeof(deltas[0]); di++) {
            size_t d = deltas[di];
            for (int mode = 0; mode < 4; mode++) {
                memset(buf, 'x', sizeof(buf));
                if (len > d + 2 && mode == 1) { buf[0] = 'h'; buf[d] = 'o'; }
                if (len > d + 66 && mode == 2) { buf[63] = 'h'; buf[64] = 'h'; buf[64 + d] = 'o'; }
                if (len > d + 1 && mode == 3) { size_t p = len - d - 1; buf[p] = 'h'; buf[p + d] = 'o'; }
                Bytes b = { buf, len };
                uint64_t b0s[] = {'h', 256 + 'h'};
                uint64_t b1s[] = {'o', 256 + 'o'};
                for (int k = 0; k < 2; k++) {
                    FireResult a = neon_find2(&b, 0, len, d, b0s[k], b1s[k]);
                    FireResult c = ref_find2(&b, 0, len, d, b0s[k], b1s[k]);
                    assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                    FireResult a2 = neon_find2(&b, 3, len > 5 ? len - 5 : len, d, 'h', 'o');
                    FireResult c2 = ref_find2(&b, 3, len > 5 ? len - 5 : len, d, 'h', 'o');
                    assert(a2.ok == 1 && c2.ok == 1 && a2.value == c2.value);
                }
            }
        }
    }
}

static void check_copy_equal(void) {
    uint8_t sbuf[600], dbuf1[600], dbuf2[600];
    for (int i = 0; i < 600; i++) sbuf[i] = (uint8_t)(next64() & 0xff);
    size_t ns[] = {0, 1, 7, 8, 9, 15, 16, 17, 31, 63, 64, 65, 128, 255, 513};
    for (size_t ni = 0; ni < sizeof(ns)/sizeof(ns[0]); ni++) {
        size_t n = ns[ni];
        for (size_t so = 0; so <= 9; so += 3) {
            for (size_t doff = 0; doff <= 8; doff += 4) {
                memset(dbuf1, 0xAA, sizeof(dbuf1));
                memset(dbuf2, 0xAA, sizeof(dbuf2));
                Bytes s = { sbuf, 550 };
                MutBytes d1 = { dbuf1, 550 }, d2 = { dbuf2, 550 };
                FireResult a = neon_copy(&s, so, &d1, doff, n);
                FireResult c = ref_copy(&s, so, &d2, doff, n);
                assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                assert(memcmp(dbuf1, dbuf2, sizeof(dbuf1)) == 0);

                Bytes c1 = { dbuf1, 550 }, c2 = { dbuf2, 550 };
                assert(neon_equal(&c1, doff, &c2, doff, n).value == 1);
                if (n > 0) {
                    size_t flip[] = {0, n / 2, n - 1};
                    for (int fi = 0; fi < 3; fi++) {
                        dbuf1[doff + flip[fi]] ^= 1;
                        FireResult ea = neon_equal(&c1, doff, &c2, doff, n);
                        FireResult ec = ref_equal(&c1, doff, &c2, doff, n);
                        assert(ea.ok == 1 && ec.ok == 1 && ea.value == ec.value);
                        dbuf1[doff + flip[fi]] ^= 1;
                    }
                }
            }
        }
    }
    /* Out-of-bounds equal check */
    Bytes sa = { sbuf, 10 }, sb = { sbuf, 10 };
    assert(neon_equal(&sa, 0, &sb, 0, 11).value == ref_equal(&sa, 0, &sb, 0, 11).value);
}

static void check_plain(void) {
    uint8_t buf[600];
    uint8_t stops[] = {0, 1, 10, 31, 34, 92, 128, 255};
    size_t lens[] = {0, 1, 15, 16, 17, 31, 32, 33, 129, 513};
    for (size_t li = 0; li < sizeof(lens)/sizeof(lens[0]); li++) {
        size_t len = lens[li];
        for (size_t si = 0; si < sizeof(stops)/sizeof(stops[0]); si++) {
            for (int pos_mode = 0; pos_mode < 5; pos_mode++) {
                memset(buf, 'A', sizeof(buf));
                if (len > 0) {
                    size_t p = pos_mode == 0 ? 0 : pos_mode == 1 ? (15 < len ? 15 : len - 1) :
                               pos_mode == 2 ? (16 < len ? 16 : len - 1) : pos_mode == 3 ? len - 1 : len;
                    if (p < len) buf[p] = stops[si];
                }
                Bytes b = { buf, len };
                FireResult a = neon_plain(&b, 0, len);
                FireResult c = ref_plain(&b, 0, len);
                assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
            }
        }
    }
}

static uint8_t cls_of(uint8_t c, uint64_t sep) {
    int blank = (sep == 0) ? (c == 32 || (c >= 9 && c <= 13)) : (c == sep);
    return (uint8_t)((blank ? 1 : 0) + (c == 13 ? 2 : 0) + (c == 10 ? 4 : 0));
}

static void check_tiles(void) {
    uint8_t want[128], dig[128], cls[320], buf[600];
    size_t tls[] = {7, 16, 32, 64, 128};
    for (size_t ti = 0; ti < sizeof(tls)/sizeof(tls[0]); ti++) {
        size_t tl = tls[ti];
        for (size_t k = 0; k < tl; k++) {
            if (k % 10 == 6) { want[k] = ','; dig[k] = 0; }
            else if (k % 10 == 9) { want[k] = '\n'; dig[k] = 0; }
            else if (k % 10 >= 7) { want[k] = '0'; dig[k] = 1; }
            else { want[k] = 'a'; dig[k] = 0; }
        }
        for (int bad = -1; bad <= 5; bad++) {
            for (size_t k = 0; k < 400; k++) buf[k] = dig[k % tl] ? (uint8_t)('0' + (k % 10)) : want[k % tl];
            size_t bpos = bad < 0 ? 400 : (bad == 0 ? 0 : bad == 1 ? 15 : bad == 2 ? 16 : bad == 3 ? 63 : bad == 4 ? 64 : 399);
            if (bpos < 400) buf[bpos] = bad % 2 ? '/' : ':';
            Bytes bb = { buf, 400 }, bw = { want, tl }, bd = { dig, tl };
            uint64_t ks[] = {0, tl >= 32 ? 16 : 0};
            for (int ki = 0; ki < 2; ki++) {
                FireResult a = neon_tile(&bb, &bw, &bd, 0, 400, ks[ki], tl);
                FireResult c = ref_tile(&bb, &bw, &bd, 0, 400, ks[ki], tl);
                assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
            }
        }
    }

    /* Structural class tile (sep = 0, sep = 44, sep = 9, sep = 13, sep = 300) */
    uint64_t seps[] = {0, ',', '\t', 13, 300};
    for (int sidx = 0; sidx < 5; sidx++) {
        uint64_t sep = seps[sidx];
        uint8_t row[] = {'r','e','d','h','o','t', sep == ',' ? ',' : (sep == '\t' ? '\t' : ' '), '2', '1', '\n'};
        size_t tl = 320;
        for (size_t k = 0; k < tl; k++) cls[k] = cls_of(row[k % 10], sep);
        for (int bad = -1; bad <= 4; bad++) {
            for (size_t k = 0; k < 513; k++) buf[k] = row[k % 10];
            if (bad == 0) buf[0] = 0;
            if (bad == 1) buf[15] = '\n';
            if (bad == 2) buf[63] = (sep == ',' ? ',' : ' ');
            if (bad == 3) buf[64] = '\r';
            if (bad == 4) buf[512] = 0;
            Bytes bb = { buf, 513 }, bc = { cls, tl };
            FireResult a = neon_ctile(&bb, &bc, 0, 513, 0, tl, sep);
            FireResult c = ref_ctile(&bb, &bc, 0, 513, 0, tl, sep);
            assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
            FireResult a2 = neon_ctile(&bb, &bc, 0, 513, 64, tl, sep);
            FireResult c2 = ref_ctile(&bb, &bc, 0, 513, 64, tl, sep);
            assert(a2.ok == 1 && c2.ok == 1 && a2.value == c2.value);
        }
    }
}

static uint64_t pack_pat(const uint8_t *p, size_t w) {
    uint64_t v = 0;
    for (size_t k = 0; k < w && k < 4; k++) v |= ((uint64_t)p[k]) << (k * 8);
    return v;
}

static void check_count_lines(void) {
    uint8_t buf[600];
    const char *pats[] = {"a", "h\n", "ho", "hot", "hot,", "ab\nc", ""};
    for (int pi = 0; pi < 7; pi++) {
        size_t w = strlen(pats[pi]);
        uint64_t pat = pack_pat((const uint8_t *)pats[pi], w);
        for (int trial = 0; trial < 80; trial++) {
            size_t len = (size_t)(next64() % 520);
            for (size_t k = 0; k < len; k++) {
                uint64_t r = next64() % 10;
                buf[k] = r == 0 ? '\n' : r < 4 ? 'h' : r < 6 ? 'o' : r < 8 ? 't' : ',';
            }
            Bytes b = { buf, len };
            uint64_t start = len ? (next64() % 3) : 0;
            uint64_t stop = len > 2 && (trial % 4 == 0) ? len - 2 : len + (trial % 3);
            uint64_t hit = (uint64_t)(trial % 2);
            uint64_t cnt = (uint64_t)(trial * 7);
            FireResult a = neon_clines(&b, start, stop, pat, w, cnt, hit);
            FireResult c = ref_clines(&b, start, stop, pat, w, cnt, hit);
            assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
        }
    }
    /* Test boundary crossing at 62..67 */
    memset(buf, 'x', 200);
    memcpy(buf + 62, "hot,", 4);
    buf[70] = '\n';
    Bytes bb = { buf, 200 };
    uint64_t pat4 = pack_pat((const uint8_t *)"hot,", 4);
    for (int hit = 0; hit <= 1; hit++) {
        FireResult a = neon_clines(&bb, 0, 200, pat4, 4, 10, (uint64_t)hit);
        FireResult c = ref_clines(&bb, 0, 200, pat4, 4, 10, (uint64_t)hit);
        assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
    }
}

static void check_cpq(void) {
    uint8_t src[600], o1[600], o2[600];
    uint8_t stops[] = {0, 1, 10, 31, 34, 92, 128, 255};
    size_t lens[] = {0, 1, 15, 16, 17, 31, 32, 33, 64, 129, 513};
    for (size_t li = 0; li < sizeof(lens)/sizeof(lens[0]); li++) {
        size_t len = lens[li];
        for (size_t si = 0; si < sizeof(stops)/sizeof(stops[0]); si++) {
            size_t hpos[] = {0, 1, 7, 8, 9, 15, 16, 17, 31, len ? len - 1 : 0, len};
            for (size_t hi = 0; hi < sizeof(hpos)/sizeof(hpos[0]); hi++) {
                memset(src, 'Z', sizeof(src));
                for (size_t k = 0; k < len; k++) src[k] = (uint8_t)('a' + (k % 26));
                if (hpos[hi] < len) src[hpos[hi]] = stops[si];
                size_t ocaps[] = {len + 8, 16, 15, 1};
                for (int oi = 0; oi < 4; oi++) {
                    size_t cap = ocaps[oi] <= 600 ? ocaps[oi] : 600;
                    uint64_t p0 = len > 3 ? 3 : 0;
                    uint64_t u0 = cap > 5 ? 5 : 0;
                    memset(o1, 0xAA, sizeof(o1));
                    memset(o2, 0xAA, sizeof(o2));
                    Bytes b = { src, len };
                    MutBytes d1 = { o1, cap }, d2 = { o2, cap };
                    FireResult a = neon_cpq(&b, p0, len, &d1, u0);
                    FireResult c = ref_cpq(&b, p0, len, &d2, u0);
                    assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                    assert(memcmp(o1, o2, sizeof(o1)) == 0);
                }
            }
        }
    }
}

static void check_cfrows(void) {
    uint8_t src[4200], o1[4200], o2[4200];
    size_t rowLens[] = {1, 7, 8, 10, 12, 16, 64};
    size_t fWidths[] = {0, 1, 2, 5, 7, 8};
    size_t nrows[] = {0, 1, 4, 8, 9, 12, 13, 37, 60};
    for (int i = 0; i < 4200; i++) src[i] = (uint8_t)('a' + (i % 26));
    for (size_t ri = 0; ri < sizeof(rowLens)/sizeof(rowLens[0]); ri++) {
        size_t rl = rowLens[ri];
        for (size_t wi = 0; wi < sizeof(fWidths)/sizeof(fWidths[0]); wi++) {
            size_t fw = fWidths[wi];
            size_t fstart = rl > fw ? (rl - fw) / 2 : 0;
            if (fstart + fw > rl) continue;
            uint64_t fspan = fstart * 256 + fw;
            for (size_t ni = 0; ni < sizeof(nrows)/sizeof(nrows[0]); ni++) {
                size_t len = rl * nrows[ni];
                size_t cap = 4200;
                if (nrows[ni] >= 12) cap = 8 + (fw + 1) * (nrows[ni] - 3);
                memset(o1, 0xBB, sizeof(o1));
                memset(o2, 0xBB, sizeof(o2));
                Bytes b = { src, len };
                MutBytes d1 = { o1, cap }, d2 = { o2, cap };
                uint64_t pos0 = len > rl ? rl : 0;
                uint64_t used0 = cap > 3 ? 3 : 0;
                FireResult a = neon_cfrows(&b, &d1, pos0, len, rl, fspan, used0);
                FireResult c = ref_cfrows(&b, &d2, pos0, len, rl, fspan, used0);
                assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                assert(memcmp(o1, o2, sizeof(o1)) == 0);
            }
        }
    }
    /* Overlapping / aliasing src and dst buffers must fall back to exact scalar copy. */
    uint8_t ali1[1024], ali2[1024];
    size_t offs[] = {0, 12, 32, 64};
    for (size_t oi = 0; oi < sizeof(offs)/sizeof(offs[0]); oi++) {
        memset(ali1, 'a', sizeof(ali1));
        for (int r = 0; r < 30; r++) memcpy(ali1 + 64 + r * 12 + 2, "12345", 5);
        memcpy(ali2, ali1, sizeof(ali1));
        Bytes ba1 = { ali1 + 64, 360 }, ba2 = { ali2 + 64, 360 };
        MutBytes da1 = { ali1 + offs[oi], 400 }, da2 = { ali2 + offs[oi], 400 };
        FireResult a = neon_cfrows(&ba1, &da1, 0, 360, 12, 2 * 256 + 5, 0);
        FireResult c = ref_cfrows(&ba2, &da2, 0, 360, 12, 2 * 256 + 5, 0);
        assert(a.ok == c.ok && a.value == c.value);
        assert(memcmp(ali1, ali2, sizeof(ali1)) == 0);
    }
}

static void check_sfield(void) {
    uint8_t src[8192];
    uint64_t st1[11], st2[11];
    size_t widths[] = {1, 2, 3, 4, 5, 8, 9};
    size_t nrows[] = {0, 1, 2, 3, 4, 5, 7, 8, 9, 15, 16, 17, 33, 77};
    uint8_t bad_bytes[] = {'/', ':', 0x00, 0x2f, 0x3a, 0x80, 0xb0, 0xb9, 0xba, 0xff};
    for (size_t wi = 0; wi < sizeof(widths)/sizeof(widths[0]); wi++) {
        size_t fw = widths[wi];
        size_t rl = fw + 4;
        uint64_t fspan = 2 * 256 + fw;
        for (size_t ni = 0; ni < sizeof(nrows)/sizeof(nrows[0]); ni++) {
            size_t n = nrows[ni];
            size_t len = rl * n;
            for (int bad = -1; bad <= 16; bad++) {
                if (bad >= (int)n && n > 0 && bad != 16) continue;
                size_t nb = (bad < 0) ? 1 : sizeof(bad_bytes);
                for (size_t bi = 0; bi < nb; bi++) {
                    memset(src, 'x', len);
                    for (size_t r = 0; r < n; r++) {
                        for (size_t k = 0; k < fw; k++) src[r * rl + 2 + k] = (uint8_t)('0' + ((r + k) % 10));
                    }
                    if (bad >= 0 && n > 0) {
                        size_t br = (bad == 16) ? n - 1 : (size_t)bad % n;
                        src[br * rl + 2 + ((size_t)bad % fw)] = bad_bytes[bi];
                    }
                    uint64_t tot0s[] = {0, UINT64_MAX - 2500000000ULL, UINT64_MAX - 50};
                    uint64_t lns[] = {1, 17592186044413ULL};
                    for (int ti = 0; ti < 3; ti++) {
                        for (int li = 0; li < 2; li++) {
                            memset(st1, 0, sizeof(st1));
                            memset(st2, 0, sizeof(st2));
                            Bytes b = { src, len };
                            AtomicWords s1 = { st1, 11 }, s2 = { st2, 11 };
                            uint64_t pos0 = n > 2 ? rl : 0;
                            FireResult a = neon_sfield(&b, pos0, len, rl, fspan, tot0s[ti], lns[li], &s1);
                            FireResult c = ref_sfield(&b, pos0, len, rl, fspan, tot0s[ti], lns[li], &s2);
                            assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                            assert(st1[3] == st2[3] && st1[4] == st2[4]);
                        }
                    }
                }
            }
        }
    }
}

static void check_jqrun_one(const char *js, size_t jlen, uint64_t p0, const char *pr, size_t plen,
                            size_t out_cap, uint64_t levels, uint64_t depth, uint64_t used0) {
    uint8_t *o1 = (uint8_t *)malloc(out_cap + 64);
    uint8_t *o2 = (uint8_t *)malloc(out_cap + 64);
    memset(o1, 0xCC, out_cap + 64);
    memset(o2, 0xCC, out_cap + 64);
    uint64_t st1[12], st2[12];
    memset(st1, 0x55, sizeof(st1));
    memset(st2, 0x55, sizeof(st2));
    Bytes jb = { (const uint8_t *)js, jlen };
    Bytes pb = { (const uint8_t *)pr, plen };
    MutBytes m1 = { o1, out_cap }, m2 = { o2, out_cap };
    AtomicWords a1 = { st1, 12 }, a2 = { st2, 12 };
    FireResult r1 = neon_jqrun(&jb, p0, &pb, &m1, &a1, levels, depth, used0);
    FireResult r2 = ref_jqrun(&jb, p0, &pb, &m2, &a2, levels, depth, used0);
    assert(r1.ok == 1 && r2.ok == 1 && r1.value == r2.value);
    assert(st1[1] == st2[1]);
    assert(memcmp(o1, o2, out_cap + 64) == 0);
    free(o1);
    free(o2);
}

static void check_jqrun(void) {
    const char *prefs[] = {
        "{\"a\":\"",                          /* 6B < 8 */
        "{\"k\":\"",                          /* 6B */
        "{\"nm\":\"",                         /* 7B */
        "{\"name\":\"",                       /* 9B (8..15) */
        "{\"items\":\"",                      /* 10B (8..15) */
        "{\"0123456789abc\":\"",              /* 17B (16..32) */
        "{\"user\":{\"name\":\"",             /* 17B (16..32) */
        "{\"0123456789abcdef0123456789abc\":\"", /* 33B > 32 */
    };
    const char *vals[] = {
        "", "a", "item001", "user0001", "item00000", "val_0123456789", "0123456789abcde",
        "0123456789abcdef", "long_twenty_char_val", "es\\c", "u\xc3\xa9" "f", "ctrl\x01" "x"
    };
    size_t nvals = sizeof(vals) / sizeof(vals[0]);

    /* 1. levels=1 with varying pLen, vLen, escapes, truncation, and trailing delimiters */
    char jbuf[4096];
    for (size_t pi = 0; pi < sizeof(prefs)/sizeof(prefs[0]); pi++) {
        const char *pr = prefs[pi];
        size_t plen = strlen(pr);
        size_t pos = 0;
        jbuf[pos++] = '[';
        for (int i = 0; i < 6; i++) {
            const char *v = vals[(pi + (size_t)i) % nvals];
            if (i) jbuf[pos++] = ',';
            memcpy(jbuf + pos, pr, plen); pos += plen;
            memcpy(jbuf + pos, v, strlen(v)); pos += strlen(v);
            jbuf[pos++] = '"';
            jbuf[pos++] = '}';
        }
        jbuf[pos++] = ']';
        check_jqrun_one(jbuf, pos, 1, pr, plen, 512, 1, 1, 0);
        check_jqrun_one(jbuf, pos, 1, pr, plen, 35, 1, 1, 3);
        check_jqrun_one(jbuf, pos, 1, pr, plen, 10, 1, 1, 10);
        check_jqrun_one(jbuf, pos - 1, 1, pr, plen, 512, 1, 1, 0); /* missing ']' */
    }
    /* All vLen 0..20 individually on pLen=9 (levels=1) */
    for (size_t vl = 0; vl <= 20; vl++) {
        const char *pr = "{\"name\":\"";
        size_t plen = strlen(pr);
        size_t pos = 0;
        for (int i = 0; i < 4; i++) {
            if (i) jbuf[pos++] = ',';
            memcpy(jbuf + pos, pr, plen); pos += plen;
            for (size_t k = 0; k < vl; k++) jbuf[pos++] = (char)('a' + ((k + (size_t)i) % 26));
            jbuf[pos++] = '"'; jbuf[pos++] = '}';
        }
        jbuf[pos++] = ']';
        check_jqrun_one(jbuf, pos, 0, pr, plen, 256, 1, 1, 0);
    }

    /* 2. levels=2 variants: plain }} / ,\"id\":0}} / ,\"id\":12345}} / leading zeros / 15 & 16 digits / string / multi-key */
    const char *t2[] = {
        "}}",
        ",\"id\":0}}",
        ",\"id\":12345}}",
        ",\"id\":123456789012345}}",
        ",\"id\":1234567890123456}}",
        ",\"id\":00}}",
        ",\"id\":01}}",
        ",\"\":\"\"}",
        ",\"\":\"9\"}}",
        ",\"k\":\"str\"}}",
        ",\"a\":1,\"b\":2}}",
        ",\"a\\b\":1}}"
    };
    const char *p2 = "{\"user\":{\"name\":\"";
    for (size_t ti = 0; ti < sizeof(t2)/sizeof(t2[0]); ti++) {
        size_t pos = 0;
        for (int i = 0; i < 5; i++) {
            if (i) jbuf[pos++] = ',';
            memcpy(jbuf + pos, p2, strlen(p2)); pos += strlen(p2);
            int vl = 9;
            for (int k = 0; k < vl; k++) jbuf[pos++] = (char)('a' + ((i + k) % 26));
            jbuf[pos++] = '"';
            const char *suf = (i == 2) ? t2[ti] : ",\"id\":42}}";
            memcpy(jbuf + pos, suf, strlen(suf)); pos += strlen(suf);
        }
        jbuf[pos++] = ']';
        check_jqrun_one(jbuf, pos, 0, p2, strlen(p2), 512, 2, 2, 0);
        check_jqrun_one(jbuf, pos, 0, p2, strlen(p2), 512, 3, 2, 0); /* levels=3 fallback */
    }

    /* 3. Aliasing (buf == out and pref == out) must bail safely to exact scalar behavior */
    uint8_t ali1[512], ali2[512];
    const char *sample = "[{\"name\":\"item00001\"},{\"name\":\"item00002\"},{\"name\":\"item00003\"}]";
    size_t slen = strlen(sample);
    for (int mode = 0; mode < 2; mode++) {
        memset(ali1, 0, sizeof(ali1));
        memcpy(ali1, sample, slen);
        memcpy(ali2, ali1, sizeof(ali1));
        uint64_t s1[12], s2[12];
        memset(s1, 0, sizeof(s1)); memset(s2, 0, sizeof(s2));
        AtomicWords a1 = { s1, 12 }, a2 = { s2, 12 };
        if (mode == 0) {
            Bytes jb1 = { ali1, slen }, jb2 = { ali2, slen };
            Bytes pb = { (const uint8_t *)"{\"name\":\"", 9 };
            MutBytes m1 = { ali1, 256 }, m2 = { ali2, 256 };
            FireResult r1 = neon_jqrun(&jb1, 1, &pb, &m1, &a1, 1, 1, 0);
            FireResult r2 = ref_jqrun(&jb2, 1, &pb, &m2, &a2, 1, 1, 0);
            assert(r1.ok == r2.ok && r1.value == r2.value && s1[1] == s2[1]);
        } else {
            memcpy(ali1 + 200, "{\"name\":\"", 9);
            memcpy(ali2 + 200, "{\"name\":\"", 9);
            Bytes jb = { (const uint8_t *)sample, slen };
            Bytes pb1 = { ali1 + 200, 9 }, pb2 = { ali2 + 200, 9 };
            MutBytes m1 = { ali1 + 180, 128 }, m2 = { ali2 + 180, 128 };
            FireResult r1 = neon_jqrun(&jb, 1, &pb1, &m1, &a1, 1, 1, 0);
            FireResult r2 = ref_jqrun(&jb, 1, &pb2, &m2, &a2, 1, 1, 0);
            assert(r1.ok == r2.ok && r1.value == r2.value && s1[1] == s2[1]);
        }
        assert(memcmp(ali1, ali2, sizeof(ali1)) == 0);
    }
}

int main(void) {
    check_find();
    check_find2();
    check_copy_equal();
    check_plain();
    check_tiles();
    check_count_lines();
    check_cpq();
    check_cfrows();
    check_sfield();
    check_jqrun();
    puts("OK");
    return 0;
}
'''


def compile_obj(work, name, src, sym, target=None, ref=False):
    cmd = [str(FIREC)]
    if target:
        cmd.append(f'--{target}')
    cmd += ['--lib-reference' if ref else '--lib', sym]
    res = subprocess.run(cmd, input=src.encode(), capture_output=True)
    if res.returncode != 0:
        raise AssertionError(f'{name} failed: {res.stderr.decode().strip()}')
    obj = work / f'{name}.o'
    obj.write_bytes(res.stdout)
    return obj


def main():
    assert platform.machine() == 'arm64', 'Checked Bytes NEON tests run on ARM64'
    (ROOT / '.fire-build').mkdir(exist_ok=True)
    kernels_by_sym = {
        'find': KERNELS_FIRE.strip().split('\n\n')[0],
        'find2': KERNELS_FIRE.strip().split('\n\n')[1],
        'copy': KERNELS_FIRE.strip().split('\n\n')[2],
        'equal': KERNELS_FIRE.strip().split('\n\n')[3],
        'plain': KERNELS_FIRE.strip().split('\n\n')[4],
        'tile': KERNELS_FIRE.strip().split('\n\n')[5],
        'ctile': KERNELS_FIRE.strip().split('\n\n')[6],
        'clines': KERNELS_FIRE.strip().split('\n\n')[7],
        'cpq': KERNELS_FIRE.strip().split('\n\n')[8],
        'cfrows': KERNELS_FIRE.strip().split('\n\n')[9],
        'sfield': KERNELS_FIRE.strip().split('\n\n')[10],
        'jqrun': KERNELS_FIRE.strip().split('\n\n')[11],
    }
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='fire-bytes-neon-') as td:
        work = Path(td)
        host_objs = []
        linux_objs = []
        for key, (sym, main_def) in WRAPPERS.items():
            src = kernels_by_sym[key] + '\n' + main_def + '\n'
            n_obj = compile_obj(work, f'neon-{key}', src, f'neon_{sym}', ref=False)
            r_obj = compile_obj(work, f'ref-{key}', src, f'ref_{sym}', ref=True)
            host_objs.extend([n_obj, r_obj])
            lin_obj = compile_obj(work, f'linux-{key}', src, f'neon_{sym}', target='linux-arm64', ref=False)
            lin_ref = compile_obj(work, f'linux-ref-{key}', src, f'ref_{sym}', target='linux-arm64', ref=True)
            linux_objs.extend([lin_obj, lin_ref])

            # Confirm real NEON / SWAR vector instructions emitted on BOTH macOS and Linux ARM64
            for tag, obj in (('macos-arm64', n_obj), ('linux-arm64', lin_obj)):
                dis = subprocess.check_output(['objdump', '-d', str(obj)], text=True)
                if key in ('cfrows', 'sfield'):
                    assert 'udiv' in dis and ('madd' in dis or 'ldrh' in dis), f'{tag} {key} not accelerated!'
                elif key == 'jqrun':
                    assert '0x2c7d' in dis and '0x7d7d' in dis, f'{tag} {key} not accelerated!'
                else:
                    assert 'cmeq' in dis or 'stp\tq' in dis or 'uminv' in dis, f'{tag} {key} not vectorized!'

        # Check specific instructions across the whole vectorized set
        dis_all_mac = ''.join(subprocess.check_output(['objdump', '-d', str(host_objs[i])], text=True) for i in range(0, len(host_objs), 2))
        dis_all_lin = ''.join(subprocess.check_output(['objdump', '-d', str(linux_objs[i])], text=True) for i in range(0, len(linux_objs), 2))
        for label, dis in (('macos-arm64', dis_all_mac), ('linux-arm64', dis_all_lin)):
            for ins in ('cmeq', 'umaxv', 'uminv', 'shrn', 'bsl', 'ext', 'cnt', 'uaddlv', 'sbcs'):
                assert ins in dis, f'{label}: missing {ins} instruction'

        c_path = work / 'diff.c'
        c_path.write_text(DIFF_C)
        exe = work / 'diff-mac'
        subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', str(c_path),
                        *(str(o) for o in host_objs), '-o', str(exe)], check=True)
        out = subprocess.check_output([str(exe)], text=True).strip()
        assert out == 'OK', out

        docker_ran = False
        if shutil.which('docker') and subprocess.run(['docker', 'image', 'inspect', 'fire-metal-run:arm64'], capture_output=True).returncode == 0:
            lin_exe = work / 'diff-linux'
            subprocess.run(['zig', 'cc', '-target', 'aarch64-linux-musl', '-std=c11', '-O2', '-static',
                            str(c_path), *(str(o) for o in linux_objs), '-o', str(lin_exe)], check=True)
            lin_out = subprocess.check_output(
                ['docker', 'run', '--rm', '--platform', 'linux/arm64', '-v', f'{work}:/w',
                 'fire-metal-run:arm64', '/w/diff-linux'],
                text=True,
            ).strip()
            assert lin_out == 'OK', lin_out
            docker_ran = True

    print('PASS: checked Bytes NEON vs --lib-reference differential suite (12 kernels, macos-arm64'
          + (', linux-arm64 Docker' if docker_ran else '') + ')')


if __name__ == '__main__':
    main()
