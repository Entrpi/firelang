#!/bin/sh
# Finder entry point for the prepared Fire grid benchmark. Authentication is
# handled by getpass in the checker, never by this launcher or shell history.
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v uv >/dev/null; then
    echo 'Install uv before starting the Daytona benchmark.' >&2
    exit 1
fi
case ${1:-} in
    --help) ;;
    '')
        [ -t 0 ] || { echo 'Open Daytona.command in Terminal for hidden key entry.' >&2; exit 1; }
        echo 'Fire benchmark: private Linux and Windows x64 sandboxes, one at a time.'
        echo 'The hidden key prompt shows no characters. Paste once, then press Return.'
        echo 'Results are saved in .fire-build/x64/daytona.json after cleanup.'
        unset DAYTONA_API_KEY ;;
    *) echo 'Usage: Daytona.command [--help]' >&2; exit 2 ;;
esac
exec uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' python -I -B tools/daytona_native.py --grid "$@"
