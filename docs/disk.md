# Native word storage

`runtime/disk.c` stores one unsigned 64-bit word per slot (0 through 255).
With `FIRE_DISK_DIR` **unset**, the process starts with empty, private memory
storage. To use real files, set `FIRE_DISK_DIR` to an existing, trusted,
private directory. Even an empty or invalid setting selects real I/O: errors
never fall back to memory. The environment is consulted on each operation;
do not mutate it concurrently with runtime calls.

## Using the service from Fire

```fire
def save(v: u64) : u64 uses [Disk.Write, Lock]
  throws [Disk.Full, Disk.Interrupted, Disk.Failure] :=
  with lock(0) do try Disk.save(0, v)

#eval try save(42) catch Disk.Full then 1 catch Disk.Interrupted then 2 catch Disk.Failure then 3
#eval Disk.read(0)
```

`Disk.read(slot)` requires `Disk.Read`; `Disk.save(slot, value)` requires `Disk.Write` and returns zero on success. `Disk.fault(point)` requires `Disk.Test` and arms the next save. The compiler checks transitive effects and treats separate I/O calls as independent unknown values, even with identical arguments. A helper that handles an error can return a different value from this example; a caller cannot silently discard a possible error. See [checked errors](language.md#checked-errors-and-scoped-cleanup).

Run `env -u FIRE_DISK_DIR ./fire run examples/crash_recovery.fire` on macOS or Linux. `simulate(10000) = 0` means all trials passed. The example checks the actual in-memory backend against a [Fire model](../examples/crash_recovery.fire) whose theorems cover arbitrary old, new and torn words. The example deliberately writes slot 0; never run the fault campaign against persistent data.

## Native ABI

All arguments and return values are C `uint64_t`.

- `fire_disk_save(slot, value)` returns `0` on success, `1` (`Disk.Full`)
  for `ENOSPC` or `EDQUOT`, `2` (`Disk.Interrupted`) for `EINTR` or a
  simulated crash, and `3` (`Disk.Failure`) for other errors, including an
  invalid slot or a write making no progress. **An error does not imply a
  rollback.** A real save can fail after rename; read back before retrying
  a non-idempotent update.
- `fire_disk_read(slot)` returns the word or zero for an absent slot. There
  is no distinction between absent and saved zero. Invalid slots, a missing
  directory, malformed files and other read errors terminate the process
  instead of masquerading as empty state.
- `fire_disk_lock(slot)` and `fire_disk_unlock(slot)` return zero. Reads and
  saves take the same recursive, per-slot process mutex. An outer scope can
  safely enclose a read/modify/save or another scope on the same slot. Balance
  each lock on the same thread and acquire distinct slots in a consistent
  order to avoid deadlock. Bad slots or mutex errors are fatal. These locks
  do **not** protect a sequence of operations from other processes.
- `fire_disk_fault(point)` returns zero. It replaces the process-wide arm
  for the next save (including an invalid save); reads do not consume it.
  Use `0` to disarm. Unknown points and nonzero faults with a real backend
  are fatal, even if the backend changes between arming and saving. For
  deterministic tests avoid competing saves while a fault is armed.

## Deterministic recovery cases

Start with saved `old`, arm one point and attempt to save `new`. The next
read has the following result if no other writer intervenes. For an initially
missing slot, `old` means zero.

| Point | Cut or injected error | Save code | Read |
| --- | --- | --- | --- |
| 0 | No fault | 0 | new |
| 1 | Empty temp, before first byte | 2 | old |
| 2–8 | After exactly `point - 1` bytes | 2 | old |
| 9 | All eight bytes written, before file sync | 2 | old |
| 10 | File synced, before close | 2 | old |
| 11 | Closed, before rename | 2 | old |
| 12 | Renamed, directory not synced; rename lost | 2 | old |
| 13 | Renamed, directory not synced; rename persisted early | 2 | new |
| 14 | Directory synced, before success reaches the caller | 2 | new |
| 15 | `ENOSPC` on the write following four bytes | 1 | old |
| 16 | `EIO` at file sync | 3 | old |
| 17 | `EIO` at directory sync, rename persisted early | 3 | new |
| 18 | First write returns zero bytes | 3 | old |

A recovery check can enumerate 1–14 and require `Disk.Interrupted` and
`read == (point <= 12 ? old : new)`, then perform another unarmed save.
Use values that differ at every byte to detect a torn word. Cases 15–18 are
I/O errors, not power cuts. The memory writer accepts **one byte at a time**
through the real write loop. Unsynced file bytes and the synced temp live
only during a save. Rename changes the visible word; directory sync makes
that binding durable. A simulated crash discards volatile state and recovers
the durable binding before returning. This tests a single-slot model, not
physical media, multi-slot transactions or arbitrary kernel failures.

## File protocol and limits

On macOS and Linux, real saves open the directory, serialize cooperating
writers with a directory `flock`, create `.fire-N.tmp` exclusively (mode
`0600`, subject to umask), write eight little-endian bytes including any
short-write retries, `fsync` the file, close it, atomically rename it to
`fire-N.word`, `fsync` the directory and close the directory. `N` is the
validated decimal slot. Reads open only the published file. The directory
and slot opens do not follow final symlinks. Do not share the directory
with untrusted writers; the path and its parents are trusted configuration.

A pre-rename failure attempts to remove the temp. If cleanup itself fails or
the process dies, the next save to that slot reclaims a leftover regular
temp under the writer lock. The two names are reserved for each slot; keep
unrelated data out of them. This requires a local filesystem supporting
advisory locks, atomic same-directory rename and directory `fsync`. The
protocol requests POSIX sync, not stronger hardware power-loss guarantees.

Run the native checks independently of the compiler:

```sh
cc -std=c11 -O2 -Wall -Wextra -Werror -pthread runtime/disk.c bench/check_disk.c -o /tmp/check_disk
/tmp/check_disk
```
