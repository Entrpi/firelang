#!/bin/sh
# Fire against Mojo (and Rust std) on x86-64 Linux, through one C driver.
# Needs mojo 1.2.0, gcc, binutils, rustc, curl and Fire's own build needs (libz3) on PATH.
# MOJO_TARGET_CPU=x86-64 builds the Mojo kernels for the baseline CPU Fire targets.
set -eu
cd "$(dirname "$0")/../.."
[ "$(uname -sm)" = "Linux x86_64" ] || { echo 'bench/mojo runs on x86-64 Linux only' >&2; exit 1; }
[ -x .fire-build/firec ] || sh bootstrap/build.sh --seed
C=.fire-build/firec
W=.fire-build/mojo
S=bench/mojo
mkdir -p $W

# The word lists of https://github.com/bddicken/languages, at the revision compare_edit.py uses.
base=https://raw.githubusercontent.com/bddicken/languages/48fce55eef1aab3d88cbc969ae0824d6fca31fcc/levenshtein
for f in levenshtein-words.txt input.txt; do
    [ -f $W/$f ] || curl -fsS --max-time 30 -o $W/$f $base/$f
done
sha256sum -c - <<SUMS
d56994d755a1c7f7e89a6a35994c58b448ea664e822fb8c81b30d7a7a34967cb  $W/levenshtein-words.txt
41052e433aec67a35420b3d2ad6d68a84d7527f3c3cd8426cc7fed9cb14efbeb  $W/input.txt
SUMS

# Integer kernels: system mode exports a symbol; it takes no contracts, so those lines are dropped.
for k in isqrt:fsqt:isqrt ilog10:flog:ilog; do
    src=${k%%:*}; rest=${k#*:}; sym=${rest%:*}; fn=${rest#*:}
    { sed -e '/^#eval/d' -e '/^  requires/d' bench/upstream_int/$src.fire
      printf '\npartial def main(x: u64) : u64 := %s(x)\n' "$fn"; } | $C --system $sym > $W/$sym.o
done
$C --system fire_adler < bench/upstream_adler/adler.fire > $W/fadler.o
cat bench/levenshtein.fire bench/pairs.fire | $C --system fire_lev > $W/flev.o
# The SIMD sweep .pairs.map emits; shim.c captures it and distances.c schedules it.
{ cat bench/grid.fire; printf '\n#eval ["kitten", "sitting", "kit"].pairs.map(edit)\n'; } | $C > $W/grid.o
objcopy --redefine-sym main=fire_grid_main $W/grid.o

mojo build --emit object ${MOJO_TARGET_CPU:+--target-cpu "$MOJO_TARGET_CPU"} $S/kernels.mojo -o $W/kernels.o
rustc --edition 2021 --crate-type lib --emit=obj -C opt-level=3 -C target-cpu=native -C panic=abort -o $W/refs.o $S/refs.rs
flags="-O3 -march=native -DFIRE_GRID_CPU_ONLY -I runtime"
gcc $flags -Dfire_distances=unused_fire_distances -c runtime/distances.c -o $W/dist.o
gcc $flags -c $S/shim.c -o $W/shim.o
gcc $flags -c $S/driver.c -o $W/driver.o
gcc -no-pie $W/driver.o $W/shim.o $W/dist.o $W/fsqt.o $W/flog.o $W/fadler.o $W/flev.o $W/grid.o \
    $W/refs.o $W/kernels.o -lm -o $W/bench
$W/bench
