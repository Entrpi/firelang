#!/bin/sh
# Build x64 compilers from an installed Fire compiler. Zig supplies only
# the target's startup objects, system import libraries and linker.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
d=.fire-build/x64
mkdir -p "$d/linux" "$d/windows"
case ${1:-} in
    --grid)
        cat examples/slices.fire > "$d/grid.fire"
        python3 -B bench/levenshtein.py --emit-grid >> "$d/grid.fire" ;;
    '') ;;
    *) echo 'usage: bootstrap/cross-x64.sh [--grid]' >&2; exit 2 ;;
esac
LC_ALL=C sed '/^[[:blank:]]*--/d' bootstrap/*.fire > "$d/compiler.fire"
for os in linux windows; do
    dir=$d/$os
    .fire-build/firec --$os-x64 --system < "$d/compiler.fire" > "$dir/compiler.o"
    .fire-build/firec --$os-x64 < examples/ring.fire > "$dir/ring.o"
    if [ "${1:-}" = --grid ]; then
        .fire-build/firec --$os-x64 < "$d/grid.fire" > "$dir/grid.o"
        if [ "$os" = linux ]; then platform=linux-gnu; suffix=; else platform=windows-gnu; suffix=.exe; fi
        zig cc -target "x86_64-$platform" -O3 -s -DFIRE_GRID_CPU_ONLY runtime/distances.c "$dir/grid.o" -o "$dir/grid$suffix"
    fi
    if [ "$os" = linux ]; then
        test -f "$dir/libz3.so" || { echo "missing $dir/libz3.so" >&2; exit 1; }
        zig cc -target x86_64-linux-gnu -s "$dir/ring.o" -o "$dir/ring"
        zig cc -target x86_64-linux-gnu -s "$dir/compiler.o" -L"$dir" -lz3 -o "$dir/firec"
    else
        test -f "$dir/libz3.dll" || { echo "missing $dir/libz3.dll" >&2; exit 1; }
        zig cc -target x86_64-windows-gnu -s "$dir/ring.o" -o "$dir/ring.exe"
        zig cc -target x86_64-windows-gnu -s "$dir/compiler.o" "$dir/libz3.dll" -o "$dir/firec.exe"
    fi
done
