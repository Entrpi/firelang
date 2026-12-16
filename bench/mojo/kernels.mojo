# Kernels for bench/mojo/run.sh: ports of Fire's benchmark kernels to Mojo 1.2.0, plus rewrites.
from std.bit import count_leading_zeros
from std.math import sqrt
from std.memory import Pointer
from std.ffi import external_call

comptime U8 = Pointer[UInt8, MutAnyOrigin]
comptime U16 = Pointer[UInt16, MutAnyOrigin]
comptime U64 = Pointer[UInt64, MutAnyOrigin]

# ---- log10: the same comparison tree as Fire's ilog10.fire
@export
def mojo_log_tree(x: UInt64) abi("C") -> UInt64:
    if x < 10000000000:
        if x < 100000:
            if x < 100:
                if x < 10:
                    return 0
                else:
                    return 1
            else:
                if x < 1000:
                    return 2
                else:
                    if x < 10000:
                        return 3
                    else:
                        return 4
        else:
            if x < 10000000:
                if x < 1000000:
                    return 5
                else:
                    return 6
            else:
                if x < 100000000:
                    return 7
                else:
                    if x < 1000000000:
                        return 8
                    else:
                        return 9
    else:
        if x < 1000000000000000:
            if x < 1000000000000:
                if x < 100000000000:
                    return 10
                else:
                    return 11
            else:
                if x < 10000000000000:
                    return 12
                else:
                    if x < 100000000000000:
                        return 13
                    else:
                        return 14
        else:
            if x < 100000000000000000:
                if x < 10000000000000000:
                    return 15
                else:
                    return 16
            else:
                if x < 1000000000000000000:
                    return 17
                else:
                    if x < 10000000000000000000:
                        return 18
                    else:
                        return 19

# ---- square root: the same Newton iteration as Fire's isqrt.fire
@export
def mojo_sqrt_newton(x: UInt64) abi("C") -> UInt64:
    if x < 2:
        return x
    var y: UInt64
    if x < 4294967296:
        if x < 65536:
            if x < 256:
                if x < 16:
                    if x < 4:
                        y = 2
                    else:
                        y = 4
                else:
                    if x < 64:
                        y = 8
                    else:
                        y = 16
            else:
                if x < 4096:
                    if x < 1024:
                        y = 32
                    else:
                        y = 64
                else:
                    if x < 16384:
                        y = 128
                    else:
                        y = 256
        else:
            if x < 16777216:
                if x < 1048576:
                    if x < 262144:
                        y = 512
                    else:
                        y = 1024
                else:
                    if x < 4194304:
                        y = 2048
                    else:
                        y = 4096
            else:
                if x < 268435456:
                    if x < 67108864:
                        y = 8192
                    else:
                        y = 16384
                else:
                    if x < 1073741824:
                        y = 32768
                    else:
                        y = 65536
    else:
        if x < 281474976710656:
            if x < 1099511627776:
                if x < 68719476736:
                    if x < 17179869184:
                        y = 131072
                    else:
                        y = 262144
                else:
                    if x < 274877906944:
                        y = 524288
                    else:
                        y = 1048576
            else:
                if x < 17592186044416:
                    if x < 4398046511104:
                        y = 2097152
                    else:
                        y = 4194304
                else:
                    if x < 70368744177664:
                        y = 8388608
                    else:
                        y = 16777216
        else:
            if x < 72057594037927936:
                if x < 4503599627370496:
                    if x < 1125899906842624:
                        y = 33554432
                    else:
                        y = 67108864
                else:
                    if x < 18014398509481984:
                        y = 134217728
                    else:
                        y = 268435456
            else:
                if x < 1152921504606846976:
                    if x < 288230376151711744:
                        y = 536870912
                    else:
                        y = 1073741824
                else:
                    if x < 4611686018427387904:
                        y = 2147483648
                    else:
                        y = 4294967296
    var q = x // y
    while q < y:
        var half = (q + y) // 2
        y = half if half > 0 else 1
        q = x // y
    return y

comptime _POWERS = SIMD[DType.uint64, 32](1, 10, 100, 1000, 10000, 100000, 1000000, 10000000, 100000000, 1000000000, 10000000000, 100000000000, 1000000000000, 10000000000000, 100000000000000, 1000000000000000, 10000000000000000, 100000000000000000, 1000000000000000000, 10000000000000000000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)

# ---- what an ordinary Mojo programmer would write (the trick Fire applies only on ARM64)
@export
def mojo_log_fast(x: UInt64) abi("C") -> UInt64:
    var powers = _POWERS
    var bits = 64 - count_leading_zeros(x)
    var k = (bits * 1233) >> 12
    return k - UInt64(x < powers[Int(k)])

@export
def mojo_sqrt_fast(x: UInt64) abi("C") -> UInt64:
    var y = UInt64(sqrt(Float64(x)))
    if y > 4294967295:
        y = 4294967295
    return y - UInt64(y * y > x)

# ---- Adler-32: the same four-lane loop as Fire's adler.fire
@export
def mojo_adler(var state: UInt64, var p: U8, var length: UInt64) abi("C") -> UInt64:
    while True:
        var n: UInt64 = 65536 if length > 65536 else length
        var k = n - n % 4
        var a: UInt64 = 0
        var b: UInt64 = 0
        var c: UInt64 = 0
        var d: UInt64 = 0
        var total: UInt64 = 0
        var i = 0
        while i != Int(k):
            a += UInt64(p[unsafe_offset=i])
            b += UInt64(p[unsafe_offset=i + 1])
            c += UInt64(p[unsafe_offset=i + 2])
            d += UInt64(p[unsafe_offset=i + 3])
            total += (a + b) + (c + d)
            i += 4
        var duo = (a + b + c + d) + (total * 4 - b - c * 2 - d * 3) * 16777216
        var a0 = state % 65536
        var x = a0 + duo % 16777216
        var y = state // 65536 + k * a0 + duo // 16777216
        while i != Int(n):
            x += UInt64(p[unsafe_offset=i])
            y += x
            i += 1
        state = x % 65521 + (y % 65521) * 65536
        if n == length:
            return state
        p = p.unsafe_offset(Int(n))
        length -= n

# ---- Levenshtein, scalar: the same three-row sweep as Fire's levenshtein.fire
def _dist(a: U8, m: Int, b: U8, n: Int, row: U64) -> UInt64:
    for j in range(m):
        row[unsafe_offset=j] = UInt64(j + 1)
    var i = 0
    while i < n:
        if i + 3 > n:
            var ch = b[unsafe_offset=i]
            var d = UInt64(i)
            var left = UInt64(i + 1)
            for p in range(m):
                var above = row[unsafe_offset=p]
                var v = d + UInt64(a[unsafe_offset=p] != ch and above >= d and left >= d)
                row[unsafe_offset=p] = v
                d = above
                left = v
            i += 1
        else:
            var c0 = b[unsafe_offset=i]
            var c1 = b[unsafe_offset=i + 1]
            var c2 = b[unsafe_offset=i + 2]
            var d = UInt64(i)
            var l0 = UInt64(i + 1)
            var l1 = UInt64(i + 2)
            var l2 = UInt64(i + 3)
            for p in range(m):
                var x = a[unsafe_offset=p]
                var above = row[unsafe_offset=p]
                var v0 = d + UInt64(x != c0 and above >= d and l0 >= d)
                var v1 = l0 + UInt64(x != c1 and v0 >= l0 and l1 >= l0)
                var v2 = l1 + UInt64(x != c2 and v1 >= l1 and l2 >= l1)
                row[unsafe_offset=p] = v2
                d = above
                l0 = v0
                l1 = v1
                l2 = v2
            i += 3
    return row[unsafe_offset=m - 1]

@export
def mojo_lev(words: U64, count: UInt64, ordered: UInt64) abi("C") -> U64:
    var n = Int(count)
    var out = external_call["malloc", U64](n * (n - 1) * 8)
    var row = external_call["malloc", U64](750 * 8)
    var k = 0
    for i in range(n):
        for j in range(0 if ordered != 0 else i + 1, n):
            if i == j:
                continue
            var a = U8(unsafe_from_address=Int(words[unsafe_offset=i * 2]))
            var m = Int(words[unsafe_offset=i * 2 + 1])
            var b = U8(unsafe_from_address=Int(words[unsafe_offset=j * 2]))
            var l = Int(words[unsafe_offset=j * 2 + 1])
            if m > l:
                out[unsafe_offset=k] = _dist(b, l, a, m, row)
            else:
                out[unsafe_offset=k] = _dist(a, m, b, l, row)
            k += 1
    external_call["free", NoneType](row)
    return out

# ---- Levenshtein, SIMD anti-diagonal: the sweep Fire's C scheduler calls
def _cells[W: Int](dst: U16, diag: U16, above: U16, left: U16, col: U8, row: U8, i: Int):
    var d = diag.unsafe_offset(i).unsafe_load[width=W]()
    var a = above.unsafe_offset(i).unsafe_load[width=W]()
    var l = left.unsafe_offset(i).unsafe_load[width=W]()
    var x = col.unsafe_offset(i).unsafe_load[width=W]()
    var y = row.unsafe_offset(i).unsafe_load[width=W]()
    var inc = x.ne(y) & a.ge(d) & l.ge(d)
    dst.unsafe_offset(i).unsafe_store(d + inc.cast[DType.uint16]())

def _sweep[W: Int](dst: U16, diag: U16, above: U16, left: U16, col: U8, row: U8, n: Int):
    if n < W:
        for i in range(n):
            _cells[1](dst, diag, above, left, col, row, i)
        return
    var i = 0
    while i + W <= n:
        _cells[W](dst, diag, above, left, col, row, i)
        i += W
    # the tail overlaps the last block: inputs never change, so cells are rewritten with the same value
    if i < n:
        _cells[W](dst, diag, above, left, col, row, n - W)

@export
def mojo_sweep8(dst: U16, diag: U16, above: U16, left: U16, col: U8, row: U8, n: UInt64) abi("C"):
    _sweep[8](dst, diag, above, left, col, row, Int(n))

@export
def mojo_sweep16(dst: U16, diag: U16, above: U16, left: U16, col: U8, row: U8, n: UInt64) abi("C"):
    _sweep[16](dst, diag, above, left, col, row, Int(n))
