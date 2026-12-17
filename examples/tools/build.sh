#!/bin/sh
# Only the bundled sources go through the trusted systems profile.
set -eu
cd "$(dirname "$0")/../.."
[ -x .fire-build/firec ] || { echo 'Run ./bootstrap/build.sh first.' >&2; exit 1; }
pkg-config --exists libcjson || { echo 'Install cJSON first (brew install cjson).' >&2; exit 1; }
out=${1:-.fire-build/tools}
mkdir -p "$out"
work=$(mktemp -d .fire-build/tools.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
sdk=$(/usr/bin/xcrun --sdk macosx --show-sdk-path)
version=$(/usr/bin/xcrun --sdk macosx --show-sdk-version)
host=$(/usr/bin/sw_vers -productVersion)
lib=$(pkg-config --variable=libdir libcjson)
/usr/bin/xcrun --sdk macosx clang -arch arm64 -c examples/tools/parallel.s -o "$work/parallel.o"
for name in fgrep ffd fdu fjq fawk fnav; do
    set -- harness/base.fire
    case "$name" in ffd|fdu|fnav) set -- "$@" examples/tools/tree.fire ;; esac
    worker=
    case "$name" in
        fdu) set -- "$@" examples/tools/du_scan.fire; worker=du_worker ;;
        fgrep) worker=grep_worker ;;
    esac
    if [ -n "$worker" ]; then
        cat "$@" "examples/tools/$worker.fire" > "$work/worker.fire"
        .fire-build/firec --system fire_worker < "$work/worker.fire" > "$work/worker.o"
    fi
    if [ "$name" = fnav ]; then
        nav=examples/tools/nav
        cat "$nav/rank.fire" "$nav/proof.fire" | .fire-build/firec --check
        set -- "$@" "$nav/rank.fire" "$nav/index.fire" "$nav/query.fire" "$nav/climb.fire"
    fi
    set -- "$@" "examples/tools/$name.fire"
    cat "$@" > "$work/source.fire"
    .fire-build/firec --system < "$work/source.fire" > "$work/tool.o"
    set -- "$work/tool.o"
    if [ -n "$worker" ]; then set -- "$@" "$work/worker.o" "$work/parallel.o"; fi
    if [ "$name" = fgrep ]; then
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -c examples/tools/search.s -o "$work/search.o"
        set -- "$@" "$work/search.o"
    fi
    /usr/bin/ld -arch arm64 -platform_version macos "${host%%.*}.0" "$version" \
        -syslibroot "$sdk" "$@" -o "$work/$name" -lSystem -dead_strip -dead_strip_dylibs \
        "$lib/libcjson.a"
    mv -f "$work/$name" "$out/$name"
done
echo "Built fgrep ffd fdu fjq fawk fnav in $out/"
