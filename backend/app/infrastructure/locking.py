"""Serialize libvirt configuration edits across threads and app workers."""
from contextlib import contextmanager
import fcntl
import os
import threading

_lock = threading.RLock()
_local = threading.local()


@contextmanager
def mutation_lock():
    with _lock:
        depth = getattr(_local, "depth", 0)
        _local.depth = depth + 1
        fd = None
        try:
            if depth == 0:
                fd = os.open(f"/tmp/kvm-orbit-mutations-{os.getuid()}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            _local.depth = depth
            if fd is not None:
                os.close(fd)
