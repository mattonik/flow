"""How Flow writes a file in its state folder: whole or not at all, durably, and as UTF-8.

A writer killed outright (SIGKILL, a power cut) between its temporary file and the rename leaves that file behind.
Each write first removes such files that are over ``STALE`` old: a write takes
milliseconds, so none that old is in use. A clock that jumps forward by more than that during a write could make a
live one look old: that write then fails, and the file it would have replaced stays whole.
"""
import errno
import os
import sys
import time

TEMP_PREFIX = ".flow-write-"
STALE = 3600.0  # s
# What link(2) answers in a folder without hard links: Linux's vfat and exfat (EPERM), macOS's FAT and exFAT and
# some FUSE mounts (ENOTSUP, also known as EOPNOTSUPP), or one that allows a file no second link (EMLINK: the file
# linked is new, so has one). A name that exists is answered EEXIST before any of these.
NO_LINKS = {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK}


def sweep(folder, now=None):
    """Remove the temporary files writers left in ``folder`` over STALE ago, and say so on stderr; the names
    removed."""
    removed, now = [], time.time() if now is None else now
    for name in os.listdir(folder):
        if name.startswith(TEMP_PREFIX):
            path = os.path.join(folder, name)
            try:
                if now - os.lstat(path).st_mtime <= STALE:
                    continue  # perhaps another writer's, being written
                os.unlink(path)
            except OSError:  # gone meanwhile, or a folder by that name: not this write's to fail on
                continue
            removed.append(name)
            print(f"flow: removed {path}, a temporary file left by a writer that was stopped", file=sys.stderr)
    return removed


def remove_durably(path):
    """Remove ``path`` if it is there, and sync its folder, so a power cut cannot bring it back."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        return
    directory = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def create_whole(path, data):
    """Create ``path`` holding ``data``, synced, only if nothing is there (FileExistsError if something is); removed
    again if it cannot be written whole."""
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)  # as a temporary file is made
    try:
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
    except BaseException:
        os.unlink(path)
        raise


def replace_durably(path, data, pause=None, exclusive=False):
    """Put ``data`` (bytes) at ``path`` whole or not at all, and durably: a synced temporary file renamed into place,
    then the folder synced. ``pause``: the test-only pause point before the rename (session/pause_point.py).

    ``exclusive``: only if nothing is at ``path``, which raises FileExistsError: the temporary file is hard-linked
    into place instead of renamed. In a folder without hard links ``path`` is created in place instead, and removed
    if its write fails; a power cut before its sync can leave it there empty."""
    import tempfile  # here, not above: flow-spaces runs after every burst of Niri events and mostly only reads
    folder = path.parent
    sweep(folder)
    with tempfile.NamedTemporaryFile("wb", dir=folder, prefix=TEMP_PREFIX, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            if pause and "FLOW_TEST_PAUSE" in os.environ:
                import pause_point
                pause_point.reached(pause)
            if not exclusive:
                os.replace(tmp.name, path)
            else:
                try:
                    os.link(tmp.name, path)
                except OSError as exc:
                    if exc.errno not in NO_LINKS:
                        raise
                    create_whole(path, data)  # the data again: the temporary file cannot be put in place
            directory = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(directory)  # make the rename itself durable
            finally:
                os.close(directory)
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
