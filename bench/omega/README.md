# Fire vs Omega (pure seeded OM-2) ARM64 benchmark suite

Reproducible head-to-head comparison between Fire (`justrach/firelang` v0.0.3.5, commit `0e94cbb`, built with `FIRE_PROFILE=release`) and Omega (`drakestapleton/omega-mv`, commit `069c711b8` on Interplane / `c97fa45a5` on GitHub, pure seeded `omc` cold-bootstrapped from the 408-byte `seed0.hex` with zero C/LLVM/Z3).

## Reproducing

From the Fire checkout on Apple Silicon macOS or Linux (AArch64 or x86-64), with a native `omc` binary from `omega-mv`:

```sh
sh bench/omega/run.sh /path/to/omega-mv/seed/out/omc-macos
```

On Linux AArch64 use `seed/out/omc`; on Linux x86-64 use `seed/out/omc-x86_64`. The `.om` files in this folder carry no hardcoded target line; `run.sh` prepends `target a64macos` or `target x86linux` automatically for the host platform.

Every workload verifies exact output parity before timing and exits non-zero on any mismatch. For `W6 Levenshtein`, `run.sh` uses Ben Dicken's 72-word corpus (`levenshtein-words.txt`, verified against SHA-256 `d56994d755a1c7f7e89a6a35994c58b448ea664e822fb8c81b30d7a7a34967cb`, matching `bench/mojo/run.sh`).

## Apple M2 Results (8-core ARM64 macOS, 9-run median)

Measured on Apple M2 (`Fire 0.0.3.5` `0e94cbb`, `firec` SHA-256 `78e5705f62bba987d40734f5a3c88f828470560ebdde4b91e07302d3ecc6136d`; `omega-mv` `069c711b8` / `c97fa45a5`, `seed/out/omc-macos` SHA-256 `dc8adbdf3c1f2cfc3ee98155194e6c6bcefc745e77481119b55097fc6c936458`). Lower is better.

### Runtime Execution (bit-exact outputs verified)

| Workload | Fire v0.0.3.5 (ms) | Omega (ms) | Faster | Exact Output |
| :--- | ---: | ---: | :--- | ---: |
| `W1 isqrt (20M, same branch tree)` | **20.33** | 87.36 | Fire 4.30x | `854373294` |
| `W1 isqrt (20M, portable clz Newton)` | **20.33** | 56.96 | Fire 2.80x | `854373294` |
| `W1 isqrt (20M, hardware fsqrt + int guard)` | 20.33 | **20.22** | Omega 1.01x | `854373294` |
| `W2 ilog10 (10M, same branch tree)` | **30.34** | 71.98 | Fire 2.37x | `108340083` |
| `W2 ilog10 (10M, portable clz + LUT + CSEL)` | 30.34 | **23.35** | Omega 1.30x | `108340083` |
| `W3 queens(9)` | 35.80 | **3.01** | Omega 11.89x | `352` |
| `W4 stride-4 loop (20M)` | 46.49 | **35.37** | Omega 1.31x | `875517672` |
| `W5 modexp (1M)` | 78.80 | **73.70** | Omega 1.07x | `371891436` |
| `W6 Levenshtein (2,556 pairs, 3-row scalar DP)` | 21.02 (scalar) | **20.90** (scalar) | Omega 1.01x | `554324` |
| `W6 Levenshtein (2,556 pairs, Myers vs --grid NEON)` | 5.95 (`--grid` NEON) | **4.14** (64-bit Myers) | Omega 1.44x | `554324` |
| `W7 Adler-32 (64 MiB/pass, byte loop)` | **12.82** scalar / **3.31** NEON | 14.34 (byte) | Fire 1.12x scalar | `1295265896` |
| `W7 Adler-32 (64 MiB/pass, 8-byte scalar unroll)` | 12.82 scalar / **3.31** NEON | **12.62** (8-byte scalar) | Omega 1.02x scalar | `1295265896` |
| `W7 Adler-32 (64 MiB/pass, 128-bit SIMD 32B/iter)` | 12.82 scalar / 3.31 NEON | **2.49** (128-bit NEON) | Omega 1.33x NEON | `1295265896` |

### Native Compile Time (single-file build to signed ARM64 Mach-O)

- **Fire v0.0.3.5 (`--release`)**: `40.84 - 55.47 ms` on `bench/builds.py`; `845 - 1,611 ms` on contract-checked full builds (`Z3 4.15.0`).
- **Omega (`seed/out/omc-macos`)**: `3.00 - 3.27 ms` direct single-file compile across all workloads (including solver-free local range propagation, `requires`/`ensures` contract checks, 128-bit NEON lowering, and embedded ad-hoc `LC_CODE_SIGNATURE`).

## Methodology Notes and Limits

- **Algorithm variants are listed separately.** On `W1 isqrt`, disassembly of Fire's native binary showed Fire lowered `isqrt` to `ucvtf d0, x0; fsqrt d0, d0`. The table therefore reports three Omega variants side by side: the exact 32-branch tree (`w1_isqrt.om`), a pure-integer `clz`-seeded Newton loop (`w1_isqrt_clz.om`), and an exact hardware `fsqrt` with integer verification guards (`w1_isqrt_fsqrt.om`).
- **Levenshtein variants are listed separately.** `w6_lev.om` implements the exact same 3-row scalar DP recurrence as `bench/levenshtein.fire` (`20.90 ms` vs Fire's `21.02 ms` scalar). `w6_lev_myers.om` implements portable multi-word 64-bit Myers bit-parallel edit distance (`4.14 ms` vs Fire's `5.95 ms` `--grid` NEON) and is labeled as a different algorithm.
- **Linear vs nonlinear contracts in `W4 stride`.** Both `w4_stride.fire` and `w4_stride.om` use linear `acc + mix + (idx % 31)` so Fire's Z3 proof obligation discharges cleanly without returning `proof solver inconclusive`.
- **`W3 queens(9)`** uses Fire's `examples/queens.fire` (`nat`, `queens(9) = 352`) because a `u64` dual-recursion variant triggered a Z3 4.15.0 assertion (`ast.cpp:388`).
- **`W7 Adler-32`** reports Omega's scalar (`w7_adler.om`, `w7_adler_u8.om`) and 128-bit SIMD (`w7_adler_neon.om`, 32 bytes per iteration via `v16u8`/`v8u16`/`v4u32` `vaddwl`/`vaddwh`/`vadalp`, with portable x86-64 SSE2 fallback) implementations beside Fire's measured scalar and NEON baselines from `bench/upstream_adler/adler.fire`.
- Differences reflect compiler code generation, verification architecture (Z3 vs solver-free local interval propagation), and algorithm choices on one machine (Apple M2). They do not rank entire languages.
