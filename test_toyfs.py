import unittest
import tempfile
from pathlib import Path
from toyfs import ToyFS, FSError

class Tests(unittest.TestCase):
    def setUp(self):
        self.fs = ToyFS()
    def tearDown(self):
        self.assertTrue(self.fs.check())
    def fail_unchanged(self, message, fn, *args):
        before = bytes(self.fs.disk)
        with self.assertRaisesRegex(FSError, message):
            fn(*args)
        self.assertEqual(before, self.fs.disk)
        self.fs.check()
    def test_boundaries(self):
        for size, blocks in [(0,0),(256,1),(257,2),(2560,10),(2561,12),(18944,75)]:
            data = b'x'*size
            self.fs.write('/x', data)
            self.assertEqual(self.fs.read('/x'), data)
            self.assertEqual(self.fs.stat('/x')['total_blocks'], blocks)
            self.fs.check()
        self.fail_unchanged('file too large', self.fs.write, '/x', b'x'*18945)
    def test_lecture(self):
        f = self.fs
        f.mkdir('/docs'); f.check()
        f.write('/docs/a.txt', b'hello'); f.check()
        f.write('/notes.txt', b'n'*600); f.check()
        self.assertEqual(f.stat('/notes.txt')['blocks'], [22,23,24])
        self.assertEqual(f.fsstat()['data_blocks_used'], 6)
        f.rm('/docs/a.txt'); f.check()
        f.write('/big.bin', b'b'*3000); f.check()
        self.assertEqual(f.stat('/big.bin')['inode'], 2)
        self.assertEqual(f.stat('/big.bin')['blocks'][0], 21)
        self.assertEqual(f.fsstat()['data_blocks_used'], 18)
    def test_errors(self):
        f = self.fs
        f.mkdir('/docs'); f.write('/docs/x', b'x')
        self.fail_unchanged('exists', f.mkdir, '/docs')
        self.fail_unchanged('not found', f.mkdir, '/missing/x')
        self.fail_unchanged('not a directory', f.write, '/docs/x/y', b'x')
        self.fail_unchanged('directory not empty', f.rm, '/docs')
        self.fail_unchanged('not found', f.read, '/nope')
    def test_full_disk(self):
        f = self.fs
        for i in range(3):
            f.write('/f'+str(i), b'x'*18944); f.check()
        self.fail_unchanged('disk full', f.write, '/extra', b'x'*18944)
        f.write('/small', b'ok'); f.check()
        self.fail_unchanged('disk full', f.write, '/small', b'x'*18944)
        f.rm('/f0'); f.write('/extra', b'x'*18944); f.check()
    def test_inodes_and_growth(self):
        f = self.fs
        for i in range(63):
            f.write('/f'+str(i), b'x'); f.check()
            if i == 8:
                self.assertEqual(f.stat('/')['total_blocks'], 2)
                self.assertEqual(f.fsstat()['data_blocks_used'], 11)
        self.fail_unchanged('no free inodes', f.write, '/extra', b'')
    def test_reuse(self):
        f = self.fs
        initial = f.fsstat()
        for i in range(20):
            f.write('/x', b'x'*3000); f.check()
            f.rm('/x'); f.check()
            self.assertEqual(f.fsstat(), initial)
    def test_persistence(self):
        f = self.fs
        f.mkdir('/docs'); f.write('/docs/x', b'abc'*1000)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'disk.img'
            f.save(p)
            g = ToyFS(p)
            self.assertEqual(f.fsstat(), g.fsstat())
            self.assertEqual(f.read('/docs/x'), g.read('/docs/x'))
            self.assertEqual(f.disk, g.disk)
            g.check()
            p.write_bytes(b'bad')
            self.fail_unchanged('invalid disk image', f.load, p)

if __name__ == '__main__':
    unittest.main(verbosity=2)
