# hbench: 20 kernels in Fire, C, Rust, Zig and Go

[hlangdev/hbench](https://github.com/hlangdev/hbench) is a public suite of 20 small programs. The Fire programs here are ports of its C programs. The C programs in `c/` are copies of the ones there (BSD-3-Clause, see [`c/LICENSE`](c/LICENSE)). Each program prints one `RESULT=` line, and Fire's must be the same as C's.

Each port starts with a list of what it does differently from C. Fire has no structs, no pointers, no `malloc` for single nodes, no float literals and no sine, and it checks indexes that it reads from memory.

These are microbenchmarks for work on the compiler. They say little about whole programs: for those see [`bench/dropin/`](../dropin) and [`bench/crucible/`](../crucible).

## Run

After `sh bootstrap/build.sh --seed` (Windows: `.\bootstrap\build.ps1 -Seed`), from the root of the checkout:

```sh
python3 -B bench/check_hbench.py                          # same results as C? CI runs this too
python3 -B bench/hbench/run.py                            # times of Fire and C
python3 -B bench/hbench/run.py --upstream PATH/TO/hbench  # also the Rust, Zig and Go programs of the suite
```

`run.py` starts each program once to warm up and then five times, always as a new process, and takes the median. The languages take turns. If two results differ it stops. C is built with `gcc -O3 -ffp-contract=off` (`clang` on macOS, `zig cc` on Windows), Rust with `rustc -C opt-level=3`, Zig with `-O ReleaseFast` and Go with `go build`, as the suite does. On Windows only kernels 01 to 15 have a C program that compiles, because the rest use POSIX threads.

## Earlier results, kernels 01 to 05

From older compilers, other machines and two timed runs instead of five. `Round 4` and so on count the passes over the compiler at that time. The H chart of 0.0.3.6 comes from an AMD Ryzen 9 7950X.

### macOS M4 Pro (ARM64, Rounds 1–5)

Cold-process wall time, 1 warmup + 2 timed, median. `clang 21 -O3` is the paired C baseline from the same run. Round-4 Fire times are the previous pass on this VM.

| Kernel | Fire (round 4) | Fire (round 5) | C | vs C (round 5) |
|---|---:|---:|---:|---:|
| `01_sieve` | 127.8 ms | 133.6 ms | 74.1 ms | 1.80x |
| `02_nbody` | 844.5 ms | 753.7 ms | 376.3 ms | 2.00x |
| `03_matmul` | 23.0 ms | 22.4 ms | 19.5 ms | 1.15x |
| `04_mandelbrot` | 1061.8 ms | 1055.1 ms | 769.8 ms | 1.37x |
| `05_quicksort` | 201.4 ms | 203.0 ms | 97.0 ms | 2.09x |

Round-5 compiler work (not kernel matchers): scaled `LDR`/`STR` `[Xn, Xm, lsl #log2(width)]`; `*(2^a-2^b)` such as `56=64-8` as `LSL` + `SUB …, lsl`; `FMOV Dd, #imm8`; mixed-home `FMADD`/`FMSUB` into `d16..`; `FDIV` evaluates the divisor first. Round-4 work kept 8-arg tail-recursive state machines in `x19..x28` so `qs` is frame-free, d-home FMA, and stride-8 f64 axpy as four `ldr q` / `fmla.2d` / `str q` steps. Remaining gap vs clang is mostly `05_quicksort` partition/insertion vs C’s pointer Hoare loops, nbody offset rematerialization, and sieve wrap/`uxtb` on the bit-set.

### Linux x86_64 (PR #30, merged)

Host: Linux x86_64, Intel Xeon (Cloud Agent VM). Protocol: 1 warmup + 2 timed cold processes. C is `cc -O3` (`-lm` for n-body). Exact `RESULT=` parity held on all five. “Before” is the first pass on that PR; “now” is the squash that landed on `main`.

| Bench | C ms | Fire before | vs C before | Fire now | vs C now | vs 0.0.3.6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `01_sieve` | 165.91 | 883.96 | 5.48× | 513.86 | 3.10× | 0.352× |
| `02_nbody` | 1071.61 | 11512.87 | 10.75× | 2278.49 | 2.13× | 0.105× |
| `03_matmul` | 44.30 | 1409.43 | 30.34× | 249.77 | 5.64× | 0.101× |
| `04_mandelbrot` | 1270.74 | 11824.94 | 9.31× | 2460.55 | 1.94× | 0.691× |
| `05_quicksort` | 165.80 | 1094.51 | 6.54× | 955.73 | 5.76× | 0.374× |

x64 compiler work (general, not benchmark-shaped): wrapping `bitAdd`/`bitSub`/`bitMul` in the scalar and register-loop paths (IMUL binds the destination register; the old encoding was `imul rax, rax`), ByteBuf `get`/`set`/`get64`/`set64`/`len` in register loops, XMM-resident f64, nested `if` / `||` / `Float.cmp` so early-exit loops stay frame-free, r12 ByteBuf data hoist, and inlined SSE2 `Float` add/sub/mul/div/neg/sqrt plus saturating `toI64` / `fromU64` / `cmp` / `floor`. Opcode map is shared with ARM64: 136..141 bit logic/shifts/ctz, 142 add, 143 sub, 144 mul.

### Linux results (Round 4)

Same Xeon VM and protocol as Round 3 (PR #34). C is `cc -O3`. Exact `RESULT=` parity held on all five.

| Bench | C ms | Fire R4 ms | R3 vs C | R4 vs C |
| --- | ---: | ---: | ---: | ---: |
| `01_sieve` | 159.60 | 469.06 | 3.07× | 2.94× |
| `02_nbody` | 1076.89 | 2243.56 | 2.08× | 2.08× |
| `03_matmul` | 44.49 | 62.82 | 1.95× | 1.41× |
| `04_mandelbrot` | 1290.30 | 1613.35 | 1.31× | 1.25× |
| `05_quicksort` | 164.10 | 605.06 | 3.78× | 3.69× |

Round 4 compiler (general x64 register loops only): 4-wide `f64x2` axpy, `ucomisd`+`jbe` for `Float.cmp = 2` with hoisted float literals, param-stride induction (`j+p`), skip iv-independent leading bound-exits so Hoare `scanI` probes `i >= n`, `AND`/`OR`/`XOR` imm, `BTS` for `1<<x`, and `shl`/`lea` for `*2/3/4/5/8/9`.

### Windows results (PR #31, merged)

Host: Windows AMD64, Intel Xeon (Cloud Agent VM). Protocol: 1 warmup + 2 timed cold processes. C is `zig cc -O3 -ffp-contract=off`. Exact `RESULT=` parity held on all five.

Round 2 takes Linux PR #30’s nested-`if` register loops, XMM-resident `f64` lets, and `r12` ByteBuf data-pointer hoist and runs them on Win64 (4 GP args, extra callee-saved `rsi`/`rdi`, thin `runtime/os_win.c`).

| Bench | C ms | Fire Round 1 | Fire Round 2 | vs C | vs Round 1 Fire |
| --- | ---: | ---: | ---: | ---: | ---: |
| `01_sieve` | 158.64 | 905.52 | 513.03 | 3.23× | 0.567× |
| `02_nbody` | 1084.02 | 11544.29 | 2352.39 | 2.17× | 0.204× |
| `03_matmul` | 50.59 | 1403.37 | 265.13 | 5.24× | 0.189× |
| `04_mandelbrot` | 1359.49 | 12411.88 | 2513.23 | 1.85× | 0.202× |
| `05_quicksort` | 172.86 | 1157.43 | 963.25 | 5.57× | 0.832× |

Round 1 (before merging Linux nested-`if` / XMM / `r12` hoist):

| Bench | C ms | Fire 0.0.3.6 (7950X chart) | Fire Round 1 (this VM) | vs C | vs 0.0.3.6 Fire |
| --- | ---: | ---: | ---: | ---: | ---: |
| `01_sieve` | 159.62 | 1461.67 | 905.52 | 5.67× | 0.620× |
| `02_nbody` | 1140.60 | 21642.31 | 11544.29 | 10.12× | 0.533× |
| `03_matmul` | 51.57 | 2470.94 | 1403.37 | 27.21× | 0.568× |
| `04_mandelbrot` | 1357.69 | 3558.92 | 12411.88 | 9.14× | 3.49× |
| `05_quicksort` | 171.11 | 2555.45 | 1157.43 | 6.76× | 0.453× |

Windows-only pieces: thin `Io.write` + ByteBuf shim (`runtime/os_win.c`) and Win64 ABI (4 GP argument registers, extra callee-saved `rsi`/`rdi`).
