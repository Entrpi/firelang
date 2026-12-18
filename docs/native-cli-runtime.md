# Native Pure-Fire CLI Runtime Blueprint (Wave 2)

This document is the implementation blueprint for migrating `fdu`, `ffd`, `fgrep`, `fjq`, and `fawk` to standalone pure-Fire binaries compiled directly via `fire build` on top of the thin generic C11 POSIX/Darwin shim in [runtime/os.h](../runtime/os.h) and [runtime/os.c](../runtime/os.c). No `tools_os.c`, no C `main()`, no `__getdirentries64`, and no external C libraries (such as `cJSON`) are used.

---

## 1. Architecture & Standalone Entry Point

1. **Runtime linkage ([bootstrap/link.sh](../bootstrap/link.sh))**:
   - When an object imports any `fire_os_*` (macOS `_fire_os_*`) symbol, `link.sh` compiles and links `runtime/os.c` (`-O2 -pthread` on Linux; `-O2` on macOS with `-lSystem`).
   - Because `Io`/`Dir` pair-returning ops use `FireBuffer *` (`[value, error]`, unpacked/dropped via `fire_heap_get`/`fire_heap_drop`), existing `*_fire_heap_*` detection in `link.sh` automatically links `runtime/heap.c` whenever `try` or `Buffer`/`parFor` is used. `runtime/os.c` has no link-time dependency on `heap.c` itself.
2. **Process entry & `argv` initialization (`generate.fire`, `xgenerate.fire`)**:
   - Global slot `114` tracks whether the program uses `[Cli]` (or defines `main`).
   - In `cgMain` / `xMain`, `_main(int argc, char **argv)` emits a call to `fire_os_init_args(argc, argv)` (`x0`/`x1` on ARM64, `rdi`/`rsi` on SysV x64) as the first prologue call before `#eval` items or `main()`.
   - Standalone CLIs can enter either via `#eval main()` or via a checked `def main() : u64 uses [Cli, ...] := ...` (when `main` with 0 parameters exists and no `#eval` is present, `cgMain`/`xMain` invokes `main()` and returns its `u64` result as exit code).
   - `Cli.exit(code)` lowers directly to `fire_os_exit(code)` (`fflush(NULL)` + `exit(code & 0xff)`).

---

## 2. Checked Capabilities (`bootstrap/services.fire`)

Extend `D[15]` capability bitmask (`serviceList` / `serviceAllows`):

| Bit | Capability | Scope |
|---:|---|---|
| `1`..`64` | `Console.Write`, `Disk.Read`, `Disk.Write`, `Disk.Test`, `Lock`, `Atomic`, `Files.Read` | Existing capabilities |
| `128` | `Cli` | `Cli.argc`, `Cli.arg`, `Cli.argCopy`, `Cli.exit` |
| `256` | `Io` | `Io.open`, `Io.openat`, `Io.close`, `Io.read`, `Io.pread`, `Io.write`, `Io.fstat`, `Io.lstat`, `Io.fstatat`, `Io.isatty` + pure `Io.*` constants |
| `512` | `Dir` | `Dir.opendir`, `Dir.fdopendir`, `Dir.dirfd`, `Dir.readdir`, `Dir.closedir` |

Update the ambient `#eval` mask in `bootstrap/types.fire` from `127` to `1023` (`1 + 2 + ... + 512`).

---

## 3. Reserved Error IDs (`bootstrap/errors.fire`)

Extend `errId` / `errName` directly after `Files.*` (`5..8`):

| Error ID | Fire Name | C Constant (`runtime/os.h`) | POSIX `errno` / Runtime Mapping |
|---:|---|---|---|
| `9` | `Io.Missing` | `FIRE_OS_ERR_MISSING` | `ENOENT` |
| `10` | `Io.Denied` | `FIRE_OS_ERR_DENIED` | `EACCES`, `EPERM`, `EROFS` |
| `11` | `Io.Invalid` | `FIRE_OS_ERR_INVALID` | `EINVAL`, `EBADF`, `ENAMETOOLONG`, `ENOTDIR`, `EISDIR`, `ELOOP`, `ESPIPE`, `EFAULT`, `ERANGE`, bad flags/fd/offset, embedded NUL |
| `12` | `Io.Failure` | `FIRE_OS_ERR_FAILURE` | `EIO`, `EMFILE`, `ENFILE`, `ENOSPC`, `EPIPE`, `ENOMEM`, `EEXIST`, `EAGAIN`, other `errno` |

**Payload ABI (`errPayload(call)`)**:
- **Value-returning throwing ops (`errPayload = 1`)**: return `FireBuffer *` (`length = 2, error = 0, words[0] = value, words[1] = errId`). `errUnpack` reads `words[0]`, `errDispatch` reads `words[1]`, and ownership auto-drops the pair via `fire_heap_drop`.
- **Status-only throwing ops (`errPayload = 0`)**: return `uint64_t` directly (`0` = ok, `9..12` = error ID) with **zero** heap allocation.

---

## 4. Exact Op IDs, Signatures & C Symbols

### 4.1 `Cli`, `Io`, and `Dir` Service Ops (`100..118`)

Pure `Io` constants fold at type-checking time to literal `op = 1` nodes (no runtime call):
`Io.cwd` = `18446744073709551615` (`FIRE_OS_AT_FDCWD`), `Io.stdin` = `0`, `Io.stdout` = `1`, `Io.stderr` = `2`, `Io.O_RDONLY` = `0`, `Io.O_WRONLY` = `1`, `Io.O_RDWR` = `2`, `Io.O_CREAT` = `4`, `Io.O_EXCL` = `8`, `Io.O_TRUNC` = `16`, `Io.O_APPEND` = `32`, `Io.O_DIRECTORY` = `64`, `Io.O_NOFOLLOW` = `128`, `Io.O_NONBLOCK` = `256`, `Io.O_CLOEXEC` = `512`, `Io.AT_SYMLINK_NOFOLLOW` = `1`.

| Op ID | Fire Spelling & Signature | Cap | Throws (`errCallCases`) | `errPayload` | C Symbol (`runtime/os.h`) |
|---:|---|---|---|---|---|
| `100` | `Cli.argc() : u64` | `Cli` | — | — | `fire_os_argc` |
| `101` | `Cli.arg(i: u64) : ByteBuf` (req `i < Cli.argc()`) | `Cli` | — | — | `fire_os_arg_copy` (`extra`: `x1 = 0`) |
| `102` | `Cli.argCopy(i: u64, dst: ByteBuf) : ByteBuf` (req `i < Cli.argc()`) | `Cli` | — | — | `fire_os_arg_copy` |
| `103` | `Cli.exit(code: u64) : u64` | `Cli` | — | — | `fire_os_exit` |
| `104` | `Io.open(path: Bytes, flags: u64, mode: u64) : u64` | `Io` | `Missing, Denied, Invalid, Failure` | `1` | `fire_os_open` |
| `105` | `Io.openat(dirfd: u64, path: Bytes, flags: u64, mode: u64) : u64` | `Io` | `Missing, Denied, Invalid, Failure` | `1` | `fire_os_openat` |
| `106` | `Io.close(fd: u64) : u64` | `Io` | `Invalid, Failure` | `0` | `fire_os_close` |
| `107` | `Io.read(fd: u64, dst: MutBytes) : u64` | `Io` | `Denied, Invalid, Failure` | `1` | `fire_os_read` |
| `108` | `Io.pread(fd: u64, dst: MutBytes, off: u64) : u64` | `Io` | `Denied, Invalid, Failure` | `1` | `fire_os_pread` |
| `109` | `Io.write(fd: u64, src: Bytes) : u64` | `Io` | `Denied, Invalid, Failure` | `1` | `fire_os_write` |
| `110` | `Io.fstat(fd: u64, out: MutStat) : u64` | `Io` | `Invalid, Failure` | `0` | `fire_os_fstat` |
| `111` | `Io.lstat(path: Bytes, out: MutStat) : u64` | `Io` | `Missing, Denied, Invalid, Failure` | `0` | `fire_os_lstat` |
| `112` | `Io.fstatat(dirfd: u64, path: Bytes, out: MutStat, flags: u64) : u64` | `Io` | `Missing, Denied, Invalid, Failure` | `0` | `fire_os_fstatat` |
| `113` | `Io.isatty(fd: u64) : u64` | `Io` | — | — | `fire_os_isatty` |
| `114` | `Dir.opendir(path: Bytes) : u64` | `Dir` | `Missing, Denied, Invalid, Failure` | `1` | `fire_os_opendir` |
| `115` | `Dir.fdopendir(fd: u64) : u64` | `Dir` | `Invalid, Failure` | `1` | `fire_os_fdopendir` |
| `116` | `Dir.dirfd(dir: u64) : u64` | `Dir` | `Invalid` | `1` | `fire_os_dirfd` |
| `117` | `Dir.readdir(dir: u64, name: MutByteBuf) : u64` (`0`=EOF, `1+d_type`=entry) | `Dir` | `Invalid, Failure` | `1` | `fire_os_readdir` |
| `118` | `Dir.closedir(dir: u64) : u64` | `Dir` | `Invalid, Failure` | `0` | `fire_os_closedir` |

### 4.2 Owned `ByteBuf`, `MutByteBuf`, and Stack-Local `Stat` Types (`12..14`, Ops `85..99`)

New type IDs (`bootstrap/parse.fire` `pType()`):
- **`12`: `ByteBuf`** — owned affine heap buffer (`FireByteBuf *`: `{ uint8_t *data; uint64_t len; uint64_t cap; uint64_t error; }`).
  - Note: leading `(data, len)` at `+0`/`+8` matches `FireBytes` / `FireMutBytes` (`bootstrap/slice.fire`).
- **`13`: `MutByteBuf`** — exclusive mutable borrow (`mutBuf(b)`) usable only as a call argument (never stored in `let`, forbidden from aliasing via `ownCheckNoMutDup` and `ownBorrow` loan tracking).
- **`14`: `Stat`** — 8-word (64-byte) stack-local `FireStat` (`dev, ino, mode, nlink, size, blocks, mtime_sec, kind`) initialized via `statNew()` (`op = 98`) and mutated in-place via `mutStat(st)` in `Io.fstat`/`lstat`/`fstatat`, with **zero heap allocation** and pure word field accessors (`op = 99`, `E[8] = 0..7`: `statDev`, `statIno`, `statMode`, `statNlink`, `statSize`, `statBlocks`, `statMtime`, `statKind`).

`ByteBuf` operations (`bootstrap/heap.fire`, `bootstrap/ownership.fire`, `bootstrap/heapcode.fire`):

| Op ID | Spelling & Signature | Semantics / Ownership | C Symbol / Codegen |
|---:|---|---|---|
| `85` | `byteBuf(n: u64) : ByteBuf` | Allocates zeroed `n`-byte buffer (`n <= 2^44`) | `fire_os_buf_alloc` |
| `86` | `byteBufLen(b: ByteBuf) : u64` | Shared borrow; returns active byte length | `fire_os_buf_len` |
| `87` | `byteBufCap(b: ByteBuf) : u64` | Shared borrow; returns allocated capacity | `fire_os_buf_cap` |
| `88` | `byteBufGet(b: ByteBuf, i: u64) : u64` | Shared borrow; requires `i < byteBufLen(b)` | `fire_os_buf_get` |
| `89` | `byteBufSet(b: ByteBuf, i: u64, v: u64) : ByteBuf` | Moves `b`, returns `b`; requires `i < byteBufLen(b)` | `fire_os_buf_set` |
| `90` | `byteBufGrow(b: ByteBuf, n: u64) : ByteBuf` | Moves `b`; ensures `len >= n` (zero-fills new bytes) | `fire_os_buf_grow` |
| `91` | `byteBufTrunc(b: ByteBuf, n: u64) : ByteBuf` | Moves `b`; requires `n <= byteBufLen(b)`, keeps `cap` | `fire_os_buf_trunc` |
| `92` | `byteBufCopy(dst: ByteBuf, dOff: u64, src: Bytes, sOff: u64, n: u64) : ByteBuf` | Moves `dst`, borrows `src`; requires in-bounds spans | `fire_os_buf_copy` |
| `93` | `byteBufDrop(b: ByteBuf) : u64` | Consumes `b`; emitted automatically at scope exit (`E[10]=1`/`P[6]=0`) | `fire_os_buf_free` |
| `94` | `byteBufSlice(b: ByteBuf, lo: u64, hi: u64) : Bytes` | Shared borrow of `b`; requires `lo <= hi <= byteBufLen(b)` | Stack `{ data + lo, hi - lo }` |
| `95` | `byteBufMut(b: ByteBuf, lo: u64, hi: u64) : MutBytes` | Exclusive mutable borrow; requires `lo <= hi <= byteBufLen(b)` | Stack `{ data + lo, hi - lo }` |
| `96` | `mutBuf(b: ByteBuf) : MutByteBuf` | Exclusive mutable borrow (`FireByteBuf *`) for `Dir.readdir` | Passes `b` pointer |
| `97` | `parForBytes(owner: Buffer, src: Bytes, count: u64, worker) : Buffer` | `parFor` variant sharing immutable `Bytes` slice (`src`) across workers | `fire_heap_for_bytes` |

**`ownership.fire` integration**:
- Extend `ownParams`, `ownLet`, `ownExpr`, `cgHasOwner`, and `cgHeapDropParams` so `ty = 12` (`ByteBuf`) obeys the exact same affine move/loan/branch-merge/auto-drop rules as `ty = 4` (`Buffer`):
  - Reading (`byteBufLen`, `byteBufCap`, `byteBufGet`), slicing (`byteBufSlice`), or borrowing (`parForBytes`) increments the shared loan count for the duration of the call/let, preventing `byteBufSet`, `byteBufGrow`, `byteBufTrunc`, `byteBufCopy`, `byteBufMut`, `mutBuf`, or `drop` (including realloc invalidation of active `Bytes` slices!).
  - Exclusive borrows `byteBufMut(b, ...)` and `mutBuf(b)` decrement/restore on call return and reject duplicate mutable borrows of the same `b` (`ownCheckNoMutDup`), preventing aliasing in calls like `f(byteBufMut(b, ...), byteBufSlice(b, ...))`.
  - Total functions (`def`) may take and return `ByteBuf`; `partial def` may create/use/drop local `ByteBuf`s? Wait: keep consistency with `Buffer` (`partial def` uses `Buffer` only via `try` or total helper, OR allow local `ByteBuf` inside `partial def`? Better: keep the existing rule — recursive CLI loops run in total/bounded helpers or `partial def` takes `ByteBuf` ONLY if `ownership.fire` relaxes `cell(105)` for `ByteBuf`, or wait: `tree.fire` / `awk.fire` / `jq.fire` / `grep.fire` use `partial def` tail loops extensively! Allowing `ByteBuf` parameters/locals in `partial def` — while keeping `P[6]` auto-drop on return and forbidding returning `View`/`Bytes` — lets tail-recursive `partial def` scanners own `ByteBuf`s directly without artificial wrappers!).

### 4.3 `parFor` Compatibility (`bootstrap/atomics.fire`)

1. **Capabilities inside `parFor` workers**:
   - Update `atomWorker` (`atomics.fire:40`) and `atomFor` (`atomics.fire:58`) so a `(u64, Atomics) -> u64` worker may declare any subset of `[Atomic, Files.Read, Io, Dir]` (mask `m` with `m & ~(32 | 64 | 256 | 512) == 0`), and verify the caller holds every capability bit used by the worker.
   - Workers can allocate/grow/slice/auto-drop local `ByteBuf`s, open/pread/write/fstatat/close files, and walk subtrees with `Dir.*` while coordinating work-stealing queues, error slots, and accumulators through `Atomics`.
   - `atomRangeFunction` already checks `m` and falls back to `fire_heap_for` when `ByteBuf` or `Io`/`Dir` calls appear in the worker body.
2. **Parallel read-only buffer scanning (`parForBytes`, op `97`)**:
   - For workloads where input is already in a `ByteBuf` (e.g., stdin pipes or pre-loaded files in `fgrep`/`fawk`/`fjq`), `parForBytes(owner: Buffer, src: Bytes, count: u64, worker)` lends `src` as a shared read-only `Bytes` loan across all `parFor` worker threads (`worker(i: u64, st: Atomics, src: Bytes) : u64`) and joins before returning `owner` and releasing the loan on `src`.
   - For seekable regular files, `Io.pread(fd, byteBufMut(localBuf, ...), offset)` lets standard 3-arg `parFor` workers read disjoint file chunks concurrently with `fd` passed via `Atomics`.

---

## 5. Z3 SMT Modeling (Fast Proofs Without Bit-Blasting Stalls)

Large pure-Fire CLI tools (`fjq`, `fawk`, `fgrep`, `ffd`, `fdu`) perform hundreds of sequential `ByteBuf` mutations (`set`/`copy`/`grow`/`read`/`readdir`) inside loops and branches. Modeling `ByteBuf` contents as `(Array (_ BitVec 64) (_ BitVec 64))` inside a datatype `(Heap ...)` forces Z3 into array extensionality + bit-blasting stalls (and disables `proof.fire`'s fast BV tactic via `cell(106)`).

Instead, model `ByteBuf` using the same lightweight uninterpreted sort pattern that makes `slice.fire` (`Words`/`Bytes`) fast:

1. **Prelude (`smByteBufPrelude`, emitted when global `113 != 0`)**:
   ```smt2
   (declare-sort ByteBuf 0)
   (declare-fun bblen (ByteBuf) (_ BitVec 64))
   (declare-fun bbcap (ByteBuf) (_ BitVec 64))
   (declare-fun bbget (ByteBuf (_ BitVec 64)) (_ BitVec 64))
   ```
   For each `ByteBuf` parameter or `let` binding `b`:
   ```smt2
   (assert (bvule (bblen b) (_ bv17592186044416 64)))
   (assert (bvule (bblen b) (bbcap b)))
   ```
   This `2^44` cap (`17592186044416`) guarantees `lo + n` / `len + extra` additions for bounded offsets never wrap in 64-bit BV arithmetic.

2. **Exact Length Semantics Without Array `store` Chains**:
   - `byteBuf(n)` (`85`): check `bvule n 2^44`; bind fresh symbol `r: ByteBuf` with `(assert (= (bblen r) n)) (assert (= (bbcap r) n))`.
   - `byteBufLen(b)` (`86`): `(bblen b)`.
   - `byteBufCap(b)` (`87`): `(bbcap b)`.
   - `byteBufGet(b, i)` (`88`): check `(bvult i (bblen b))`; term `(bvand (bbget b i) (_ bv255 64))`.
   - `byteBufSet(b, i, v)` (`89`): check `(bvult i (bblen b))`; fresh `ioN: ByteBuf` with `(assert (= (bblen ioN) (bblen b)))` (contents opaque — avoids `(store ...)` explosion).
   - `byteBufGrow(b, n)` (`90`): check `(bvule n 2^44)`; fresh `ioN: ByteBuf` with `(assert (= (bblen ioN) (ite (bvugt n (bblen b)) n (bblen b)))) (assert (bvule (bblen ioN) (bbcap ioN)))`.
   - `byteBufTrunc(b, n)` (`91`): check `(bvule n (bblen b))`; fresh `ioN: ByteBuf` with `(assert (= (bblen ioN) n)) (assert (= (bbcap ioN) (bbcap b)))`.
   - `byteBufCopy(dst, dOff, src, sOff, n)` (`92`): check `(and (bvule dOff (bblen dst)) (bvule n (bvsub (bblen dst) dOff)) (bvule sOff (wlen src)) (bvule n (bvsub (wlen src) sOff)))`; fresh `ioN: ByteBuf` with `(assert (= (bblen ioN) (bblen dst)))`.
   - `byteBufSlice(b, lo, hi)` (`94`) & `byteBufMut(b, lo, hi)` (`95`): check `(and (bvule lo hi) (bvule hi (bblen b)))`; term `s: Words` with `(assert (= (wlen s) (bvsub hi lo)))` and `(assert (bvule (wlen s) (_ bv17592186044416 64)))`.
   - **Bounds-preserving I/O post-facts** (`servicePrelude` / `smCheckCall`):
     - `Io.read(fd, dst)` / `Io.pread(fd, dst, off)`: `(assert (bvule ioN (wlen dst)))` so downstream `byteBufSlice(buf, 0, n)` proves `n <= len(buf)` automatically.
     - `Io.write(fd, src)`: `(assert (bvule ioN (wlen src)))` so `left - written` never underflows.
     - `Dir.readdir(d, mutBuf(name))`: updates `name` to a fresh opaque `ByteBuf` symbol with `(assert (bvule (bblen nameNew) (_ bv17592186044416 64)))`, and `(=> (distinct ioN (_ bv0 64)) (bvugt (bblen nameNew) (_ bv0 64)))`.
   - Keep `cell(106)` (Heap datatype) `0` unless `Buffer` or `try` pairs are used, and never introduce quantifiers (`forall`) or `(Array ...)` theories for `ByteBuf`. Note: `smQuery` (`proof.fire:147`) uses the fast BV tactic `(using-params smt :bv.solver 2)` whenever `cell(106) == 0 && cell(108) == 0`; `ByteBuf` without quantifiers also works cleanly with `smQuery` fallback (`check-sat`) in `< 5 ms` per query.

---

## 6. Estimated `bootstrap/*.fire` Size Impact (< 512 KiB)

Compiler source limit (`bootstrap/core.fire:134`): `524,288` bytes (`512 KiB`) after `LC_ALL=C sed '/^[[:blank:]]*--/d' bootstrap/*.fire`.

- **Current baseline (pre-cleanup)**: `431,947` stripped bytes (`475,937` raw).
- **Post-Wave 1 cleanup** (`compiler-clean` removing ~69 KiB of benchmark-specific matchers from `bootstrap/neon_bytes.fire`): `~363,000` stripped bytes (`~161 KiB` headroom).
- **Wave 2a additions**:
  - `bootstrap/services.fire`: `Cli`/`Io`/`Dir` capability bits, op IDs `100..118`, arities, SMT bounds, symbols: `~2,800 B`
  - `bootstrap/errors.fire`: `Io.*` IDs `9..12`, `errCallCases`, `errPayload`: `~700 B`
  - `bootstrap/parse.fire` + `bootstrap/types.fire`: types `12..14`, `#eval` mask `1023`, `main` entry support: `~700 B`
  - `bootstrap/heap.fire` + `bootstrap/slice.fire` (or `bytebuf.fire`): `ByteBuf`/`Stat` ops `85..99`, `parForBytes`, Z3 `ByteBuf` sort/axioms: `~4,200 B`
  - `bootstrap/ownership.fire`: affine tracking & auto-drop for `ByteBuf`, non-aliasing for `MutByteBuf`/`MutStat`: `~900 B`
  - `bootstrap/atomics.fire`: `[Atomic, Io, Dir]` in `atomWorker`/`atomFor`, `parForBytes`: `~600 B`
  - `bootstrap/heapcode.fire` + `frame.fire` + `generate.fire` + `xgenerate.fire`: `fire_os_*` calls, `Stat` 64-byte stack slot, inline slice structs, `_main` `fire_os_init_args`: `~3,800 B`
  - `bootstrap/proof.fire` + `proofcache.fire`: prelude hook + node tags: `~600 B`
  - **Subtotal Wave 2a**: `~14,300 B` (`~14.0 KiB`) -> total `~377,300 B` (`~147 KiB` / `28%` below `524,288 B`).
- **Optional Phase 2b generic SIMD**: `~7,500 B` -> total `~384,800 B` (`~139 KiB` below `524,288 B`). Even against the pre-cleanup baseline (`431,947 B`), `~453,700 B` stays well under `524,288 B`.

---

## 7. Optional Phase 2b: Generic Checked SIMD Byte-Search & Classify Ops

Per `AGENTS.md`, `bootstrap/` must **never** contain app-specific AST matchers (no JSON string-run matchers, CSV tile validators, or fixed-width digit summers). Instead, Phase 2b adds **4 general-purpose checked `Bytes` intrinsics** (ops `120..123`) usable by any Fire program, alongside the 4 existing generic kernels (`byteFind`, `byteFind2`, `byteCopy`, `byteEqual`):

| Op ID | Intrinsic Signature | Semantics | Lowering (ARM64 NEON / x86-64 SSE2) |
|---:|---|---|---|
| `120` | `byteSpan(b: Bytes, start: u64, stop: u64, loMask: u64, hiMask: u64) : u64` | First `i` in `[start, min(stop, byteLen(b)))` where byte `c >= 128` or bit `c` of `(hiMask:loMask)` is `0` (returns `min(stop, byteLen(b))` if all match). | **NEON**: 16-byte `vqtbl1q_u8` nibble-LUT (or 4-register `tbl`) testing `(1 << (c & 7))` against `lut[c >> 3]` + `tst`/`shrn`; **SSE2**: 16B `pcmpgtb` (`>= 128`) + nibble lookup / mask-LUT, scalar tail. |
| `121` | `byteFindAny(b: Bytes, start: u64, stop: u64, loMask: u64, hiMask: u64, matchNonAscii: bool) : u64` | Inverse of `byteSpan`: first `i` where `(c >= 128 && matchNonAscii)` or bit `c` of `(hiMask:loMask)` is `1`. | Same generic nibble-LUT bitmap kernel (flipped bit test): accelerates JSON delimiter scanning (`"`, `\`, `<32`), AWK field splitting, and `fgrep` delimiter search without hardcoding any tool grammar. |
| `122` | `byteCount(b: Bytes, start: u64, stop: u64, ch: u64) : u64` | Count occurrences of byte `ch & 0xff` in `b[start..min(stop, byteLen(b)))`. | **NEON**: 64B loop `cmeq.16b` + negative accumulate + `addv` every 255 iterations; **SSE2**: `pcmpeqb` + `pmovmskb` + `popcnt` (or bit-count). |
| `123` | `byteFindCase(b: Bytes, start: u64, stop: u64, ch: u64) : u64` | First `i` matching `ch` ASCII case-insensitively (`(b[i] | 32) == (ch | 32)` for `A..Z`/`a..z`, exact otherwise). | **NEON**: `orr v, #32` + `cmeq` when `ch` is ASCII letter, else `byteFind`; **SSE2**: `por` + `pcmpeqb`. |

**Z3 Proof Modeling for Phase 2b Ops**:
- Pure BV64 range facts only (no `forall` quantifiers):
  - `let lim := min(stop, wlen(b))` (or `ite(bvult(stop, wlen(b)), stop, wlen(b))`).
  - `byteSpan` / `byteFindAny` / `byteFindCase`: `(and (bvule start res) (bvule res lim))` (when `start <= lim`, else `res = stop`).
  - `byteCount`: `(bvule res (bvsub lim start))` (when `start <= lim`, else `res = 0`).
- These four simple bounds keep Z3 proofs instant while eliminating downstream slice-bounds checks (`byteBufSlice(buf, start, hit)`).
