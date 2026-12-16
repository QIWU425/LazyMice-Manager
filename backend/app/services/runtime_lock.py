"""One process owns a data directory, including offline maintenance.

The file remains in place; ownership is the OS lock, never file existence.
Container bind mounts share the same lock with a maintenance container.
"""
import os
from pathlib import Path


class DataDirectoryBusy(RuntimeError):
    pass


class DataDirectoryLock:
    def __init__(self, data_dir):
        self.path = Path(data_dir).resolve() / '.service-running.lock'
        self.handle = None

    def acquire(self):
        if self.handle is not None:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open('a+b')
        try:
            if os.name == 'nt':
                import msvcrt
                if self.path.stat().st_size == 0:
                    handle.write(b'\0')
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise DataDirectoryBusy('数据目录正在被服务或维护任务使用，请先停止对应容器/进程。') from exc
        self.handle = handle
        return self

    def close(self):
        handle, self.handle = self.handle, None
        if handle is None:
            return
        try:
            if os.name == 'nt':
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *args):
        self.close()
