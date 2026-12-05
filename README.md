# CISC 3320 – Homework 6: Toy File System

Requires Python 3; no external packages. Run from this directory:
    python3 main.py

Example commands (start without an existing disk.img):
    fsstat
    mkdir /docs
    write /docs/a.txt hello
    ls /docs
    cat /docs/a.txt
    stat /docs/a.txt
    check
    fsstat
    exit

Run `python3 main.py` again, then `cat /docs/a.txt` and `fsstat` to verify persistence. `save` and `load` accept an optional image filename; exit saves the startup image. `rm` deletes files or empty directories. `check` checks bitmap consistency and inode reachability.

Run all tests with `python3 test_toyfs.py`. The tests reproduce the lecture's allocation example, check boundary sizes, errors, disk and inode exhaustion, directory growth, reuse and persistence.

Design: a 64 KiB bytearray contains the superblock, two bitmaps, 64 packed inodes and 237 data blocks. First-fit allocation uses the lowest free number. Files use ten direct pointers and one indirect pointer block. Directory size is reported as zero, as in the lecture example. Directory blocks are retained when entries are removed. Repeated slashes and trailing slashes are ignored; relative paths and dot components are rejected. Mutating operations roll back a temporary disk snapshot on failure. A lock protects public operations. The module returns values and raises FSError; only main.py prints. No external file is used for persistent state other than the disk image.

Scope: standalone HW6 module and command interface. PyShell term-project integration is separate and requires the existing shell code.
