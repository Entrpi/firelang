# Fire against Mojo on x86-64

The published comparisons were measured on Apple silicon. This runs some of the same workloads
on x86-64 Linux, with ports of the Fire kernels to Mojo 1.2.0 and one C driver for all of them.

```sh
sh bench/mojo/run.sh                          # Mojo built for this CPU
MOJO_TARGET_CPU=x86-64 sh bench/mojo/run.sh   # Mojo built for the baseline CPU, as Fire targets
```

Needs mojo 1.2.0, gcc, binutils, rustc, curl and libz3 on `PATH`. The word lists are downloaded
and checked against their SHA-256.

## Results

AMD Ryzen 9 3900X, WSL2, pinned to one core with `taskset`, 2026-12-16, Fire 106d21d. Medians,
lower is better. "Same algorithm" is a direct port of the Fire source. "Rewritten" uses a bit
count and table (log10), the hardware square root (isqrt) or a hand-written SIMD sweep.
Mojo columns give the build for this CPU first, then the baseline x86-64 build. Rust is built
with `target-cpu=native` only.

| Workload | Fire | Mojo, same algorithm | Mojo, rewritten | Rust std |
| --- | ---: | ---: | ---: | ---: |
| log10, predictable inputs (ns/call) | 6.48 | 2.44 / 2.39 | 2.93 / 4.15 | 2.27 |
| log10, random inputs (ns/call) | 18.43 | 5.22 / 5.01 | 3.01 / 4.14 | 5.48 |
| isqrt, predictable inputs (ns/call) | 43.62 | 23.71 / 23.61 | 2.57 / 2.63 | 9.08 |
| isqrt, random inputs (ns/call) | 54.80 | 28.30 / 27.07 | 2.59 / 2.61 | 12.10 |
| Adler-32, 128 MiB (ms) | 305 | 24.4 / 35.2 | | |
| Levenshtein scalar, 2,556 pairs (ms) | 272.5 | 41.6 / 41.5 | | |
| Levenshtein scalar, 7,656 pairs (ms) | 2882 | 436 / 440 | | |
| Levenshtein SIMD 8 lanes, 2,556 pairs (ms) | 9.90 | | 8.52 / 10.19 | |
| Levenshtein SIMD 8 lanes, 7,656 pairs (ms) | 85.8 | | 72.2 / 91.6 | |
| Levenshtein SIMD 16 lanes, 7,656 pairs (ms) | | | 67.6 / 91.8 | |

## Reading them

- Scalar code: the Mojo ports were 1.8 to 13 times faster than Fire (1.8 to 9 times with the
  baseline build). The x86-64 code Fire emitted for the integer kernels keeps intermediate values
  on the stack.
- SIMD edit distance: at the same CPU baseline Fire's 8-lane sweep was 2 to 4% faster than Mojo's,
  compared within that run. Mojo took 14 to 21% less time only when built for this CPU.
- The square root and log10 rewrites described in the main README are for ARM64. Nothing here says
  how Fire and Mojo compare there.

## Fairness notes

- The first Mojo SIMD sweep finished each diagonal with a scalar loop and was slower than Fire's.
  It was changed to overlap the last vector block after that result was seen.
- The integer kernels are built with `--system` and without their `requires` lines, to export a
  symbol. The first 150 instructions of each matched the checked build.
- Fire's SIMD sweep is the one `.pairs.map` emits, run by `runtime/distances.c`; Mojo's sweep runs
  under the same scheduler.
- Not measured: Apple silicon, Metal, Zig and build times. One machine only.
