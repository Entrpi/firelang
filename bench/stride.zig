// Both stride variants require i < n, stride < n, n <= 2^63.
// fire: requires i < n
// fire: requires stride < n
// fire: requires n <= 9223372036854775808
// fire: ensures result < n
export fn zig_stride_mod(i: u64, stride: u64, n: u64) u64 {
    return (i + stride) % n;
}

// fire: requires i < n
// fire: requires stride < n
// fire: requires n <= 9223372036854775808
// fire: ensures result < n
export fn zig_stride_wrap(i: u64, stride: u64, n: u64) u64 {
    const sum = i + stride;
    return if (sum >= n) sum - n else sum;
}
