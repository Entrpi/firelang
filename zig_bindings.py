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
