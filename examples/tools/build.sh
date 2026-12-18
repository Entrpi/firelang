#!/bin/sh
# Only the bundled sources go through the trusted systems profile.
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
        du_bulk=runtime/tools/du_bulk_darwin.fire
        sdk=$(/usr/bin/xcrun --sdk macosx --show-sdk-path)
        version=$(/usr/bin/xcrun --sdk macosx --show-sdk-version)
        macos_ver=$(/usr/bin/sw_vers -productVersion)
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -c examples/tools/parallel.s -o "$work/parallel.o" ;;
    'Linux x86_64'|'Linux aarch64')
        os_name=linux
        os_sys=runtime/tools/sys_linux.fire
        du_bulk=runtime/tools/du_bulk_linux.fire
        "${CC:-cc}" -std=c11 -O3 -Wall -Wextra -Werror -pthread -c runtime/tools/linux_sys.c -o "$work/linux_sys.o"
        cat > "$work/parallel.c" <<'EOF'
#include <stdint.h>
extern void fire_parallel_run(uint64_t count, void *ctx, void (*worker)(void *, uint64_t));
extern void fire_worker(void *ctx, uint64_t index);
void fire_parallel(uint64_t count, void *ctx) {
    fire_parallel_run(count, ctx, fire_worker);
}
EOF
        "${CC:-cc}" -std=c11 -O3 -Wall -Wextra -Werror -pthread -c "$work/parallel.c" -o "$work/parallel.o" ;;
    *) echo "unsupported host for native tools build: $host" >&2; exit 1 ;;
esac

sed '/^-- Use cJSON/,$d' harness/base.fire > "$work/base.fire"
for name in fgrep ffd fdu fjq fawk fnav; do
    set -- "$work/base.fire" "$os_sys" examples/tools/fault.fire
    case "$name" in ffd|fdu|fnav) set -- "$@" examples/tools/tree.fire ;; esac
    worker=
    case "$name" in
        fdu) set -- "$@" "$du_bulk" examples/tools/du_scan.fire; worker=du_worker ;;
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
    if [ "$os_name" = darwin ]; then
        if [ "$name" = fgrep ]; then
            /usr/bin/xcrun --sdk macosx clang -arch arm64 -c examples/tools/search.s -o "$work/search.o"
            set -- "$@" "$work/search.o"
        fi
        /usr/bin/ld -arch arm64 -platform_version macos "${macos_ver%%.*}.0" "$version" \
            -syslibroot "$sdk" "$@" -o "$work/$name" -lSystem -dead_strip -dead_strip_dylibs
    else
        "${CC:-cc}" "$@" "$work/linux_sys.o" -o "$work/$name" -pthread -Wl,-O1 -s
    fi
    mv -f "$work/$name" "$out/$name"
done
echo "Built fgrep ffd fdu fjq fawk fnav in $out/"
