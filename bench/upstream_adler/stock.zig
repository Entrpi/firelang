const std = @import("std");

fn update(state: u64, p: [*]const u8, n: u64) callconv(.c) u64 {
    var hash: std.hash.Adler32 = .{ .adler = @intCast(state) };
    hash.update(p[0..n]);
    return hash.adler;
}

comptime {
    @export(&update, .{ .name = if (@import("builtin").mode == .safe) "zig_safe" else "zig_fast" });
}
