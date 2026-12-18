#!/bin/sh
# Build the five core Fire CLI utilities from Z3-proved checked Fire (--lib)
# plus the minimal audited C11 OS-syscall wrapper, alongside fnav, on macOS arm64
# or Linux (x64/arm64).
set -eu
cd "$(dirname "$0")/../.."
[ -x .fire-build/firec ] || { echo 'Run ./bootstrap/build.sh first.' >&2; exit 1; }
out=${1:-.fire-build/tools}
mkdir -p "$out"
work=$(mktemp -d .fire-build/tools.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

host=$(uname -sm)
case $host in
    'Darwin arm64')
        os_name=darwin
        os_sys=runtime/tools/sys_darwin.fire
        sdk=$(/usr/bin/xcrun --sdk macosx --show-sdk-path)
        version=$(/usr/bin/xcrun --sdk macosx --show-sdk-version)
        macos_ver=$(/usr/bin/sw_vers -productVersion) ;;
    'Linux x86_64'|'Linux aarch64')
        os_name=linux
        os_sys=runtime/tools/sys_linux.fire ;;
    *) echo "unsupported host for native tools build: $host" >&2; exit 1 ;;
esac

build_lib() {
    domain=$1
    sym=$2
    sig=$3
    call=$4
    {
        cat examples/tools/core/bytes.fire "examples/tools/core/$domain.fire"
        printf '\npartial def main%s :=\n  %s\n' "$sig" "$call"
    } > "$work/$sym.fire"
    .fire-build/firec --lib "$sym" < "$work/$sym.fire" > "$work/$sym.o"
}

build_c() {
    macro=$1
    obj=$2
    if [ "$os_name" = darwin ]; then
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -std=c11 -O2 -Wall -Wextra -Werror \
            "-D$macro" -c examples/tools/core/tools_os.c -o "$obj"
    else
        "${CC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror -pthread \
            "-D$macro" -c examples/tools/core/tools_os.c -o "$obj"
    fi
}

link_tool() {
    target_bin=$1
    shift
    if [ "$os_name" = darwin ]; then
        /usr/bin/ld -arch arm64 -platform_version macos "${macos_ver%%.*}.0" "$version" \
            -syslibroot "$sdk" "$@" -o "$work/$target_bin" -lSystem -dead_strip -dead_strip_dylibs
    else
        "${CC:-cc}" "$@" -o "$work/$target_bin" -pthread -Wl,-O1 -s
    fi
    mv -f "$work/$target_bin" "$out/$target_bin"
}

# fgrep
build_lib grep fire_grep_count '(buf: Bytes, pat: Bytes, endOff: u64) : u64' 'fire_grep_count(buf, pat, endOff)'
build_lib grep fire_grep_scan '(buf: Bytes, pat: Bytes, pre: Bytes, out: MutBytes, st: AtomicWords, mode: u64, endOff: u64) : u64 uses [Atomic]' 'fire_grep_scan(buf, pat, pre, out, st, mode, endOff)'
build_lib grep fire_grep_complete '(buf: Bytes, kept: u64, total: u64) : u64' 'fire_grep_complete(buf, kept, total)'
build_c FIRE_TOOL_GREP "$work/fgrep_os.o"
link_tool fgrep "$work/fgrep_os.o" "$work/fire_grep_count.o" "$work/fire_grep_scan.o" "$work/fire_grep_complete.o"

# fawk
build_lib awk fire_awk_parse '(prog: Bytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_awk_parse(prog, st)'
build_lib awk fire_awk_build_tile '(buf: Bytes, clsOut: MutBytes, st: AtomicWords, sep: u64, col: u64) : u64 uses [Atomic]' 'fire_awk_build_tile(buf, clsOut, st, sep, col)'
build_lib awk fire_awk_sum '(buf: Bytes, cls: Bytes, st: AtomicWords, sep: u64, col: u64, eof: u64) : u64 uses [Atomic]' 'fire_awk_sum(buf, cls, st, sep, col, eof)'
build_lib awk fire_awk_print '(buf: Bytes, cls: Bytes, out: MutBytes, st: AtomicWords, sep: u64, col: u64, eof: u64) : u64 uses [Atomic]' 'fire_awk_print(buf, cls, out, st, sep, col, eof)'
build_lib awk fire_awk_atomic_err '(shared: AtomicWords, code: u64) : u64 uses [Atomic]' 'fire_awk_atomic_err(shared, code)'
build_c FIRE_TOOL_AWK "$work/fawk_os.o"
link_tool fawk "$work/fawk_os.o" "$work/fire_awk_parse.o" "$work/fire_awk_build_tile.o" \
    "$work/fire_awk_sum.o" "$work/fire_awk_print.o" "$work/fire_awk_atomic_err.o"

# fjq
build_lib jq fire_jq_filter '(filt: Bytes, steps: MutWords, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_filter(filt, steps, st)'
build_lib jq fire_jq_build_prefix '(filt: Bytes, steps: Words, prefOut: MutBytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_build_prefix(filt, steps, prefOut, st)'
build_lib jq fire_jq_raw_fast '(json: Bytes, filt: Bytes, steps: Words, pref: Bytes, out: MutBytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_raw_fast(json, filt, steps, pref, out, st)'
build_lib jq fire_jq_parse '(json: Bytes, nodes: MutWords, strings: MutBytes, st: AtomicWords) : u64 uses [Atomic]' 'fire_jq_parse(json, nodes, strings, st)'
build_lib jq fire_jq_eval '(filt: Bytes, steps: Words, nodes: Words, strings: Bytes, out: MutBytes, st: AtomicWords, evalMode: u64) : u64 uses [Atomic]' 'fire_jq_eval(filt, steps, nodes, strings, out, st, evalMode)'
build_c FIRE_TOOL_JQ "$work/fjq_os.o"
link_tool fjq "$work/fjq_os.o" "$work/fire_jq_filter.o" "$work/fire_jq_build_prefix.o" \
    "$work/fire_jq_raw_fast.o" "$work/fire_jq_parse.o" "$work/fire_jq_eval.o"

# shared tree libs
build_lib tree fire_tree_trim '(path: Bytes) : u64' 'fire_tree_trim(path)'
build_lib tree fire_tree_filter '(name: Bytes, pat: Bytes, flags: u64) : u64' 'fire_tree_filter(name, pat, flags)'
build_lib tree fire_tree_atomic '(shared: AtomicWords, op: u64, arg: u64) : u64 uses [Atomic]' 'fire_tree_atomic(shared, op, arg)'
if [ "$os_name" = darwin ]; then
    build_lib tree fire_tree_darwin_fd '(buf: Bytes, wBuf: Words, pat: Bytes, pre: Bytes, out: MutBytes, subDirs: MutWords, st: AtomicWords, flags: u64) : u64 uses [Atomic]' 'fire_tree_darwin_fd(buf, wBuf, pat, pre, out, subDirs, st, flags)'
    build_lib tree fire_tree_darwin_du '(buf: Bytes, wBuf: Words, recCount: u64, subDirs: MutWords, st: AtomicWords, skipHidden: u64) : u64 uses [Atomic]' 'fire_tree_darwin_du(buf, wBuf, recCount, subDirs, st, skipHidden)'
    fd_tree_obj=$work/fire_tree_darwin_fd.o
    du_tree_obj=$work/fire_tree_darwin_du.o
else
    build_lib tree fire_tree_linux_batch '(buf: Bytes, pat: Bytes, pre: Bytes, out: MutBytes, entries: MutWords, st: AtomicWords, mode: u64, flags: u64) : u64 uses [Atomic]' 'fire_tree_linux_batch(buf, pat, pre, out, entries, st, mode, flags)'
    fd_tree_obj=$work/fire_tree_linux_batch.o
    du_tree_obj=$work/fire_tree_linux_batch.o
fi

# ffd
build_c FIRE_TOOL_FD "$work/ffd_os.o"
link_tool ffd "$work/ffd_os.o" "$work/fire_tree_trim.o" "$work/fire_tree_filter.o" \
    "$work/fire_tree_atomic.o" "$fd_tree_obj"

# fdu
build_c FIRE_TOOL_DU "$work/fdu_os.o"
link_tool fdu "$work/fdu_os.o" "$work/fire_tree_trim.o" "$work/fire_tree_filter.o" \
    "$work/fire_tree_atomic.o" "$du_tree_obj"

# fnav (preserved)
sed '/^-- Use cJSON/,$d' harness/base.fire > "$work/base.fire"
nav=examples/tools/nav
cat "$nav/rank.fire" "$nav/proof.fire" | .fire-build/firec --check
cat "$work/base.fire" "$os_sys" examples/tools/fault.fire examples/tools/tree.fire \
    "$nav/rank.fire" "$nav/index.fire" "$nav/query.fire" "$nav/climb.fire" \
    examples/tools/fnav.fire > "$work/fnav.fire"
.fire-build/firec --system < "$work/fnav.fire" > "$work/fnav.o"
if [ "$os_name" = linux ]; then
    "${CC:-cc}" -std=c11 -O3 -Wall -Wextra -Werror -pthread -c runtime/tools/linux_sys.c -o "$work/linux_sys.o"
    link_tool fnav "$work/fnav.o" "$work/linux_sys.o"
else
    link_tool fnav "$work/fnav.o"
fi

echo "Built fgrep ffd fdu fjq fawk fnav in $out/"
