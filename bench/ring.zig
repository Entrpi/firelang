// Same precondition as Fire: i < n, so n != 0 and i + 1 fits in u64.
// fire: requires i < n
// fire: ensures result < n
export fn zig_mod(i: u64, n: u64) u64 {
    return (i + 1) % n;
}

// fire: requires i < n
// fire: ensures result < n
export fn zig_reset(i: u64, n: u64) u64 {
    const next = i + 1;
    return if (next == n) 0 else next;
}
