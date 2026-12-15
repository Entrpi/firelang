#!/bin/sh
# Port existing Zig functions, then call the checked replacements from Zig.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
./fire port bench/ring.zig -o "$work/ring.fire"
./fire zig-lib "$work/ring.fire" -o "$work/bridge"
cat > "$work/main.zig" <<'ZIG'
const std = @import("std");
const ring = @import("bridge.zig");

pub fn main() !void {
    const next = try ring.zig_mod(7, 8);
    std.debug.print("next(7, 8) = {d}\n", .{next});
    const invalid = ring.zig_mod(8, 8) catch |err| {
        std.debug.print("next(8, 8) = {s}\n", .{@errorName(err)});
        return;
    };
    std.debug.print("unexpected result: {d}\n", .{invalid});
    return error.ExpectedRejection;
}
ZIG
zig run "$work/main.zig" "$work/bridge.o" -lc
