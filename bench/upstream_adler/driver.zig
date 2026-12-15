const std = @import("std");

extern fn fire_adler(u64, [*]const u8, u64) u64;
extern fn zig_fast(u64, [*]const u8, u64) u64;
extern fn zig_safe(u64, [*]const u8, u64) u64;
extern fn rust_adler(u64, [*]const u8, u64) u64;
extern fn adler32(c_ulong, [*]const u8, c_uint) c_ulong; // zlib

const Update = *const fn (u64, [*]const u8, u64) callconv(.c) u64;
const chunk = 64 * 1024;

fn select(id: u8) !Update {
    return switch (id) {
        'f' => &fire_adler,
        'z' => &zig_fast,
        's' => &zig_safe,
        'r' => &rust_adler,
        else => error.UnknownImplementation,
    };
}

noinline fn stream(update: Update, data: []const u8) u64 {
    var state: u64 = 1;
    var i: usize = 0;
    while (i < data.len) : (i += chunk) {
        state = update(state, data.ptr + i, chunk);
    }
    return state;
}

fn check(data: []const u8) !void {
    for ([_]usize{ 0, 1, 2, 3, 4, 5, 7, 8, 15, 16, 17, 31, 32, 33, 5551, 5552, 5553, 65535, 65536, 65537 }) |n| {
        for ([_]u64{ 1, 0xfff0fff0 }) |initial| {
            const expected = adler32(initial, data.ptr, @intCast(n));
            for ("fzsr") |id| {
                const got = (try select(id))(initial, data.ptr, n);
                if (got != expected) {
                    std.debug.print("{c} len={d} got={x} expected={x}\n", .{ id, n, got, expected });
                    return error.ChecksumMismatch;
                }
            }
        }
    }
}

pub fn main(init: std.process.Init) !void {
    const args = try init.minimal.args.toSlice(init.arena.allocator());
    if (args.len != 3) return error.ExpectedSizeAndSchedule;
    const mib = try std.fmt.parseUnsigned(usize, args[1], 10);
    if (mib == 0 or mib > 128) return error.InvalidSize;
    const data = try std.heap.page_allocator.alloc(u8, mib << 20);
    defer std.heap.page_allocator.free(data);

    @memset(data[0..65537], 255);
    try check(data);
    var prng = std.Random.DefaultPrng.init(0);
    prng.seed(0);
    prng.random().bytes(data);
    try check(data);
    const expected = adler32(1, data.ptr, @intCast(data.len));

    var buffer: [4096]u8 = undefined;
    var writer = std.Io.File.stdout().writer(init.io, &buffer);
    const stdout = &writer.interface;
    for (args[2]) |id| {
        const update = try select(id);
        const start = std.Io.Clock.awake.now(init.io).nanoseconds;
        const got = stream(update, data);
        std.mem.doNotOptimizeAway(got);
        const elapsed = std.Io.Clock.awake.now(init.io).nanoseconds - start;
        if (got != expected) return error.ChecksumMismatch;
        try stdout.print("{c} {d} {d}\n", .{ id, got, elapsed });
    }
    try stdout.flush();
}
