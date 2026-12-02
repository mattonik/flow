"""How Flow writes a file in its state folder: whole or not at all, durably, and as UTF-8.

A writer killed outright (SIGKILL, a power cut) between its temporary file and the rename leaves that file behind.
Each write first removes such files that are over ``STALE`` old, and, by the same rule, those Flow's writers left
before they wrote through here (``LEGACY_TEMP``, and in Flow's state folder only, ``TEMPFILE_NAME``): a write takes
milliseconds, so none that old is in use. A clock that jumps forward by more than that during a write could make a
live one look old: that write then fails, and the file it would have replaced stays whole.
"""
import errno
import os
import re
import sys
import time

TEMP_PREFIX = ".flow-write-"
STALE = 3600.0  # s
# The temporary files of Flow's writers in builds from before they wrote through here, a rollback to one included.
# The reopen record's, from ec61bc3 to before acf2e87: ``<record>.<pid>.tmp``, beside a set-aside file's record.
LEGACY_TEMP = re.compile(r"session-before-automatic-recovery-.+\.json\.reopened\.[0-9]+\.tmp\Z")
# Every state writer's before 58ba118: tempfile's own name, ``tmp`` and eight of its characters
# (tempfile._RandomNameSequence). Any Python program's temporary file can have one, so it is swept only in Flow's state
# folder (``state_folder``), where nothing else writes: no other tempfile call in session/, and the shell writes its
# own files under XDG_RUNTIME_DIR. A file the user or another tool put there by such a name, an hour old, goes too.
TEMPFILE_NAME = re.compile(r"tmp[a-z0-9_]{8}\Z")
# What link(2) answers in a folder without hard links: Linux's vfat and exfat (EPERM), macOS's FAT and exFAT and
# some FUSE mounts (ENOTSUP, also known as EOPNOTSUPP), or one that allows a file no second link (EMLINK: the file
# linked is new, so has one). A name that exists is answered EEXIST before any of these.
NO_LINKS = {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK}


def state_folder():
    """Flow's state folder, as restore and spaces find it (an empty ``XDG_STATE_HOME`` is unset)."""
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local/state"),
                        "flow")


def sweep(folder, now=None):
    """Remove the temporary files writers left in ``folder`` over STALE ago, and say so on stderr; the names
    removed."""
    removed, now = [], time.time() if now is None else now
    own = os.path.realpath(folder) == os.path.realpath(state_folder())
    for name in os.listdir(folder):
        if name.startswith(TEMP_PREFIX) or LEGACY_TEMP.match(name) or (own and TEMPFILE_NAME.match(name)):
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


def replace_durably(path, data, pause=None, like=None, exclusive=False):
    """Put ``data`` (bytes) at ``path`` whole or not at all, and durably: a synced temporary file renamed into place,
    then the folder synced. ``pause``: the test-only pause point before the rename (session/pause_point.py).
    ``like``: a file whose mode and times the new one takes.

    ``exclusive``: only if nothing is at ``path``, which raises FileExistsError: the temporary file is hard-linked
    into place instead of renamed. In a folder without hard links ``path`` is created in place instead, and removed
    if its write fails; a power cut before its sync can leave it there empty."""
    import shutil, tempfile  # here, not above: flow-spaces runs after every burst of Niri events and mostly only reads
    folder = path.parent
    sweep(folder)
    with tempfile.NamedTemporaryFile("wb", dir=folder, prefix=TEMP_PREFIX, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            if like is not None:
                shutil.copystat(like, tmp.name)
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
