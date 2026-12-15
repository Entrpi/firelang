#!/bin/sh
# Build the trusted driver with our self-hosted compiler. No prompt or model
# output is ever part of the source passed to --system.
set -eu
root=$(CDPATH='' cd "$(dirname "$0")/.." && pwd)
bin="$root/.fire-build/code"
export FIRE_CODE_BASE="$root" FIRE_CODE_TOOLS="$root/.fire-build/tools"
if [ -x "$root/bin/code" ] && [ -f "$root/SHA256SUMS" ]; then
    bin="$root/bin/code"
    export FIRE_CODE_TOOLS="$root/bin"
fi
# Sign in outside the model loop; credentials stay with Graff.
if [ "${1:-}" = login ]; then
    if [ "$#" -ne 2 ] || [ "$2" != chatgpt ]; then
        echo 'Usage: fire code login chatgpt' >&2
        exit 2
    fi
    graff=$(command -v graff || :)
    case $graff in /*) ;; *) echo 'Fire Code: put graff on PATH to sign in with ChatGPT.' >&2; exit 2 ;; esac
    case ${HOME:-} in /*) ;; *) echo 'Fire Code: ChatGPT sign-in requires an absolute HOME.' >&2; exit 2 ;; esac
    exec /bin/sh "$root/harness/graff.sh" "$graff" --login "$HOME" chatgpt
fi
if [ "${1:-}" = lab ]; then
    shift
    exec python3 -I -B "$root/harness/lab/lab.py" "$@"
fi
for source in "$root"/harness/*.fire "$root/runtime/cache.c" "$root/runtime/http.c" "$root/runtime/websocket.m" "$root/.fire-build/firec" "$0"; do
    [ "$bin" = "$root/.fire-build/code" ] || break
    if [ ! -x "$bin" ] || [ "$source" -nt "$bin" ]; then
        pkg-config --exists libcjson || { echo 'Code Mode needs cJSON (brew install cjson)' >&2; exit 1; }
        tmp=$(mktemp -d "$root/.fire-build/code.XXXXXX")
        trap 'rm -rf "$tmp"' EXIT
        trap 'exit 1' INT TERM HUP
        cat "$root"/harness/*.fire > "$tmp/code.fire"
        "$root/.fire-build/firec" --system < "$tmp/code.fire" > "$tmp/code.o"
        sdk=$(/usr/bin/xcrun --sdk macosx --show-sdk-path)
        version=$(/usr/bin/xcrun --sdk macosx --show-sdk-version)
        host=$(/usr/bin/sw_vers -productVersion)
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -std=c11 -Os -Wall -Wextra -Werror \
            -c "$root/runtime/http.c" -o "$tmp/http.o"
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -std=c11 -Os -Wall -Wextra -Werror \
            -c "$root/runtime/cache.c" -o "$tmp/cache.o"
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -fobjc-arc -fblocks -Os -Wall -Wextra -Werror \
            -c "$root/runtime/websocket.m" -o "$tmp/websocket.o"
        /usr/bin/ld -arch arm64 -platform_version macos "${host%%.*}.0" "$version" \
            -syslibroot "$sdk" "$tmp/code.o" "$tmp/http.o" "$tmp/cache.o" "$tmp/websocket.o" -o "$tmp/code" -lSystem -lcurl -framework Foundation -lobjc \
            "$(pkg-config --variable=libdir libcjson)/libcjson.a"
        mv -f "$tmp/code" "$bin"
        rm -rf "$tmp"
        trap - EXIT INT TERM HUP
        break
    fi
done
build_tools() {
    [ "$bin" = "$root/.fire-build/code" ] || return 0
    for tool in fgrep ffd fdu fjq fawk fnav; do
        file=$FIRE_CODE_TOOLS/$tool
        for src in "$root"/examples/tools/*.fire "$root"/examples/tools/*.s "$root"/examples/tools/nav/*.fire "$root"/harness/base.fire "$root"/.fire-build/firec "$root"/examples/tools/build.sh; do
            if [ ! -x "$file" ] || [ "$src" -nt "$file" ]; then
                /bin/sh "$root/examples/tools/build.sh" >&2
                return
            fi
        done
    done
}
unset FIRE_CODE_MODE FIRE_CODE_PROVIDER FIRE_CODE_HTTP FIRE_CODE_STREAM FIRE_CODE_WS
case ${1:-} in
    package)
        [ "$bin" = "$root/.fire-build/code" ] || { echo 'Package from the source checkout.' >&2; exit 2; }
        build_tools
        shift
        exec /bin/sh "$root/tools/package_code.sh" "$@" ;;
    --eval|--script) exec "$bin" "$@" ;;
    tool|climb|--local) build_tools; exec "$bin" "$@" ;;
esac
# No repository-supplied context path. The offline demo and help need no files.
unset FIRE_CONTEXT_DIR FIRE_CONTINUE FIRE_CODE_JSON FIRE_CODE_SWARM FIRE_CODE_LIMIT FIRE_CODE_TOOL_LIMIT FIRE_CODE_PREVIEW
profile=
case ${1:-} in base|normal) profile=$1; shift ;; esac
if [ "$#" -eq 1 ] && [ "$1" = --demo ]; then cd "$root"; exec "$bin" "$@"; fi
if [ "$#" -eq 1 ] && [ "$1" = --demo-tools ]; then
    cd "$root"
    build_tools
    exec "$bin" "$@"
fi
if [ "$#" -eq 1 ] && { [ "$1" = --help ] || [ "$1" = --providers ]; }; then exec "$bin" "$@"; fi
FIRE_GRAFF_BIN=$(command -v graff || :)
export FIRE_GRAFF_BIN FIRE_GRAFF_DRIVER="$root/harness/graff.sh"
if [ "${1:-}" = --models ]; then exec "$bin" "$@"; fi
# A bare --model still names a Graff route. Resolve after parsing so the
# provider and model options can appear in either order.
selected_model=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --base|--normal)
            [ -z "$profile" ] || { echo 'Fire Code: choose one profile, base or normal.' >&2; exit 2; }
            profile=${1#--}; shift ;;
        --plan|--build) export FIRE_CODE_MODE=${1#--}; shift ;;
        --json) export FIRE_CODE_JSON=1; shift; continue ;;
        --stream) export FIRE_CODE_STREAM=1; shift ;;
        --ws|--websocket) export FIRE_CODE_WS=1 FIRE_CODE_STREAM=1; shift ;;
        --preview)
            [ -z "${FIRE_CODE_PREVIEW:-}" ] && [ -n "${2:-}" ] || { echo 'Use --preview balanced, tuned or one policy ID.' >&2; exit 2; }
            if [ "$2" = balanced ]; then
                FIRE_CODE_PREVIEW=44444444
            elif [ "$2" = tuned ]; then
                # Reviewed seed-42 split: favor the diagnostic end on failed commands.
                FIRE_CODE_PREVIEW=44441174
            else
                FIRE_CODE_PREVIEW=$(python3 -I -B "$root/harness/lab/lab.py" table "$2") || exit 2
            fi
            case "$FIRE_CODE_PREVIEW" in
                [1-7][1-7][1-7][1-7][1-7][1-7][1-7][1-7]) export FIRE_CODE_PREVIEW ;;
                *) echo 'Invalid preview table.' >&2; exit 2 ;;
            esac
            shift 2 ;;
        --http2|--http1.1)
            [ -z "${FIRE_CODE_HTTP:-}" ] || { echo 'Choose one HTTP version.' >&2; exit 2; }
            export FIRE_CODE_HTTP=${1#--http}; shift ;;
        --provider|--model|--swarm|--max-model-calls|--max-run-tool-calls)
            [ -n "${2:-}" ] || { echo "Fire Code: $1 needs a value" >&2; exit 2; }
            case "$1" in
                --provider) export FIRE_CODE_PROVIDER="$2" ;;
                --model) selected_model=$2 ;;
                --swarm) export FIRE_CODE_SWARM="$2" ;;
                --max-model-calls) export FIRE_CODE_LIMIT="$2" ;;
                --max-run-tool-calls) export FIRE_CODE_TOOL_LIMIT="$2" ;;
            esac
            shift 2 ;;
        *) break ;;
    esac
done
if [ -n "${FIRE_CODE_WS:-}" ] && [ -n "${FIRE_CODE_HTTP:-}" ]; then
    echo 'Fire Code: choose --ws or an explicit HTTP version, not both.' >&2
    exit 2
fi
case ${FIRE_CODE_PROVIDER:-} in
    ''|graff)
        if [ -n "$selected_model" ]; then export FIRE_MODEL="graff/$selected_model";
        elif [ "${FIRE_CODE_PROVIDER:-}" = graff ]; then
            case ${FIRE_MODEL:-} in ''|graff/*|chatgpt-new/*) ;; *) export FIRE_MODEL="graff/$FIRE_MODEL" ;; esac
        fi ;;
    *)
        if [ -n "$selected_model" ]; then export FIRE_MODEL="$selected_model"; fi ;;
esac
case ${1:-} in --demo|--demo-tools|--local|tool|climb|package) echo 'Use local operations alone.' >&2; exit 2 ;; esac
if [ "${FIRE_CODE_JSON:-}" = 1 ] && [ "$#" != 0 ] && [ "$1" != -c ] && [ "$1" != --continue ]; then
    echo 'Fire Code: --json reads JSON lines from stdin, not prompt arguments' >&2; exit 2
fi
if [ -n "${FIRE_CODE_MODE:-}" ]; then
    [ "$profile" != base ] || { echo 'Fire Code: --plan and --build require normal.' >&2; exit 2; }
    profile=normal
fi
profile=${profile:-${FIRE_CODE_PROFILE:-normal}}
case $profile in
    normal) export FIRE_CODE_MODE=${FIRE_CODE_MODE:-build}; build_tools ;;
    base) export FIRE_CODE_MODE=base ;;
    *) echo 'Fire Code: FIRE_CODE_PROFILE must be base or normal.' >&2; exit 2 ;;
esac
export FIRE_CODE_PROFILE=$profile
case ${FIRE_MODEL:-} in
    graff/chatgpt-new/*) export FIRE_MODEL="${FIRE_MODEL#graff/}" ;;  # same continuation as before
esac
if [ "${1:-}" = -c ] || [ "${1:-}" = --continue ]; then
    shift
    # Separate Base from existing Normal sessions. Never hash credentials.
    case ${HOME:-} in /*) ;; *) echo 'Fire Code: -c requires an absolute HOME' >&2; exit 2 ;; esac
    workspace=$(pwd -P && printf .)
    # Preserve pre-provider continuation slots for implicit and Graff routes.
    key=$({
        printf '%s\0%s\0%s\0' "$workspace" "${FIRE_MODEL:-}" "${FIRE_API_URL:-}"
        if [ -n "${FIRE_CODE_PROVIDER:-}" ] && [ "$FIRE_CODE_PROVIDER" != graff ]; then
            printf '%s\0' "$FIRE_CODE_PROVIDER"
        fi
        if [ "$profile" = base ]; then printf 'profile:base\0'; fi
    } | /usr/bin/shasum -a 256)
    key=${key%% *}
    [ "${#key}" = 64 ] || exit 2
    base=$HOME/.fire-code
    for dir in "$base" "$base/$key"; do
        if [ ! -d "$dir" ]; then /bin/mkdir -m 700 "$dir"; fi
        if [ -L "$dir" ] || [ "$(/usr/bin/stat -f '%u:%Lp' "$dir")" != "$(/usr/bin/id -u):700" ]; then
            echo 'Fire Code: continuation needs private, owned directories' >&2; exit 2
        fi
    done
    case ${1:-} in ''|-p|--allow-shell) ;; *) echo 'Use -c with a live session only' >&2; exit 2 ;; esac
    export FIRE_CONTEXT_DIR="$dir" FIRE_CONTINUE=1
    exec "$bin" "$@"
fi
FIRE_CONTEXT_DIR=$(/usr/bin/mktemp -d /tmp/fire-code.XXXXXXXX)
export FIRE_CONTEXT_DIR
trap 'rm -f "$FIRE_CONTEXT_DIR/transcript.json"; rmdir "$FIRE_CONTEXT_DIR" 2>/dev/null || :' EXIT
trap 'exit 1' INT TERM HUP
"$bin" "$@"
