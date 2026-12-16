# Fire against Mojo on x86-64

The published comparisons were measured on Apple silicon. This runs some of the same workloads
on x86-64 Linux, with ports of the Fire kernels to Mojo 1.2.0 and one C driver for all of them.

```sh
sh bootstrap/build.sh --seed                 # rebuild after switching Fire revisions
sh bench/mojo/run.sh                          # Mojo built for this CPU
MOJO_TARGET_CPU=x86-64 sh bench/mojo/run.sh   # Mojo built for the baseline CPU, as Fire targets
```

Needs mojo 1.2.0, gcc, binutils, rustc, curl and libz3 on `PATH`. The word lists are downloaded
and checked against their SHA-256.

The [manual Linux workflow](https://github.com/justrach/firelang/actions/workflows/mojo.yml) builds Fire from the C seed, pins both runs to the same logical CPU, and saves `baseline.txt` and `native.txt`. Only Mojo’s CPU target changes between the two runs. Rust and the C driver use the host CPU in both.

## Original results from [PR #7](https://github.com/justrach/firelang/pull/7)

AMD Ryzen 9 3900X, WSL2, pinned to one core with `taskset`, 2026-12-16, Fire 106d21d. Medians;
lower is better, **bold** is the faster one. Rust is built with `target-cpu=native` only.

### Same CPU target: Fire and Mojo both on baseline x86-64

| Workload | Fire | Mojo | Faster |
| :-- | --: | --: | :-- |
| log10, predictable inputs (ns/call) | 6.47 | **2.39** | Mojo 2.7× |
| log10, random inputs (ns/call) | 18.23 | **5.01** | Mojo 3.6× |
| isqrt, predictable inputs (ns/call) | 43.12 | **23.61** | Mojo 1.8× |
| isqrt, random inputs (ns/call) | 54.76 | **27.07** | Mojo 2.0× |
| Adler-32, 128 MiB (ms) | 304.60 | **35.20** | Mojo 8.7× |
| Levenshtein scalar, 2,556 pairs (ms) | 268.87 | **41.48** | Mojo 6.5× |
| Levenshtein scalar, 7,656 pairs (ms) | 2929.45 | **439.51** | Mojo 6.7× |
| Levenshtein SIMD 8 lanes, 2,556 pairs (ms) | **10.02** | 10.19 | Fire 1.02× |
| Levenshtein SIMD 8 lanes, 7,656 pairs (ms) | **88.33** | 91.61 | Fire 1.04× |

### Mojo built for this CPU, with rewrites and Rust

| Workload | Fire | Mojo, same algorithm | Mojo, rewritten | Rust std |
| :-- | --: | --: | --: | --: |
| log10, predictable inputs (ns/call) | 6.48 | 2.44 | 2.93 | **2.27** |
| log10, random inputs (ns/call) | 18.43 | 5.22 | **3.01** | 5.48 |
| isqrt, predictable inputs (ns/call) | 43.62 | 23.71 | **2.57** | 9.08 |
| isqrt, random inputs (ns/call) | 54.80 | 28.30 | **2.59** | 12.10 |
| Adler-32, 128 MiB (ms) | 305.38 | **24.38** | | |
| Levenshtein scalar, 2,556 pairs (ms) | 272.54 | **41.57** | | |
| Levenshtein scalar, 7,656 pairs (ms) | 2881.92 | **436.08** | | |
| Levenshtein SIMD, 2,556 pairs, 8 lanes (ms) | 9.90 | | **8.52** | |
| Levenshtein SIMD, 7,656 pairs, 8 lanes (ms) | 85.80 | | **72.19** | |
| Levenshtein SIMD, 7,656 pairs, 16 lanes (ms) | | | **67.60** | |

"Rewritten" means a bit count and table (log10), the hardware square root (isqrt) or a hand-written SIMD sweep.

## Reading the original results

- Scalar code: the Mojo ports were 1.8 to 13 times faster than Fire (1.8 to 9 times with the
  baseline build). The x86-64 code Fire emitted for the integer kernels keeps intermediate values
  on the stack.
- SIMD edit distance: at the same CPU baseline Fire's 8-lane sweep was 2 to 4% faster than Mojo's,
  compared within that run. Mojo took 14 to 21% less time only when built for this CPU.
- At `106d21d` the square root and log10 rewrites were ARM64-only. Since `v0.1.0`, eligible trees and bounded Newton loops also use optimized x86-64 code in checked builds and trusted exports. Matching source algorithms need not imply matching machine instructions.

## Fairness notes

- The first Mojo SIMD sweep finished each diagonal with a scalar loop and was slower than Fire's.
  It was changed to overlap the last vector block after that result was seen.
- The integer kernels are built with `--system` and without their `requires` lines, to export a
  symbol. At the original revision, the first 150 instructions of each matched the checked build.
- Fire's SIMD sweep is the one `.pairs.map` emits, run by `runtime/distances.c`; Mojo's sweep runs
  under the same scheduler.
- Not measured: Apple silicon, Metal, Zig and build times. One machine only.
