#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

tmp=$(mktemp -d "$PWD/bench/.ring.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export TMPDIR="$tmp" ZIG_LOCAL_CACHE_DIR="$tmp/local" ZIG_GLOBAL_CACHE_DIR="$tmp/global"

# Match Clang's deployment target to Zig's native macOS target.
if [ "$(uname -s)" = Darwin ]; then
    export MACOSX_DEPLOYMENT_TARGET="$(sw_vers -productVersion)"
fi
case $(uname -m) in
    arm64|aarch64) cpu=-mcpu=native ;;
    *)             cpu=-march=native ;;
esac

./fire emit-c examples/ring.fire > "$tmp/fire.c"
# Measure the trusted inner step, not the checked foreign-call wrapper.
# The driver starts from i=0, n>0; each implementation preserves i<n.
printf '\nuint64_t bench_next(uint64_t i, uint64_t n) { return local_next(i, n); }\n' >> "$tmp/fire.c"
# Match frame-pointer policy: each timed step is a function call.
clang -std=c11 -O3 "$cpu" -fomit-frame-pointer -fno-lto -c "$tmp/fire.c" -o "$tmp/fire.o"
# Zig 0.17 spells ReleaseFast "-O fast".
zig build-obj bench/ring.zig -O fast -target native -mcpu native -fomit-frame-pointer -fno-lto -femit-bin="$tmp/zig.o"

size=${1:-1009}
set -- "$tmp/fire.o" "$tmp/zig.o"
# The direct backend emits ARM64 Mach-O objects.
if [ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ]; then
    ./bootstrap/build.sh
    zig build-obj bench/stride.zig -O fast -target native -mcpu native -fomit-frame-pointer -fno-lto -femit-bin="$tmp/stride-zig.o"
    python3 -B bench/native_ring.py "$tmp/native.o" "$tmp/self.o" "$tmp/stride.o" "$tmp/stride-zig.o"
    set -- "$@" -DHAVE_FIRE_NATIVE "$tmp/native.o" "$tmp/self.o" "$tmp/stride.o" "$tmp/stride-zig.o"
fi
clang -std=c11 -O3 "$cpu" -fno-lto bench/driver.c "$@" -o "$tmp/ring"

"$tmp/ring" "$size"
