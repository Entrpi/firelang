const Word = extern struct { data: [*]const u8, len: usize };

extern fn malloc(usize) ?*anyopaque;
extern fn free(*anyopaque) void;

export fn distances(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u64, false, 1, words[0..count], ordered != 0);
}

export fn distances32(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u32, false, 1, words[0..count], ordered != 0);
}

export fn tuned(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u64, true, 1, words[0..count], ordered != 0);
}

export fn tuned32(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u32, true, 1, words[0..count], ordered != 0);
}

export fn block3(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u64, true, 3, words[0..count], ordered != 0);
}

export fn block3_32(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u32, true, 3, words[0..count], ordered != 0);
}

export fn block4(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u64, true, 4, words[0..count], ordered != 0);
}

export fn block4_32(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    return pairs(u32, true, 4, words[0..count], ordered != 0);
}

export fn simd(words: [*]const Word, count: usize, ordered: usize) ?[*]u64 {
    // A batch of zero selects anti-diagonals instead of rows.
    return pairs(u16, false, 0, words[0..count], ordered != 0);
}

fn pairs(comptime Cell: type, comptime split: bool, comptime batch: usize, words: []const Word, ordered: bool) ?[*]u64 {
    const total = words.len * (words.len - 1);
    const size = if (ordered) total else total / 2;
    const raw = malloc(size * @sizeOf(u64)) orelse return null;
    const results: [*]u64 = @ptrCast(@alignCast(raw));
    var k: usize = 0;
    for (words, 0..) |a, i| {
        const start = if (ordered) 0 else i + 1;
        for (start..words.len) |j| {
            if (i == j) continue;
            results[k] = distance(Cell, split, batch, a, words[j]) orelse {
                free(raw);
                return null;
            };
            k += 1;
        }
    }
    return results;
}

fn distance(comptime Cell: type, comptime split: bool, comptime batch: usize, a: Word, b: Word) ?u64 {
    const cols = if (a.len <= b.len) a else b;
    const rows = if (a.len <= b.len) b else a;
    if (cols.len == 0) return rows.len;

    if (batch == 0) return wavefront(cols, rows);
    if (batch > 1) return blocked(Cell, batch, cols, rows);

    const width = cols.len + 1;
    const raw = malloc(2 * width * @sizeOf(Cell)) orelse return null;
    defer free(raw);
    var prev: [*]Cell = @ptrCast(@alignCast(raw));
    var curr = prev + width;
    for (0..width) |j| prev[j] = @intCast(j);
    for (rows.data[0..rows.len], 1..) |x, i| {
        curr[0] = @intCast(i);
        for (cols.data[0..cols.len], 1..) |y, j| {
            const cost: Cell = @intFromBool(x != y);
            if (split) {
                const above = prev[j];
                const diagonal = prev[j - 1] + cost;
                const best = if (diagonal <= above) diagonal else above + 1;
                const left = curr[j - 1];
                curr[j] = if (best <= left) best else left + 1;
            } else {
                curr[j] = @min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost);
            }
        }
        const tmp = prev;
        prev = curr;
        curr = tmp;
    }
    return prev[cols.len];
}

// Same three rolling diagonals and reversed row word as diagonal.fire.
fn wavefront(cols: Word, rows: Word) ?u64 {
    const m = cols.len;
    const n = rows.len;
    const width = m + 1;
    const raw = malloc(3 * width * @sizeOf(u16) + n) orelse return null;
    defer free(raw);
    var past: [*]u16 = @ptrCast(@alignCast(raw));
    var prev = past + width;
    var curr = prev + width;
    const rev: [*]u8 = @ptrCast(curr + width);
    for (0..n) |i| rev[i] = rows.data[n - 1 - i];
    past[0] = 0;
    for (2..m + n + 1) |k| {
        if (k <= n + 1) prev[0] = @intCast(k - 1);
        if (k <= m + 1) prev[k - 1] = @intCast(k - 1);
        const last = @min(k - 1, m);
        var j = @max(1, k -| n);
        while (j + 7 <= last) : (j += 8) {
            const Vec = @Vector(8, u16);
            const x: @Vector(8, u8) = cols.data[j - 1 ..][0..8].*;
            const y: @Vector(8, u8) = rev[n - (k - j) ..][0..8].*;
            const d: Vec = past[j - 1 ..][0..8].*;
            const up: Vec = prev[j..][0..8].*;
            const side: Vec = prev[j - 1 ..][0..8].*;
            const cost: Vec = @intFromBool(x != y);
            curr[j..][0..8].* = @min(d + cost, @min(up, side) + @as(Vec, @splat(1)));
        }
        while (j <= last) : (j += 1) {
            const cost: u16 = @intFromBool(cols.data[j - 1] != rev[n - (k - j)]);
            curr[j] = @min(past[j - 1] + cost, @min(prev[j], prev[j - 1]) + 1);
        }
        const old = past;
        past = prev;
        prev = curr;
        curr = old;
    }
    return prev[m];
}

fn blocked(comptime Cell: type, comptime batch: usize, cols: Word, rows: Word) ?u64 {
    const raw = malloc(cols.len * @sizeOf(Cell)) orelse return null;
    defer free(raw);
    const row: [*]Cell = @ptrCast(@alignCast(raw));
    for (0..cols.len) |j| row[j] = @intCast(j + 1);

    var first: usize = 0;
    while (first + batch <= rows.len) : (first += batch) {
        updateBlock(Cell, batch, row, cols, rows, first);
    }
    while (first < rows.len) : (first += 1) {
        updateBlock(Cell, 1, row, cols, rows, first);
    }
    return row[cols.len - 1];
}

inline fn updateBlock(comptime Cell: type, comptime width: usize, row: [*]Cell, cols: Word, rows: Word, first: usize) void {
    var left: [width]Cell = undefined;
    const chars = rows.data[first..][0..width].*;
    inline for (0..width) |r| left[r] = @intCast(first + r + 1);
    var carry: Cell = @intCast(first);
    for (cols.data[0..cols.len], 0..) |y, j| {
        var diagonal = carry;
        var above = row[j];
        carry = above;
        inline for (0..width) |r| {
            const add: Cell = @intFromBool(y != chars[r] and above >= diagonal and left[r] >= diagonal);
            above = diagonal + add;
            diagonal = left[r];
            left[r] = above;
        }
        row[j] = above;
    }
}
