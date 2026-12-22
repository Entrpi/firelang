#!/bin/sh
# Offline cross-build from a bootstrapped Fire checkout with Zig on PATH.
set -eu
exec python3 -I "$(dirname "$0")/portable/package.py" "$@"
