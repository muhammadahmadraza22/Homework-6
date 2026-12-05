import struct
from pathlib import Path
from threading import RLock
from functools import wraps

BLOCK = 256
COUNT = 256
INODES = 64
FIRST = 19
MAX_SIZE = 74 * BLOCK
SUPER = struct.pack('<8I', BLOCK, COUNT, INODES, 1, 2, 3, FIRST, 64)

class FSError(Exception):
    pass


def locked(fn):
    @wraps(fn)
    def run(self, *args, **kwargs):
        with self.lock:
            return fn(self, *args, **kwargs)
    return run


def change(fn):
    # Keep a temporary snapshot so a failed operation cannot leak blocks.
    @wraps(fn)
    def run(self, *args, **kwargs):
        with self.lock:
            before = self.disk[:]
            try:
                return fn(self, *args, **kwargs)
            except Exception:
                self.disk[:] = before
                raise
    return run


class ToyFS:
    def __init__(self, image_path=None):
        self.lock = RLock()
        self.disk = bytearray(BLOCK * COUNT)
        self.disk[:len(SUPER)] = SUPER
        for b in range(FIRST):
            self._bit(2, b, True)
        root = self._alloc(1, 0, INODES)
        self._put(root, 2, 0, [self._block()], 0)
        if image_path is not None and Path(image_path).exists():
            self.load(image_path)

    def _bit(self, region, n, value=None):
        pos = region * BLOCK + n // 8
        mask = 1 << (n % 8)
        if value is not None:
            if value:
                self.disk[pos] |= mask
            else:
                self.disk[pos] &= ~mask
        return bool(self.disk[pos] & mask)

    def _alloc(self, region, start, end):
        for n in range(start, end):
            if not self._bit(region, n):
                self._bit(region, n, True)
                return n
        raise FSError('no free inodes' if region == 1 else 'disk full')

    def _block(self):
        b = self._alloc(2, FIRST, COUNT)
        self.disk[b*BLOCK:(b+1)*BLOCK] = bytes(BLOCK)
        return b

    def _inode(self, n):
        t, size, *p = struct.unpack_from('<BI10II', self.disk, 3*BLOCK+n*64)
        return t, size, [b for b in p[:10] if b], p[10]

    def _put(self, n, t, size, direct, indirect):
        raw = struct.pack('<BI10II', t, size, *(direct + [0]*(10-len(direct))), indirect)
        pos = 3*BLOCK+n*64
        self.disk[pos:pos+64] = raw.ljust(64, b'\0')

    def _blocks(self, n):
        _, _, direct, indirect = self._inode(n)
        if indirect:
            direct += [b for b in struct.unpack_from('<64I', self.disk, indirect*BLOCK) if b]
        return direct

    def _entries(self, n):
        if self._inode(n)[0] != 2:
            raise FSError('not a directory')
        for b in self._blocks(n):
            for pos in range(b*BLOCK, (b+1)*BLOCK, 32):
                name, child = struct.unpack_from('<28sI', self.disk, pos)
                yield pos, name.rstrip(b'\0'), child

    def _parts(self, path):
        if not path.startswith('/'):
            raise FSError('absolute path required')
        parts = [p.encode('utf-8') for p in path.split('/') if p]
        if any(len(p)>28 or b'\0' in p or p in (b'.', b'..') for p in parts):
            raise FSError('invalid name (maximum 28 bytes)')
        return parts

    def _find(self, n, name):
        for pos, entry, child in self._entries(n):
            if entry == name:
                return pos, child
        return None

    def _resolve(self, parts):
        n = 0
        for name in parts:
            found = self._find(n, name)
            if found is None:
                raise FSError('not found')
            n = found[1]
        return n

    def _parent(self, path):
        parts = self._parts(path)
        if not parts:
            raise FSError('cannot modify root')
        return self._resolve(parts[:-1]), parts[-1]

    def _add(self, parent, name, child):
        for pos, entry, _ in self._entries(parent):
            if not entry:
                break
        else:
            t, size, direct, indirect = self._inode(parent)
            if len(direct) == 10:
                raise FSError('directory full')
            b = self._block()
            direct.append(b)
            self._put(parent, t, size, direct, indirect)
            pos = b*BLOCK
        struct.pack_into('<28sI', self.disk, pos, name, child)

    def _release(self, n):
        for b in self._blocks(n):
            self._bit(2, b, False)
        indirect = self._inode(n)[3]
        if indirect:
            self._bit(2, indirect, False)

    @change
    def mkdir(self, path):
        parent, name = self._parent(path)
        if self._find(parent, name):
            raise FSError('exists')
        n = self._alloc(1, 0, INODES)
        self._put(n, 2, 0, [self._block()], 0)
        self._add(parent, name, n)

    @change
    def write(self, path, data):
        if isinstance(data, str):
            data = data.encode('utf-8')
        if len(data) > MAX_SIZE:
            raise FSError('file too large')
        parent, name = self._parent(path)
        found = self._find(parent, name)
        if found:
            n = found[1]
            if self._inode(n)[0] != 1:
                raise FSError('not a file')
            self._release(n)
        else:
            n = self._alloc(1, 0, INODES)
        blocks = []
        for offset in range(0, len(data), BLOCK):
            b = self._block()
            chunk = data[offset:offset+BLOCK]
            self.disk[b*BLOCK:b*BLOCK+len(chunk)] = chunk
            blocks.append(b)
        indirect = 0
        if len(blocks) > 10:
            indirect = self._block()
            rest = blocks[10:]
            struct.pack_into('<64I', self.disk, indirect*BLOCK, *(rest+[0]*(64-len(rest))))
        self._put(n, 1, len(data), blocks[:10], indirect)
        if not found:
            self._add(parent, name, n)

    @locked
    def read(self, path):
        n = self._resolve(self._parts(path))
        t, size, _, _ = self._inode(n)
        if t != 1:
            raise FSError('not a file')
        return b''.join(self.disk[b*BLOCK:(b+1)*BLOCK] for b in self._blocks(n))[:size]

    @change
    def rm(self, path):
        parent, name = self._parent(path)
        found = self._find(parent, name)
        if not found:
            raise FSError('not found')
        pos, n = found
        if self._inode(n)[0] == 2 and any(name for _, name, _ in self._entries(n)):
            raise FSError('directory not empty')
        self._release(n)
        self._bit(1, n, False)
        self._put(n, 0, 0, [], 0)
        self.disk[pos:pos+32] = bytes(32)

    @locked
    def ls(self, path):
        n = self._resolve(self._parts(path))
        result = []
        for _, name, child in self._entries(n):
            if name:
                t, size, _, _ = self._inode(child)
                result.append((name.decode() + ('/' if t == 2 else ''), size))
        return result

    @locked
    def stat(self, path):
        n = self._resolve(self._parts(path))
        t, size, _, indirect = self._inode(n)
        blocks = self._blocks(n)
        return dict(inode=n, type='file' if t == 1 else 'directory', size=size,
                    blocks=blocks, indirect=indirect, total_blocks=len(blocks)+bool(indirect))

    @locked
    def fsstat(self):
        used = [n for n in range(INODES) if self._bit(1, n)]
        blocks = sum(self._bit(2, b) for b in range(FIRST, COUNT))
        return dict(inodes_used=len(used), inodes_free=INODES-len(used),
                    data_blocks_used=blocks, data_blocks_free=COUNT-FIRST-blocks,
                    files=sum(self._inode(n)[0]==1 for n in used),
                    dirs=sum(self._inode(n)[0]==2 for n in used))

    @locked
    def check(self):
        expected = set(range(FIRST))
        used = {n for n in range(INODES) if self._bit(1, n)}
        if 0 not in used or self._inode(0)[0] != 2:
            raise FSError('invalid root')
        for n in used:
            t, size, _, indirect = self._inode(n)
            blocks = self._blocks(n)
            if t not in (1, 2) or (t == 1 and len(blocks) != (size+255)//256):
                raise FSError('invalid inode')
            for b in blocks + ([indirect] if indirect else []):
                if not FIRST <= b < COUNT or b in expected:
                    raise FSError('invalid or duplicate block')
                expected.add(b)
        if expected != {b for b in range(COUNT) if self._bit(2, b)}:
            raise FSError('bitmap mismatch')
        seen = {0}
        pending = [0]
        while pending:
            n = pending.pop()
            if self._inode(n)[0] == 2:
                for _, name, child in self._entries(n):
                    if name:
                        if child not in used or child in seen:
                            raise FSError('invalid directory entry')
                        seen.add(child)
                        pending.append(child)
        if seen != used:
            raise FSError('unreachable inode')
        return True

    @locked
    def save(self, image_path):
        Path(image_path).write_bytes(self.disk)

    @change
    def load(self, image_path):
        raw = Path(image_path).read_bytes()
        if len(raw) != BLOCK*COUNT or raw[:len(SUPER)] != SUPER:
            raise FSError('invalid disk image')
        self.disk[:] = raw
        self.check()
