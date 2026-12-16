#!/bin/sh
# Offline packaging; Windows builders can invoke the same Python entry point.
set -eu
exec python3 -I "$(dirname "$0")/portable/package.py" "$@"
