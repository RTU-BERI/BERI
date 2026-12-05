"""One local polling process per token, including direct ``python -m bot``.

A kernel lock is held by the actual poller, not by its launcher. It is released on
process death without trusting or killing persisted PIDs. Never unlink lock files:
replacing a locked inode would allow two independent owners.
"""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path


class PollingAlreadyRunning(RuntimeError):
    pass


@contextmanager
def polling_lock(token, *, directory=None):
    root = Path(directory) if directory is not None else Path.home() / '.local/share/beri-demo/polling-locks'
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root / (hashlib.sha256(token.encode('utf-8')).hexdigest() + '.lock')
    flags = os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(path, flags, 0o600)
    locked = False
    try:
        if os.name == 'nt':
            import msvcrt
            # msvcrt locks a byte range from the current file position.
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b'\0')
            os.lseek(descriptor, 0, os.SEEK_SET)
            try:
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            except OSError:
                raise PollingAlreadyRunning('polling_already_running') from None
        else:
            import fcntl
            os.fchmod(descriptor, 0o600)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise PollingAlreadyRunning('polling_already_running') from None
        locked = True
        yield
    finally:
        try:
            if locked:
                if os.name == 'nt':
                    import msvcrt
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)
