#!/bin/sh
# Cross-build the static musl Linux Fire CLI tools (aarch64 or x86_64)
# from Z3-proved checked Fire (--lib) + audited C11 OS-syscall wrapper.
set -eu
cd "$(dirname "$0")/../.."
[ -x .fire-build/firec ] || { echo 'Run ./bootstrap/build.sh first.' >&2; exit 1; }
command -v zig >/dev/null 2>&1 || { echo 'Install zig first (brew install zig).' >&2; exit 1; }
arch=${FIRE_LINUX_ARCH:-aarch64}
case "$arch" in
    aarch64) firec_target=--linux-arm64; default_out=.fire-build/tools-linux-arm64 ;;
    x86_64) firec_target=--linux-x64; default_out=.fire-build/tools-linux-x64 ;;
    *) echo "Unsupported FIRE_LINUX_ARCH: $arch (use aarch64 or x86_64)" >&2; exit 2 ;;
esac
out=${1:-$default_out}
mkdir -p "$out"
work=$(mktemp -d .fire-build/tools-linux.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

build_lib() {
    domain=$1
    sym=$2
    sig=$3
    call=$4
    {
        cat examples/tools/core/bytes.fire "examples/tools/core/$domain.fire"
        printf '\npartial def main%s :=\n  %s\n' "$sig" "$call"
    } > "$work/$sym.fire"
    .fire-build/firec "$firec_target" --lib "$sym" < "$work/$sym.fire" > "$work/$sym.o"
}

build_c() {
    zig cc -target "$arch-linux-musl" -std=c11 -O2 -Wall -Wextra -Werror -pthread \
        "-D$1" -c examples/tools/core/tools_os.c -o "$2"
}

link_linux() {
    target_bin=$1
    shift
    zig cc -target "$arch-linux-musl" -static -s -pthread -Wl,--gc-sections "$@" -o "$work/$target_bin"
    mv -f "$work/$target_bin" "$out/$target_bin"
}

# fgrep
build_lib grep fire_grep_count '(buf: Bytes, pat: Bytes, endOff: u64) : u64' 'fire_grep_count(buf, pat, endOff)'
build_lib grep fire_grep_scan '(buf: Bytes, pat: Bytes, pre: Bytes, out: MutBytes, st: AtomicWords, mode: u64, endOff: u64) : u64 uses [Atomic]' 'fire_grep_scan(buf, pat, pre, out, st, mode, endOff)'
build_lib grep fire_grep_complete '(buf: Bytes, kept: u64, total: u64) : u64' 'fire_grep_complete(buf, kept, total)'
build_c FIRE_TOOL_GREP "$work/fgrep_os.o"
link_linux fgrep "$work/fgrep_os.o" "$work/fire_grep_count.o" "$work/fire_grep_scan.o" "$work/fire_grep_complete.o"

# fawk
build_lib awk fire_awk_parse '(prog: Bytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_awk_parse(prog, st)'
build_lib awk fire_awk_build_tile '(buf: Bytes, clsOut: MutBytes, st: AtomicWords, sep: u64, col: u64) : u64 uses [Atomic]' 'fire_awk_build_tile(buf, clsOut, st, sep, col)'
build_lib awk fire_awk_sum '(buf: Bytes, cls: Bytes, st: AtomicWords, sep: u64, col: u64, eof: u64) : u64 uses [Atomic]' 'fire_awk_sum(buf, cls, st, sep, col, eof)'
build_lib awk fire_awk_print '(buf: Bytes, cls: Bytes, out: MutBytes, st: AtomicWords, sep: u64, col: u64, eof: u64) : u64 uses [Atomic]' 'fire_awk_print(buf, cls, out, st, sep, col, eof)'
build_lib awk fire_awk_atomic_err '(shared: AtomicWords, code: u64) : u64 uses [Atomic]' 'fire_awk_atomic_err(shared, code)'
build_c FIRE_TOOL_AWK "$work/fawk_os.o"
link_linux fawk "$work/fawk_os.o" "$work/fire_awk_parse.o" "$work/fire_awk_build_tile.o" \
    "$work/fire_awk_sum.o" "$work/fire_awk_print.o" "$work/fire_awk_atomic_err.o"

# fjq
build_lib jq fire_jq_filter '(filt: Bytes, steps: MutWords, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_filter(filt, steps, st)'
build_lib jq fire_jq_build_prefix '(filt: Bytes, steps: Words, prefOut: MutBytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_build_prefix(filt, steps, prefOut, st)'
build_lib jq fire_jq_raw_fast '(json: Bytes, filt: Bytes, steps: Words, pref: Bytes, out: MutBytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_raw_fast(json, filt, steps, pref, out, st)'
build_lib jq fire_jq_parse '(json: Bytes, nodes: MutWords, strings: MutBytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_parse(json, nodes, strings, st)'
build_lib jq fire_jq_eval '(filt: Bytes, steps: Words, nodes: Words, strings: Bytes, out: MutBytes, st: AtomicWords, evalMode: u64) : u64 uses [Atomic]' 'fire_jq_eval(filt, steps, nodes, strings, out, st, evalMode)'
build_c FIRE_TOOL_JQ "$work/fjq_os.o"
link_linux fjq "$work/fjq_os.o" "$work/fire_jq_filter.o" "$work/fire_jq_build_prefix.o" \
    "$work/fire_jq_raw_fast.o" "$work/fire_jq_parse.o" "$work/fire_jq_eval.o"

# shared tree libs (Linux getdents64)
build_lib tree fire_tree_trim '(path: Bytes) : u64' 'fire_tree_trim(path)'
build_lib tree fire_tree_filter '(name: Bytes, pat: Bytes, flags: u64) : u64' 'fire_tree_filter(name, pat, flags)'
build_lib tree fire_tree_atomic '(shared: AtomicWords, op: u64, arg: u64) : u64 uses [Atomic]' 'fire_tree_atomic(shared, op, arg)'
build_lib tree fire_tree_linux_batch '(buf: Bytes, pat: Bytes, pre: Bytes, out: MutBytes, entries: MutWords, st: AtomicWords, mode: u64, flags: u64) : u64 uses [Atomic]' 'fire_tree_linux_batch(buf, pat, pre, out, entries, st, mode, flags)'

# ffd
build_c FIRE_TOOL_FD "$work/ffd_os.o"
link_linux ffd "$work/ffd_os.o" "$work/fire_tree_trim.o" "$work/fire_tree_filter.o" \
    "$work/fire_tree_atomic.o" "$work/fire_tree_linux_batch.o"

# fdu
build_c FIRE_TOOL_DU "$work/fdu_os.o"
link_linux fdu "$work/fdu_os.o" "$work/fire_tree_trim.o" "$work/fire_tree_filter.o" \
    "$work/fire_tree_atomic.o" "$work/fire_tree_linux_batch.o"

echo "Built Linux $arch fgrep ffd fdu fjq fawk in $out/"
