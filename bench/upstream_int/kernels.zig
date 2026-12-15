const std = @import("std");

pub const panic = std.debug.FullPanic(stop);

fn stop(_: []const u8, _: ?usize) noreturn {
    @trap();
}

export fn zlog(x: u64) u64 {
    return std.math.log10_int(x);
}

export fn zsqt(x: u64) u64 {
    return std.math.sqrt(x);
}
