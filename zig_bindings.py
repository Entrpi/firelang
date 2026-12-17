"""Zig bindings for Fire's checked C ABI."""

from syntax import Def


_ABI_TYPES = ("u64", "bool")


def exportable(d) -> bool:
    return (isinstance(d, Def) and not d.partial and d.ty in _ABI_TYPES
            and all(ty in _ABI_TYPES for _, ty in d.params))


def bindings(declarations) -> str:
    functions = [d for d in declarations if exportable(d)]
    public = {d.name for d in functions}

    # Zig rejects shadowing even for quoted identifiers. A dot cannot occur
    # in a Fire name, so use it to disambiguate helpers and parameters.
    def private(name):
        return f'@"fire.{name}"' if name in public else name

    result_type = private("FireResult")
    abi = private("abi")
    result = private("result")
    reserved = public | {result_type, abi, result}

    # Keep externs in their own namespace: both foo and fire_foo can be public.
    lines = [
        f"const {result_type} = extern struct {{ value: u64, ok: u64 }};",
        "",
        f"const {abi} = struct {{",
    ]
    for d in functions:
        types = ", ".join(["u64"] * len(d.params))
        lines.append(f"    extern fn fire_{d.name}({types}) {result_type};")
    lines.append("};")

    for d in functions:
        params, args = [], []
        for name, ty in d.params:
            arg = f'@"arg.{name}"' if name in reserved else f'@"{name}"'
            params.append(f"{arg}: {ty}")
            args.append(f"@intFromBool({arg})" if ty == "bool" else arg)
        value = f"{result}.value" + (" != 0" if d.ty == "bool" else "")
        lines.extend([
            "",
            f'pub fn @"{d.name}"({", ".join(params)}) error{{PreconditionFailed}}!{d.ty} {{',
            f"    const {result} = {abi}.fire_{d.name}({', '.join(args)});",
            f"    if ({result}.ok != 1) return error.PreconditionFailed;",
            f"    return {value};",
            "}",
        ])
    return "\n".join(lines) + "\n"


def uses_slices(declarations) -> bool:
    return any(isinstance(d, Def) and any(ty in ("Words", "MutWords") for _, ty in d.params)
               for d in declarations)


def slice_bindings(d: Def, symbol: str) -> str:
    """Emit Zig bindings for a checked `firec --lib` entry using Words / MutWords / FireResult."""
    lines = [
        "pub const Words = extern struct {",
        "    ptr: ?[*]const u32,",
        "    len: usize,",
        "",
        "    pub inline fn fromSlice(s: []const u32) Words {",
        "        return .{ .ptr = s.ptr, .len = s.len };",
        "    }",
        "",
        "    pub inline fn fromF32(s: []const f32) Words {",
        "        return .{ .ptr = @ptrCast(s.ptr), .len = s.len };",
        "    }",
        "};",
        "",
        "pub const MutWords = extern struct {",
        "    ptr: ?[*]u32,",
        "    len: usize,",
        "",
        "    pub inline fn fromSlice(s: []u32) MutWords {",
        "        return .{ .ptr = s.ptr, .len = s.len };",
        "    }",
        "};",
        "",
        "pub const FireResult = extern struct { value: u64, ok: u64 };",
        "",
    ]
    c_params = []
    for name, ty in d.params:
        c_ty = "*const Words" if ty == "Words" else "*MutWords" if ty == "MutWords" else "u64"
        c_params.append(f'@"{name}": {c_ty}')
    lines.append(f'extern fn @"{symbol}"({", ".join(c_params)}) callconv(.c) FireResult;')

    raw_params, raw_args = [], []
    safe_params, call_args = [], []
    raw_c_tys = []
    for name, ty in d.params:
        quoted = f'@"{name}"'
        if ty == "Words":
            raw_params.append(f'{quoted}: ?*const Words')
            raw_args.append(quoted)
            safe_params.append(f'{quoted}: Words')
            call_args.append(f'&{quoted}')
            raw_c_tys.append('?*const Words')
        elif ty == "MutWords":
            raw_params.append(f'{quoted}: ?*MutWords')
            raw_args.append(quoted)
            safe_params.append(f'{quoted}: MutWords')
            call_args.append(f'&@"{name}.mut"')
            raw_c_tys.append('?*MutWords')
        else:
            raw_params.append(f'{quoted}: {ty}')
            arg_expr = f'@intFromBool({quoted})' if ty == "bool" else quoted
            raw_args.append(arg_expr)
            safe_params.append(f'{quoted}: {ty}')
            call_args.append(arg_expr)
            raw_c_tys.append('u64')

    ret = "res.value != 0" if d.ty == "bool" else "res.value"
    lines.extend([
        "",
        f'pub fn callRaw({", ".join(raw_params)}) FireResult {{',
        f'    const raw_fn: *const fn ({", ".join(raw_c_tys)}) callconv(.c) FireResult = @ptrCast(&@"{symbol}");',
        f'    return raw_fn({", ".join(raw_args)});',
        "}",
        "",
        f'pub fn call({", ".join(safe_params)}) error{{InvalidInput}}!{d.ty} {{',
        *[
            f'    var @"{n}.mut" = @"{n}";'
            for n, t in d.params if t == "MutWords"
        ],
        f'    const res = @"{symbol}"({", ".join(call_args)});',
        "    if (res.ok != 1) return error.InvalidInput;",
        f"    return {ret};",
        "}",
    ])
    return "\n".join(lines) + "\n"
