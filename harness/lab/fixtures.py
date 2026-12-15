"""Synthetic command output only. No prompts, project scans or tool execution."""
from random import Random

BUDGET = 4096
MARKER = b'\n[... Fire Code preview omitted bytes ...]\n'


def features(body, failed):
    return 4 * failed + 2 * (b'error:' in body[:BUDGET]) + (b'error:' in body[-BUDGET:])


def preview(body, blocks):
    if len(body) <= BUDGET:
        return body
    head = 512 * blocks
    tail = len(body) - BUDGET + head
    # Never split a UTF-8 code point. The marker is fixed, not evolvable.
    while head and 128 <= body[head] < 192:
        head -= 1
    while tail < len(body) and 128 <= body[tail] < 192:
        tail += 1
    return body[:head] + MARKER + body[tail:]


def cases(holdout):
    # Distinct seeds, vocabulary, record widths and offsets. The evidence is
    # known only to the scorer, not to the Fire function or its Wasm runner.
    rng = Random(997 if holdout else 13)
    filler = 'linking dependencies…\n'.encode() if holdout else b'compiling module\n'
    for i in range(40 if holdout else 64):
        size = rng.randrange(9200, 16385)
        data = bytearray((filler * (size // len(filler))).ljust(size))
        failed, early, late = bool(i & 4), bool(i & 2), bool(i & 1)
        name = b'network' if holdout else b'parser'
        header = b'target=' + name + b' stage=check'
        footer = b'FAILED: missing definition' if failed else b'passed: 12 tests'
        left, right = rng.randrange(100, 450), rng.randrange(100, 450)
        far = rng.randrange(2400, 3350)
        if failed and not (early and late):
            # A first compiler diagnostic or a late failure/traceback.
            if early:
                left = far
            else:
                right = far
        else:
            left, right = rng.randrange(1050, 1920), rng.randrange(1050, 1920)
        if early:
            header = (b'error: ' if failed else b'expected error: ') + header
        if late:
            footer = (b'error: ' if failed else b'expected error: ') + footer
        # Keep UTF-8 intact when inserting records at byte offsets.
        for offset, record in ((left, header), (size - right, footer)):
            while 128 <= data[offset] < 192:
                offset += 1
            end = offset + len(record)
            while 128 <= data[end] < 192:
                end += 1
            data[offset:end] = record.ljust(end - offset)
        yield bytes(data), failed, (header, footer)


def retained(table, dataset):
    """IDs of individual evidence strings preserved under the fixed budget."""
    found = set()
    for index, (body, failed, targets) in enumerate(dataset):
        output = preview(body, table[features(body, failed)])
        for j, target in enumerate(targets):
            if target in output:
                found.add((index, j))
    return found
