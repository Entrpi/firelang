"""Little-endian AArch64 encoder. Only external calls and literals need relocations."""
import struct


_COND = {'eq': 0, 'ne': 1, 'hs': 2, 'lo': 3, 'hi': 8, 'ls': 9,
         'ge': 10, 'lt': 11, 'gt': 12, 'le': 13}


def _cond(name):
    if name not in _COND:
        raise ValueError(f'unknown AArch64 condition: {name!r}')
    return _COND[name]


def _uint(n, bits, field):
    if not isinstance(n, int) or not 0 <= n < 1 << bits:
        raise ValueError(f'{field} must be an unsigned {bits}-bit integer, got {n!r}')
    return n


def _reg(r):
    return _uint(r, 5, 'register')


def _regs(rd, rn, rm=0):
    return _reg(rd) | _reg(rn) << 5 | _reg(rm) << 16


def _offset(n):
    if not isinstance(n, int) or not 0 <= n <= 32760 or n % 8:
        raise ValueError(f'load/store byte offset must be a multiple of 8 in 0..32760, got {n!r}')
    return (n // 8) << 10


class Arm64:
    def __init__(self):
        self._words = []
        self._labels = {}
        self._branches = []
        self.calls: list[tuple[int, str]] = []
        self.literals: list[tuple[int, bytes]] = []

    @property
    def pc(self):
        return 4 * len(self._words)

    def word(self, u32):
        self._words.append(_uint(u32, 32, 'instruction'))

    def imm(self, rd, u64):
        _uint(u64, 64, 'constant')
        # Start with MOVN or MOVZ to minimize the number of MOVK patches.
        parts = [(u64 >> (16 * i)) & 0xffff for i in range(4)]
        fill = 0xffff if parts.count(0xffff) > parts.count(0) else 0
        op = 0x92800000 if fill else 0xd2800000
        first = next((i for i, part in enumerate(parts) if part != fill), 0)
        self.word(op | first << 21 | (parts[first] ^ fill) << 5 | _reg(rd))
        for i, part in enumerate(parts):
            if i != first and part != fill:
                self.word(0xf2800000 | i << 21 | part << 5 | rd)

    def mov(self, rd, rn):
        self.word(0xaa000000 | _regs(rd, 31, rn))  # ORR rd, xzr, rn

    def add_imm(self, rd, rn, n):
        self.word(0x91000000 | _uint(n, 12, 'ADD immediate') << 10 | _regs(rd, rn))

    def sub_imm(self, rd, rn, n):
        self.word(0xd1000000 | _uint(n, 12, 'SUB immediate') << 10 | _regs(rd, rn))

    def add(self, rd, rn, rm):
        self.word(0x8b000000 | _regs(rd, rn, rm))

    def sub(self, rd, rn, rm):
        self.word(0xcb000000 | _regs(rd, rn, rm))

    def mul(self, rd, rn, rm):
        self.word(0x9b007c00 | _regs(rd, rn, rm))  # MADD with xzr

    def udiv(self, rd, rn, rm):
        self.word(0x9ac00800 | _regs(rd, rn, rm))

    def msub(self, rd, rn, rm, ra):
        self.word(0x9b008000 | _reg(ra) << 10 | _regs(rd, rn, rm))

    def load(self, rt, rn, offset):
        self.word(0xf9400000 | _offset(offset) | _regs(rt, rn))

    def store(self, rt, rn, offset):
        self.word(0xf9000000 | _offset(offset) | _regs(rt, rn))

    def subs(self, rd, rn, rm):
        self.word(0xeb000000 | _regs(rd, rn, rm))

    def cmp(self, rn, rm):
        self.subs(31, rn, rm)  # SUBS xzr, rn, rm

    def cset(self, rd, cond):
        # CSINC rd, xzr, xzr, inverse(cond)
        self.word(0x9a800400 | (_cond(cond) ^ 1) << 12 | _regs(rd, 31, 31))

    def csel(self, rd, rn, rm, cond):
        self.word(0x9a800000 | _cond(cond) << 12 | _regs(rd, rn, rm))

    def label(self, name):
        if name in self._labels:
            raise ValueError(f'duplicate label: {name!r}')
        self._labels[name] = len(self._words)

    def _branch(self, name, op, bits=19, shift=5):
        self._branches.append((len(self._words), name, bits, shift))
        self.word(op)

    def b(self, name):
        self._branch(name, 0x14000000, 26, 0)

    def bl(self, name):
        self._branch(name, 0x94000000, 26, 0)

    def b_cond(self, cond, name):
        self._branch(name, 0x54000000 | _cond(cond))

    def cbz(self, rt, name):
        self._branch(name, 0xb4000000 | _reg(rt))

    def cbnz(self, rt, name):
        self._branch(name, 0xb5000000 | _reg(rt))

    def external(self, symbol):
        self.calls.append((self.pc, symbol))
        self.word(0x94000000)  # BL

    def literal(self, rd, data: bytes):
        if _reg(rd) == 31:
            raise ValueError('ADRP + ADD requires a destination in x0..x30')
        if not isinstance(data, bytes):
            raise TypeError('literal data must be bytes')
        self.literals.append((self.pc, data.rstrip(b'\0')))
        self.word(0x90000000 | rd)  # ADRP
        self.add_imm(rd, rd, 0)

    def ret(self):
        self.word(0xd65f03c0)

    def finish(self) -> bytes:
        words = self._words.copy()
        # Local branch displacements count words from the branch itself.
        for at, name, bits, shift in self._branches:
            if name not in self._labels:
                raise ValueError(f'undefined label: {name!r}')
            delta = self._labels[name] - at
            limit = 1 << (bits - 1)
            if not -limit <= delta < limit:
                raise ValueError(f'branch at byte {4 * at} to {name!r} out of range ({delta} words)')
            words[at] |= (delta & ((1 << bits) - 1)) << shift
        return struct.pack(f'<{len(words)}I', *words)
