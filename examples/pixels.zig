// A linear 24-bit sensor channel with a black level of 4096 counts.
// Remove the pedestal without going negative, then add one stop of exposure.
// fire: requires sample < 16_777_216
// fire: ensures result < 33_554_432
export fn expose(sample: u64) u64 {
    return (@max(sample, 4096) - 4096) * 2;
}
