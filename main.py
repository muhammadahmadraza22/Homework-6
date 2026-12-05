import sys
from toyfs import ToyFS, FSError


def main():
    image = sys.argv[1] if len(sys.argv) > 1 else 'disk.img'
    try:
        fs = ToyFS(image)
    except (FSError, OSError) as e:
        print('error:', e)
        if input('Reformat image? (y/n): ').lower() != 'y':
            return
        fs = ToyFS()
    while True:
        try:
            line = input('fs> ').strip()
            if not line:
                continue
            parts = line.split(maxsplit=2)
            cmd = parts[0]
            if cmd == 'exit':
                break
            if cmd == 'fsstat':
                print(fs.fsstat())
            elif cmd == 'check':
                print('Consistency check:', fs.check())
            elif cmd in ('save', 'load'):
                getattr(fs, cmd)(parts[1] if len(parts)>1 else image)
            elif cmd == 'write' and len(parts)>=2:
                fs.write(parts[1], parts[2] if len(parts)==3 else '')
            elif cmd in ('mkdir', 'rm', 'ls', 'cat', 'stat') and len(parts)==2:
                if cmd == 'cat':
                    print(fs.read(parts[1]).decode('utf-8', errors='replace'))
                elif cmd == 'ls':
                    for name, size in fs.ls(parts[1]):
                        print(name, size)
                else:
                    result = getattr(fs, cmd)(parts[1])
                    if result is not None:
                        print(result)
            else:
                print('error: invalid command or arguments')
        except (FSError, OSError) as e:
            print('error:', e)
        except (EOFError, KeyboardInterrupt):
            print()
            break
    try:
        fs.save(image)
    except OSError as e:
        print('save error:', e)

if __name__ == '__main__':
    main()
