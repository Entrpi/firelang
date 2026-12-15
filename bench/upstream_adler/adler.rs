#![no_std]

// Simple Rust port of the Adler-32 recurrence. At 64 KiB the two sums fit in u64.
#[no_mangle]
pub unsafe extern "C" fn rust_adler(state: u64, p: *const u8, n: u64) -> u64 {
    let input = core::slice::from_raw_parts(p, n as usize);
    let (mut a, mut b) = (state & 65535, state >> 16);
    for block in input.chunks(65536) {
        for &byte in block {
            a += u64::from(byte);
            b += a;
        }
        a %= 65521;
        b %= 65521;
    }
    a | (b << 16)
}
