"""Write relocatable arm64 Mach-O objects directly from Fire's machine code."""

from struct import pack


N_SECT, N_EXT = 0x0E, 0x01
ARM64_RELOC_BRANCH26, ARM64_RELOC_PAGE21, ARM64_RELOC_PAGEOFF12 = 2, 3, 4


def object_file(text: bytes, exports: dict[str, int], calls: list[tuple[int, str]],
                literals: list[tuple[int, bytes]]) -> bytes:
    """Offsets are bytes in text. Names use C spelling; literals omit the NUL.

    Internal branches are final. Calls mark BL placeholders and literals mark
    ADRP/ADD pairs, both with zero immediates for the linker to fill in.
    """
    if len(text) % 4:
        raise ValueError("arm64 text must contain whole instructions")

    def check_offset(offset: int) -> None:
        if offset % 4 or not 0 <= offset < len(text):
            raise ValueError(f"invalid arm64 instruction offset: {offset}")

    symbols = bytearray()
    names = bytearray(b"\0")

    def symbol(name: str, kind: int, section: int, address: int) -> int:
        if not name or "\0" in name:
            raise ValueError(f"invalid symbol name: {name!r}")
        index = len(symbols) // 16  # nlist_64
        symbols.extend(pack("<IBBHQ", len(names), kind, section, 0, address))
        names.extend(name.encode() + b"\0")
        return index

    # LC_DYSYMTAB requires local, externally defined, then undefined symbols.
    if text and 0 not in exports.values():
        symbol("ltmp0", N_SECT, 1, 0)
    pool = bytearray()
    strings = {}
    for _, data in literals:
        if data not in strings:
            strings[data] = symbol(f"l_str{len(strings)}", N_SECT, 2, len(text) + len(pool))
            pool.extend(data)
            pool.append(0)
    nlocal = len(symbols) // 16
    external = {}
    for name, offset in sorted(exports.items()):
        check_offset(offset)
        external[name] = symbol("_" + name, N_SECT | N_EXT, 1, offset)
    imports = {name for _, name in calls} - exports.keys()
    for name in sorted(imports):
        external[name] = symbol("_" + name, N_EXT, 0, 0)
    names.extend(bytes(-len(names) % 8))

    relocations = {}

    def relocate(offset: int, index: int, kind: int) -> None:
        check_offset(offset)
        if offset in relocations or index >= 1 << 24:
            raise ValueError(f"invalid relocation at offset {offset}")
        # r_extern selects a symbol index even for local strings; length 2 = 4 bytes.
        pcrel = kind != ARM64_RELOC_PAGEOFF12
        relocations[offset] = index | (pcrel << 24) | (2 << 25) | (1 << 27) | (kind << 28)

    for offset, name in calls:
        relocate(offset, external[name], ARM64_RELOC_BRANCH26)
    for offset, data in literals:
        relocate(offset, strings[data], ARM64_RELOC_PAGE21)
        relocate(offset + 4, strings[data], ARM64_RELOC_PAGEOFF12)
    relocs = b"".join(pack("<iI", pos, relocations[pos]) for pos in sorted(relocations, reverse=True))

    # One anonymous segment, followed by aligned relocations, nlists and names.
    nsects = 2 if pool else 1
    segsize = 72 + 80 * nsects
    cmdsize = segsize + 24 + 24 + 80
    textoff = 32 + cmdsize
    size = len(text) + len(pool)
    padding = bytes(-size % 8)
    reloff = textoff + size + len(padding)
    symoff = reloff + len(relocs)
    stroff = symoff + len(symbols)

    # MH_OBJECT, deliberately without MH_SUBSECTIONS_VIA_SYMBOLS: the linker
    # must preserve distances between functions reached by internal branches.
    header = pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 1, 4, cmdsize, 0, 0)
    commands = pack("<II16s4Q4I", 0x19, segsize, b"", 0, size, textoff, size, 7, 7, nsects, 0)
    commands += pack("<16s16sQQ5I12x", b"__text", b"__TEXT", 0, len(text), textoff, 2,
                     reloff if relocs else 0, len(relocations), 0x80000400)
    if pool:
        commands += pack("<16s16sQQ5I12x", b"__const", b"__TEXT", len(text), len(pool),
                         textoff + len(text), 0, 0, 0, 0)
    commands += pack("<6I", 0x32, 24, 1, 11 << 16, 0, 0)  # LC_BUILD_VERSION: macOS 11
    commands += pack("<6I", 0x02, 24, symoff, len(symbols) // 16, stroff, len(names))
    commands += pack("<8I48x", 0x0B, 80, 0, nlocal, nlocal, len(exports),
                     nlocal + len(exports), len(imports))
    return b"".join((header, commands, text, pool, padding, relocs, symbols, names))
