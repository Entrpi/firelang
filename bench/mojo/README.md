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

The [manual Linux workflow](https://github.com/justrach/firelang/actions/workflows/mojo.yml) builds Fire from the C seed, pins both runs to the same logical CPU, and saves `baseline.txt` and `native.txt`. Only Mojo’s CPU target changes between the two runs. Rust and the C driver use the host CPU in both. Set `compare_release` to build Fire v0.1.0 first and run the same benchmark with both compilers in one job. The release measurements are saved as `release-baseline.txt` and `release-native.txt`.

## Register loops on Linux x86-64

Compared with v0.1.0, Fire `be8608b` was **6.8–7.2× faster on scalar edit distance** and **1.9× faster on Adler-32**. Fire beat the scalar Mojo port on both lists. Mojo’s best SIMD sweep still won on each list, and its hardware square root was fastest. The Adler-32 lead changed with the Mojo target.

Both compilers were rebuilt from the C seed in one Ubuntu 24.04 workflow job with Mojo 1.2.0, rustc 1.100.1 and GCC 13.3.0. Both used the same benchmark sources, inputs and logical CPU. Each compiler ran with both Mojo targets, v0.1.0 (`58a94aa`) first. The Mojo and Rust columns are from the run beside `be8608b`, not from the release run. The two Fire builds ran sequentially, not interleaved.

Lower is better. The C driver rotates implementation order within each run and reports medians over 20 rounds for integers, 12 for Adler-32 and 10 for edit distance. All four runs passed the 66,543 integer checks, the 128 MiB checksum and full comparisons of every distance. “Source port” refers to the source algorithm, not necessarily the instructions emitted by Fire. Alternatives are the bit trick, hardware square root and SIMD sweeps.

### Mojo targeting baseline x86-64, paired run

| Workload | Fire v0.1.0 | Fire `be8608b` | Mojo source port | Mojo alternative | Rust std |
| :-- | --: | --: | --: | --: | --: |
| log10, predictable (ns/call) | 1.43 | 1.42 | 2.03 | 2.35 | 1.97 |
| log10, random (ns/call) | 1.56 | 1.55 | 5.20 | 2.37 | 5.62 |
| isqrt, predictable (ns/call) | 7.32 | 7.32 | 10.86 | 2.20 | 6.75 |
| isqrt, random (ns/call) | 7.37 | 7.36 | 23.25 | 2.21 | 13.07 |
| Adler-32, 128 MiB (ms) | 147.23 | 76.58 | 71.53 | — | — |
| Scalar, 2,556 pairs (ms) | 166.88 | 24.44 | 41.62 | — | — |
| Scalar, 7,656 pairs (ms) | 1737.09 | 241.27 | 429.72 | — | — |
| SIMD 8, 2,556 pairs (ms) | 9.33 | 9.39 | — | 8.78 | — |
| SIMD 8, 7,656 pairs (ms) | 74.20 | 75.14 | — | 71.80 | — |
| SIMD 16, 2,556 pairs (ms) | — | — | — | 10.14 | — |
| SIMD 16, 7,656 pairs (ms) | — | — | — | 78.22 | — |

### Mojo targeting the host CPU, paired run

| Workload | Fire v0.1.0 | Fire `be8608b` | Mojo source port | Mojo alternative | Rust std |
| :-- | --: | --: | --: | --: | --: |
| log10, predictable (ns/call) | 1.44 | 1.46 | 2.05 | 3.08 | 1.98 |
| log10, random (ns/call) | 1.55 | 1.56 | 5.24 | 3.15 | 5.63 |
| isqrt, predictable (ns/call) | 7.32 | 7.32 | 10.88 | 1.57 | 6.80 |
| isqrt, random (ns/call) | 7.36 | 7.38 | 23.36 | 1.57 | 13.09 |
| Adler-32, 128 MiB (ms) | 146.65 | 77.28 | 79.89 | — | — |
| Scalar, 2,556 pairs (ms) | 165.84 | 24.48 | 36.35 | — | — |
| Scalar, 7,656 pairs (ms) | 1738.04 | 241.37 | 373.50 | — | — |
| SIMD 8, 2,556 pairs (ms) | 9.37 | 9.41 | — | 8.88 | — |
| SIMD 8, 7,656 pairs (ms) | 74.35 | 75.05 | — | 69.97 | — |
| SIMD 16, 2,556 pairs (ms) | — | — | — | 8.13 | — |
| SIMD 16, 7,656 pairs (ms) | — | — | — | 53.98 | — |

## Linux x86-64 results with Fire v0.1.0

The benchmark at `2a53682` used the `v0.1.0` compiler sources, Mojo 1.2.0, rustc 1.100.1 and GCC 13.3.0 on an Ubuntu 24.04 GitHub-hosted runner. Both runs passed the integer reference checks, Adler-32 checksum and full edit-distance comparisons. Medians below are in ns/call for integers and ms for batches (20, 12 and 10 rounds respectively). Lower is better. Compare within each run, not against the different machine in the original submission.

Fire was fastest for log10. Mojo’s hardware square root beat Fire, while Fire beat Mojo’s Newton implementation. Mojo also led on Adler-32 and edit distance. Fire’s integer lowering can change the algorithm, so the Mojo source port and the alternative Mojo implementations are shown separately.

### Mojo targeting baseline x86-64

| Workload | Fire | Mojo source port | Mojo bit trick / hardware sqrt | Rust std |
| :-- | --: | --: | --: | --: |
| log10, predictable inputs | 1.38 | 1.95 | 2.24 | 1.88 |
| log10, random inputs | 1.48 | 4.89 | 2.26 | 5.12 |
| isqrt, predictable inputs | 6.96 | 10.38 | 2.10 | 6.37 |
| isqrt, random inputs | 6.99 | 22.29 | 2.10 | 12.25 |
| Adler-32, 128 MiB | 151.36 | 79.71 | — | — |

| Edit distance | Fire scalar | Mojo scalar | Fire SIMD 8 | Mojo SIMD 8 | Mojo SIMD 16 |
| :-- | --: | --: | --: | --: | --: |
| 2,556 pairs | 169.60 | 40.15 | 8.89 | 8.18 | 9.56 |
| 7,656 pairs | 1789.23 | 414.38 | 70.66 | 67.14 | 73.07 |

### Mojo targeting the host CPU

| Workload | Fire | Mojo source port | Mojo bit trick / hardware sqrt | Rust std |
| :-- | --: | --: | --: | --: |
| log10, predictable inputs | 1.36 | 1.93 | 2.95 | 1.87 |
| log10, random inputs | 1.48 | 4.84 | 2.98 | 5.13 |
| isqrt, predictable inputs | 6.94 | 10.36 | 1.49 | 6.36 |
| isqrt, random inputs | 7.09 | 22.42 | 1.50 | 12.34 |
| Adler-32, 128 MiB | 151.14 | 81.00 | — | — |

| Edit distance | Fire scalar | Mojo scalar | Fire SIMD 8 | Mojo SIMD 8 | Mojo SIMD 16 |
| :-- | --: | --: | --: | --: | --: |
| 2,556 pairs | 170.44 | 34.75 | 8.89 | 8.41 | 8.06 |
| 7,656 pairs | 1818.02 | 354.30 | 70.58 | 66.20 | 54.09 |

## Contributor’s same-machine rerun

The [PR #7 follow-up](https://github.com/justrach/firelang/pull/7#issuecomment-7787140242) compares `106d21d` and `e2ec126` on the original pinned core. The latter uses the v0.1.0 compiler, before register-loop lowering. These are the contributor’s medians of three runs with Mojo targeting the host CPU. Do not compare absolute times with the Ubuntu runner above.

| Workload | Fire `106d21d` | Fire `e2ec126` | Mojo source port | Mojo alternative | Rust std |
| :-- | --: | --: | --: | --: | --: |
| log10, predictable (ns/call) | 6.48 | 1.68 | 2.46 | 2.90 | 2.20 |
| log10, random (ns/call) | 18.43 | 1.68 | 5.12 | 2.90 | 5.43 |
| isqrt, predictable (ns/call) | 43.62 | 3.96 | 23.64 | 2.64 | 8.95 |
| isqrt, random (ns/call) | 54.80 | 5.83 | 27.72 | 2.61 | 12.26 |
| Adler-32, 128 MiB (ms) | 305.38 | 228.28 | 27.05 | — | — |
| Scalar edit distance, 2,556 pairs (ms) | 272.54 | 234.39 | 41.95 | — | — |
| Scalar edit distance, 7,656 pairs (ms) | 2881.92 | 2456.38 | 428.90 | — | — |
| SIMD 8, 2,556 pairs (ms) | 9.90 | 10.08 | — | 8.92 | — |
| SIMD 8, 7,656 pairs (ms) | 85.80 | 85.29 | — | 75.79 | — |
| SIMD 16, 7,656 pairs (ms) | — | — | — | 67.63 | — |

The contributor noted that Fire’s `isqrt` varied from 3.45 to 5.88 ns across the six runs. Their linked comment also reports the baseline x86-64 target.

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
- As noted in the [contributor’s rerun](https://github.com/justrach/firelang/pull/7#issuecomment-7787140242), scalar Fire allocates and frees a row per word pair in `distance`, whereas `mojo_lev` allocates one row for the whole batch. These timings include that difference; they do not isolate the cost of allocation.
- This comparison does not measure Apple silicon, Metal, Zig or build times.
