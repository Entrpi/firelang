#!/bin/sh
# Link only the runtimes imported by a native .o. Heap maps don't need Metal.
set -eu
kind=$1
obj=$2
out=$3
prepared=${4-}
# /bin/sh on Apple Silicon already knows the architecture. Use uname on
# other shells and on Intel where HOSTTYPE may be i386 even in 64-bit mode.
# shellcheck disable=SC3028
case ${OSTYPE-}:${HOSTTYPE-} in
    darwin*:arm64) host='Darwin arm64' ;;
    *) host=$(uname -sm) ;;
esac
profile=${FIRE_PROFILE:-dev}
root=$(CDPATH='' cd "${0%/*}/.." && pwd)
if [ "${host%% *}" = Linux ]; then
    tool_work=
    case $kind in
        compiler) set -- -lz3 ;;
        program)
            set --
            imports=$(nm -u "$obj")
            case $imports in *fire_tools_*)
                if [ -f "$root/THIRD_PARTY_NOTICES.txt" ]; then
                    tool_lib=$root/runtime/tools.a
                    if [ ! -f "$tool_lib" ] || [ -L "$tool_lib" ]; then
                        echo 'Fire tool runtime missing or linked. Reinstall the Linux kit.' >&2
                        exit 1
                    fi
                else
                    tool_work=$(mktemp -d "$(dirname "$obj")/fire-tools.XXXXXXXX")
                    trap 'if [ -n "$tool_work" ]; then rm -rf "$tool_work"; fi' EXIT
                    trap 'exit 1' INT TERM HUP
                    /bin/sh "$root/bootstrap/tools-runtime.sh" "$root" "$tool_work" "$imports"
                    tool_lib=$tool_work/tools.a
                fi
                set -- "$@" "$tool_lib" ;;
            esac
            case $imports in *__gmp*) set -- "$@" -lgmp ;; esac
            case $imports in *fire_disk_*) set -- "$@" -O2 "${0%/*}/../runtime/disk.c" ;; esac
            case $imports in *fire_heap_*) set -- "$@" -O3 "${0%/*}/../runtime/heap.c" ;; esac
            case $imports in *fire_os_*) set -- "$@" -std=c11 -O2 "${0%/*}/../runtime/os.c" ;; esac
            case $imports in *fire_f64_*) set -- "$@" -std=c11 -O2 "${0%/*}/../runtime/float.c" -lm ;; esac
            case $imports in *fire_distances*) set -- "$@" -O3 -DFIRE_GRID_CPU_ONLY "${0%/*}/../runtime/distances.c" ;; esac
            case $imports in *fire_heap_*|*fire_disk_*|*fire_os_*|*fire_tools_*) set -- "$@" -pthread ;; esac
            case $profile in
                release|fast) set -- "$@" -Wl,-O1 -s ;;
                small) set -- "$@" -Wl,--gc-sections -Wl,-O1 -s ;;
            esac ;;
        *) echo 'tune and evolve require Apple Silicon' >&2; exit 1 ;;
    esac
    status=0
    "${CC:-cc}" "$obj" -o "$out" "$@" || status=$?
    exit "$status"
fi
arch=${host#* }
os=$(/usr/sbin/sysctl -n kern.osproductversion)
minimum=${MACOSX_DEPLOYMENT_TARGET:-${os%%.*}.0}
set -- -arch "$arch" "$obj" -o "$out"
if [ "$prepared" != --prepared ]; then
    link_tools=/usr/bin
    cache=
    if [ "$kind" != compiler ] && [ -r "$root/bootstrap/build-cache.sh" ]; then
        # shellcheck source=bootstrap/build-cache.sh
        . "$root/bootstrap/build-cache.sh"
        cache_setup
    fi
fi
if [ "$kind" != compiler ]; then imports=$("$link_tools/nm" -uj "$obj"); fi
if [ "$kind" = program ]; then
    case $profile in
        fast|release) set -- "$@" -dead_strip -no_exported_symbols ;;
        small) set -- "$@" -dead_strip -no_exported_symbols -no_function_starts -no_data_in_code_info ;;
    esac
    # With no imports the loader only needs the libSystem install name.
    # Leave all symbol binding (including stdio) to the selected SDK.
    stub=$root/bootstrap/console.tbd
    if [ -z "$imports" ] && [ -f "$stub" ]; then
        exec "$link_tools/ld" "$@" -platform_version macos "$minimum" "$os" "$stub" -x
    fi
fi
sdk=$(/usr/bin/xcrun --sdk macosx --show-sdk-path)
version=$(/usr/bin/xcrun --sdk macosx --show-sdk-version)
set -- "$@" -platform_version macos "$minimum" "$version" -syslibroot "$sdk" -lSystem -dead_strip_dylibs
if [ "$kind" = compiler ]; then
    set -- "$@" "-L$(pkg-config --variable=libdir z3)" -lz3
fi
if [ "$kind" = program ] || [ "$kind" = tune ] || [ "$kind" = evolve ]; then
    case "$imports" in *__gmp*)
        # External libraries resolved by pkg-config aren't in build receipts.
        if [ "$prepared" = --prepared ]; then : > "$work/external"; fi
        set -- "$@" "-L$(pkg-config --variable=libdir gmp)" -lgmp ;;
    esac
    case "$imports" in *_fire_tools_*)
        if [ "$kind" != program ] || [ "$arch" != arm64 ]; then
            echo 'tool evaluations require an Apple Silicon program' >&2
            exit 1
        fi
        # Runtime sources change independently of the compiler. Never reuse
        # a program receipt without tracking those sources.
        if [ "$prepared" = --prepared ]; then : > "$work/external"; fi
        if [ -f "$root/THIRD_PARTY_NOTICES.txt" ]; then
            tool_work=$root/runtime
            if [ ! -f "$tool_work/tools.a" ] || [ -L "$tool_work/tools.a" ]; then
                echo 'Fire tool runtime missing or linked. Reinstall the macOS arm64 kit.' >&2
                exit 1
            fi
        else
            tool_work=$(mktemp -d "$(dirname "$obj")/fire-tools.XXXXXXXX")
            /bin/sh "$root/bootstrap/tools-runtime.sh" "$root" "$tool_work" "$imports"
        fi
        set -- "$@" "$tool_work/tools.a" ;;
    esac
    heap=no; maps=no; disk=no; os=no; flt=no
    case $imports in *_fire_disk_*) disk=yes ;; esac
    case $imports in *_fire_heap_*) heap=yes ;; esac
    case $imports in *_fire_os_*) os=yes ;; esac
    case $imports in *_fire_f64_*) flt=yes ;; esac
    case $imports in *_fire_parallel*|*_fire_distances*) maps=yes ;; esac
    if [ "$maps" = no ]; then
        if [ "$kind" != program ]; then echo "firec $kind requires a checked map" >&2; exit 1; fi
        if [ "$heap" = no ] && [ "$disk" = no ] && [ "$os" = no ] && [ "$flt" = no ]; then exec "$link_tools/ld" "$@"; fi
    fi
    if [ -n "$cache" ]; then
        hashes=$(cache_hashes) && runtime_key=$(cache_key "$arch" "$hashes") || cache=
    fi
    bridge=$(mktemp -d "${TMPDIR:-/tmp}/fire-map.XXXXXX")
    pids=; fresh=
    trap 'for pid in $pids; do kill "$pid" 2>/dev/null || :; done; wait; rm -rf "$bridge"' EXIT
    trap 'exit 1' INT TERM HUP
    runtime_object() {
        part=$1; shift
        if [ -n "$cache" ] && cache_restore_object "$part"; then return; fi
        /usr/bin/xcrun clang -arch "$arch" "$@" -o "$bridge/$part.o" &
        pids="$pids $!"
        fresh="$fresh $part"
    }
    if [ "$disk" = yes ]; then
        runtime_object disk -O2 -c "$root/runtime/disk.c"
        set -- "$@" "$bridge/disk.o"
    fi
    if [ "$heap" = yes ]; then
        runtime_object heap -O3 -c "$root/runtime/heap.c"
        set -- "$@" "$bridge/heap.o"
    fi
    if [ "$os" = yes ]; then
        runtime_object os -std=c11 -O2 -c "$root/runtime/os.c"
        set -- "$@" "$bridge/os.o"
    fi
    if [ "$flt" = yes ]; then
        runtime_object float -std=c11 -O2 -c "$root/runtime/float.c"
        set -- "$@" "$bridge/float.o"
    fi
    if [ "$maps" = yes ] && [ "$arch" = x86_64 ]; then
        runtime_object pairs -O3 -DFIRE_GRID_CPU_ONLY -c "$root/runtime/distances.c"
        set -- "$@" "$bridge/pairs.o"
    elif [ "$maps" = yes ]; then
        runtime_object resources -O2 -fobjc-arc -c "$root/runtime/metal.m"
        case "$imports" in *_fire_parallel*)
            runtime_object map -O2 -fobjc-arc -c "$root/runtime/parallel.m"
            set -- "$@" "$bridge/map.o" ;;
        esac
        case "$imports" in *_fire_distances*)
            runtime_object metal -O2 -fobjc-arc -c "$root/bench/levenshtein.m"
            runtime_object pairs -O3 -c "$root/runtime/distances.c"
            set -- "$@" "$bridge/metal.o" "$bridge/pairs.o" ;;
        esac
        set -- "$@" -framework Foundation -framework Metal -lobjc
    fi
    failed=0
    for pid in $pids; do wait "$pid" || failed=1; done
    pids=
    [ "$failed" = 0 ] || exit 1
    if [ -n "$cache" ]; then
        for part in $fresh; do cache_save_object "$part" || :; done
    fi
    if [ "$maps" = no ] || [ "$arch" = x86_64 ]; then "$link_tools/ld" "$@"; exit 0; fi
    "$link_tools/ld" "$@" "$bridge/resources.o"
    if [ "$kind" != program ]; then
        xcrun clang -O2 -arch arm64 -fobjc-arc -DFIRE_TUNED -c "$root/runtime/metal.m" -o "$bridge/profile.o"
        xcrun clang -O2 -arch arm64 -fobjc-arc -c "$root/runtime/tune.m" -o "$bridge/tune.o"
        python3 -I -B "$root/bootstrap/tune.py" "$kind" "$bridge" "$out" "$obj" "$@" "$bridge/profile.o" "$bridge/tune.o"
    fi
else
    exec "$link_tools/ld" "$@"
fi
