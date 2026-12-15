// Adapter to the pinned distance function, with the suite's u32 cells.
const std = @import("std");
const distance = @import("levenshtein.zig").levenshteinDistance(u32);
const Word = extern struct { data: [*]const u8, len: usize };
extern "c" fn malloc(bytes: usize) ?*anyopaque;

export fn distances(data: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    const pairs = count * (count - 1) / @as(usize, if (ordered == 0) 2 else 1);
    const out: [*]u64 = @ptrCast(@alignCast(malloc(pairs * @sizeOf(u64)) orelse return null));
    var arena = std.heap.ArenaAllocator.init(std.heap.page_allocator);
    defer arena.deinit();
    const alloc = arena.allocator();
    var k: usize = 0;
    for (data[0..count], 0..) |a, i| {
        const s1 = a.data[0..a.len];
        for ((if (ordered == 0) i + 1 else 0)..count) |j| {
            if (i == j) continue;
            const s2 = data[j].data[0..data[j].len];
            out[k] = distance(alloc, &s1, &s2);
            k += 1;
        }
    }
    std.debug.assert(k == pairs);
    return out;
}
