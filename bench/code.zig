// Darwin arm64, Zig 0.17. Fixed offline script only, not a general agent.
const std = @import("std");
const Text = []const u8;
const Z = [*:0]const u8;
const Limit = extern struct { soft: u64, hard: u64 };
const Descriptor = extern struct { fd: c_int, kind: u32 };
extern fn tmpfile() ?*anyopaque;
extern fn fileno(*anyopaque) c_int;
extern fn fclose(*anyopaque) c_int;
extern fn getrlimit(c_int, *Limit) c_int;
extern fn setrlimit(c_int, *const Limit) c_int;
extern fn fork() c_int;
extern fn dup2(c_int, c_int) c_int;
extern fn getpid() c_int;
extern fn proc_pidinfo(c_int, c_int, u64, *anyopaque, c_int) c_int;
extern fn close(c_int) c_int;
extern fn execve(Z, [*:null]const ?Z, [*:null]const ?Z) c_int;
extern fn _exit(c_int) noreturn;
extern fn waitpid(c_int, *c_int, c_int) c_int;
extern fn pread(c_int, [*]u8, usize, i64) isize;
extern fn __error() *c_int;
extern fn write(c_int, [*]const u8, usize) isize;

const commands = [_][:0]const u8{ "./firec check examples/broken.fire", "./firec run examples/queens.fire" };
const env = [_:null]?Z{"PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"};

fn capture(command: Z, expected: c_int, buf: *[16385]u8) !Text {
    const argv = [_:null]?Z{ "/usr/bin/timeout", "-k", "2", "15", "/bin/bash", "--noprofile", "--norc", "-c", command };
    const input = tmpfile() orelse return error.TempFile;
    defer _ = fclose(input);
    const output = tmpfile() orelse return error.TempFile;
    defer _ = fclose(output);
    const in = fileno(input);
    const out = fileno(output);
    if (in < 3 or out < 3) return error.BadDescriptor;
    var limit: Limit = undefined;
    if (getrlimit(1, &limit) != 0) return error.FileLimit;
    limit.soft = @min(limit.soft, 8 * 1024 * 1024);
    limit.hard = limit.soft;
    const pid = fork();
    if (pid < 0) return error.Fork;
    if (pid == 0) {
        if (dup2(in, 0) != 0 or dup2(out, 1) != 1 or dup2(out, 2) != 2 or setrlimit(1, &limit) != 0) _exit(126);
        // PROC_PIDLISTFDS, as in harness/process.fire. Fail closed on a full snapshot.
        var fds: [10240]Descriptor = undefined;
        const n = proc_pidinfo(getpid(), 1, 0, &fds, @sizeOf(@TypeOf(fds)));
        if (n <= 0 or n >= @sizeOf(@TypeOf(fds)) or @rem(n, @sizeOf(Descriptor)) != 0) _exit(126);
        for (fds[0..@as(usize, @intCast(n)) / @sizeOf(Descriptor)]) |entry| {
            if (entry.fd >= 3 and close(entry.fd) != 0) _exit(126);
        }
        _ = execve(argv[0].?, &argv, &env);
        _exit(127);
    }
    var status: c_int = undefined;
    while (true) {
        const got = waitpid(pid, &status, 0);
        if (got == -1 and __error().* == 4) continue; // EINTR
        if (got != pid) return error.Wait;
        if (status & 127 != 127) break;
    }
    var used: usize = 0;
    while (used < buf.len) {
        const n = pread(out, buf[used..].ptr, buf.len - used, @intCast(used));
        if (n == -1 and __error().* == 4) continue;
        if (n < 0) return error.Read;
        if (n == 0) break;
        used += @intCast(n);
    }
    if (used == buf.len) return error.Truncated;
    if (status & 127 != 0) return error.Signaled;
    const code = (status >> 8) & 255;
    const text = buf[0..used];
    std.debug.print("exit={d}: {s}\n", .{ code, text });
    if (code != expected) return error.UnexpectedExit;
    return text;
}

const Args = struct { command: Text, remember: Text = "" };
const Message = struct { role: Text, content: Text };

pub fn main() !void {
    var arena = std.heap.ArenaAllocator.init(std.heap.c_allocator);
    defer arena.deinit();
    const alloc = arena.allocator();
    const user = Message{ .role = "user", .content = "Check the unsafe midpoint, then verify the N-queens counts." };
    var history: [4]Message = undefined;
    history[0] = user;
    var count: usize = 1;
    var outputs: [2][16385]u8 = undefined;
    for (0..3) |round| {
        // Reduced request schema; serialize actual history even on the final round.
        const body = try std.json.Stringify.valueAlloc(alloc, .{ .model = "offline", .messages = history[0..count], .tool = "bash" }, .{});
        std.debug.print("request bytes={d}\n", .{body.len});
        if (round == 2) break;
        const allowed = commands[round];
        const args = try std.json.Stringify.valueAlloc(alloc, Args{ .command = allowed, .remember = if (round == 1) "The unsafe midpoint failed its overflow proof. Count queens next." else "" }, .{});
        const call = try std.json.parseFromSliceLeaky(Args, alloc, args, .{});
        if (!std.mem.eql(u8, call.command, allowed)) return error.Denied;
        if (call.remember.len != 0) {
            history[0] = .{ .role = "assistant", .content = call.remember };
            history[1] = user;
            count = 2;
        }
        history[count] = .{ .role = "assistant", .content = args };
        std.debug.print("  bash [15s] {s}\n", .{call.command});
        const text = try capture(allowed.ptr, if (round == 0) 1 else 0, &outputs[round]);
        if (round == 0) {
            if (std.mem.indexOf(u8, text, "cannot prove addition fits u64") == null) return error.MissingDiagnostic;
        } else if (!std.mem.eql(u8, text, "queens(8) = 92\nqueens(4) = 2\n")) return error.WrongCounts;
        history[count + 1] = .{ .role = "tool", .content = text };
        count += 2;
    }
    const answer = history[count - 1].content;
    if (write(1, answer.ptr, answer.len) != answer.len) return error.Write;
}
