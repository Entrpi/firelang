"""Private, create-only storage; reports are never inputs to the optimizer."""
import json
import os
import re
import secrets
import stat

from policy import ROOT, identity, source


def directory():
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    build = os.open(ROOT / '.fire-build', flags)
    try:
        st = os.fstat(build)
        if st.st_uid != os.geteuid() or st.st_mode & 0o022:
            raise ValueError('expected an owned .fire-build without shared write access')
        try:
            os.mkdir('lab', mode=0o700, dir_fd=build)
        except FileExistsError:
            pass
        fd = os.open('lab', flags, dir_fd=build)
    finally:
        os.close(build)
    st = os.fstat(fd)
    if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o700:
        os.close(fd)
        raise ValueError('expected private .fire-build/lab (mode 700)')
    return fd


def load(folder, key):
    if not re.fullmatch('[0-9a-f]{64}', key):
        raise ValueError('expected the full preview policy SHA-256 ID')
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(key + '.fire', flags, dir_fd=folder)
    with os.fdopen(fd, 'rb') as file:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or
                st.st_nlink != 1 or st.st_mode & 0o077 or st.st_size > 1024):
            raise ValueError('unsafe candidate file')
        data = file.read(1025)
    header = re.match(rb'-- Fire Code preview v1: ([1-7]{8})\n', data)
    if not header:
        raise ValueError('invalid candidate format')
    genes = tuple(map(int, header[1].decode('ascii')))
    if source(genes).encode('ascii') != data or identity(genes) != key:
        raise ValueError('candidate changed or is not a canonical Fire policy')
    return genes


def create(folder, name, text):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(name, flags, 0o600, dir_fd=folder)
    with os.fdopen(fd, 'w', encoding='ascii') as file:
        file.write(text)


def save(folder, report, winner):
    if winner is not None:
        key = identity(winner)
        try:
            create(folder, key + '.fire', source(winner))
        except FileExistsError:
            load(folder, key)  # never overwrite, repair or trust a previous copy
        report['candidate'] = key
    name = 'run-' + secrets.token_hex(8) + '.json'
    create(folder, name, json.dumps(report, indent=2) + '\n')
    print(f'Lineage: .fire-build/lab/{name}')
