"""Flow's state writers make each new file durable: its contents synced before the rename, and the folder synced
after it, so a power cut cannot bring back the file from before a write that had finished. The rollback copy of a
version-1 pin file is made the same way, and is durable before the original is converted. A temporary file that a
writer killed outright left is removed by a later write once it is an hour old, and only then."""

import errno
import io
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "session"))
import groups
import pin_store
import restore
import state_files

SESSION = Path(__file__).resolve().parents[1] / "session"

WRITES = {
    "groups.json": lambda path: groups.write(path, [{"id": "g", "label": "Kept", "members": ["a", "b"]}]),
    "spaces.json": lambda path: pin_store.write(path, [{"id": "p", "app_id": "a", "label": "A"}], {}, 2),
    "session.json": lambda path: restore.write_snapshot(path, {"version": 1, "session": None, "windows": [],
                                                              "groups": []}),
    "session.json.current": lambda path: restore.mark_current(path.with_name("session.json")),
}


LEGACY = [{"id": "p", "app_id": "a", "label": "A", "window_id": 7}]  # a version-1 file: a bare list of pins


class DurableWriteTest(unittest.TestCase):
    def record(self, write, target, before):
        """Run ``write`` with ``target`` holding ``before``; every fsync and rename it made, in order.

        A synced descriptor is known by its device and inode, and a file by its size too: a rename keeps the inode,
        so the file synced before it is the one now in place only if both match, with all its bytes written."""
        if before is not None:
            target.write_text(json.dumps(before))
        seen, fsync, replace, link = [], os.fsync, os.replace, os.link
        self.temporary = []

        def synced(fd):
            info = os.fstat(fd)
            folder_synced = stat.S_ISDIR(info.st_mode)
            seen.append(("folder" if folder_synced else "file", info.st_dev, info.st_ino,
                         None if folder_synced else info.st_size))
            return fsync(fd)

        def renamed(source, destination):
            seen.append(("rename", Path(destination).name))
            self.temporary.append(Path(source).name)
            return replace(source, destination)

        def linked(source, destination):
            seen.append(("rename", Path(destination).name))  # put in place, as a rename does
            self.temporary.append(Path(source).name)
            return link(source, destination)

        with patch("os.fsync", synced), patch("os.replace", renamed), patch("os.link", linked):
            write(target)
        return seen

    @staticmethod
    def identity(path, folder=False):
        info = os.stat(path)
        return ("folder" if folder else "file", info.st_dev, info.st_ino, None if folder else info.st_size)

    def folder(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def test_each_writer_syncs_its_file_then_renames_then_syncs_the_folder(self):
        for name in WRITES:
            with self.subTest(name=name):
                target = self.folder() / name
                seen = self.record(WRITES[name], target, {})
                self.assertEqual(seen.count(("rename", name)), 1)
                rename = seen.index(("rename", name))
                self.assertIn(self.identity(target), seen[:rename],
                              "the new file, all its bytes written, synced before the rename")
                self.assertIn(self.identity(target.parent, folder=True), seen[rename + 1:],
                              "its folder synced after the rename")
                self.assertTrue(all(name.startswith(state_files.TEMP_PREFIX) for name in self.temporary), self.temporary)

    def test_unmarking_the_saved_session_syncs_the_folder_after_the_removal(self):
        # A pause removes session.json.current (restore.CURRENT_BESIDE); back after a power cut, it would have the
        # next login reopen a session saved before the pause.
        target = self.folder() / "session.json"
        mark = restore.current_mark(target)
        mark.write_text("")
        order, unlink, fsync = [], os.unlink, os.fsync

        def unlinked(path, *args, **kwargs):
            order.append(("unlink", Path(path).name))
            return unlink(path, *args, **kwargs)

        def synced(fd):
            order.append("folder" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
            return fsync(fd)
        with patch("os.unlink", unlinked), patch("os.fsync", synced):
            restore.not_current(target)
        self.assertEqual(order, [("unlink", mark.name), "folder"])
        self.assertFalse(mark.exists())
        with patch("sys.stderr", io.StringIO()) as told:
            restore.not_current(target)  # gone already: nothing to do, nothing said
        self.assertEqual(told.getvalue(), "")

    def test_the_rollback_copy_is_whole_and_durable_before_its_original_is_converted(self):
        target = self.folder() / "spaces.json"
        seen = self.record(lambda path: pin_store.write(path, LEGACY, {}, 1), target, LEGACY)
        rollback = target.parent / "spaces.v1.json"
        self.assertEqual(json.loads(rollback.read_text()), LEGACY)
        self.assertEqual([event for event in seen if event[0] == "rename"],
                         [("rename", "spaces.v1.json"), ("rename", "spaces.json")])
        copied, converted = seen.index(("rename", "spaces.v1.json")), seen.index(("rename", "spaces.json"))
        self.assertIn(self.identity(rollback), seen[:copied], "the copy, all its bytes, synced before its rename")
        self.assertIn(self.identity(target.parent, folder=True), seen[copied + 1:converted],
                      "the copy's name made durable before the original is replaced")
        self.assertEqual(json.loads(target.read_text())["version"], 2)

    def test_without_its_rollback_copy_the_original_is_not_converted(self):
        target = self.folder() / "spaces.json"
        target.write_text(json.dumps(LEGACY))
        before, replace = target.read_bytes(), os.replace

        def refused(source, destination):
            if Path(destination).name == "spaces.v1.json":
                raise OSError("No space left on device")
            return replace(source, destination)

        with patch("os.replace", refused), self.assertRaises(OSError):
            pin_store.write(target, LEGACY, {}, 1)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in target.parent.iterdir()), ["spaces.json"])

    def test_a_reopen_record_is_synced_before_it_is_put_in_place_and_its_folder_after(self):
        # Unsynced, a power cut could bring it back empty, which reads as ``started`` and refuses every reopen.
        for first, state, before in ((True, "started", None), (False, "complete", "started\na reopen started\n")):
            with self.subTest(first=first):
                target = self.folder() / ("x.json" + restore.REOPENED)
                seen = self.record(lambda path: self.assertTrue(restore.write_record(path, state, "how", first)),
                                   target, before)
                self.assertEqual(target.read_text(), f"{state}\nhow\n")
                self.assertEqual(seen.count(("rename", target.name)), 1)
                placed = seen.index(("rename", target.name))
                self.assertIn(self.identity(target), seen[:placed], "the record, all its bytes, synced before")
                self.assertIn(self.identity(target.parent, folder=True), seen[placed + 1:],
                              "its folder synced after")
                self.assertTrue(all(name.startswith(state_files.TEMP_PREFIX) for name in self.temporary),
                                self.temporary)
                self.assertEqual(sorted(p.name for p in target.parent.iterdir()), [target.name])


class NoHardLinksTest(unittest.TestCase):
    """A state folder without hard links (vfat, exfat, some FUSE mounts): the first record is created in place
    instead, still only if there is none, and never left empty by a write that fails."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.record = Path(folder.name) / ("x.json" + restore.REOPENED)

    def no_links(self, number):
        def refused(source, destination):
            raise OSError(number, os.strerror(number))
        return patch("os.link", refused)

    def test_without_hard_links_the_first_record_is_still_written_whole_and_synced_and_its_folder_after(self):
        fsync = os.fsync
        # What vfat, exfat and FUSE mounts answer; listed here, not read from state_files, so a shorter list fails.
        for number in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK):
            with self.subTest(errno=errno.errorcode[number]):
                self.record.unlink(missing_ok=True)
                synced = []

                def syncing(fd):
                    info = os.fstat(fd)
                    synced.append((info.st_dev, info.st_ino, None if stat.S_ISDIR(info.st_mode) else info.st_size))
                    return fsync(fd)

                with self.no_links(number), patch("os.fsync", syncing):
                    self.assertTrue(restore.write_record(self.record, "started", "a reopen started", first=True))
                self.assertEqual(self.record.read_text(), "started\na reopen started\n")
                info, folder = os.stat(self.record), os.stat(self.record.parent)
                own = synced.index((info.st_dev, info.st_ino, info.st_size))  # the record, all its bytes, synced
                self.assertIn((folder.st_dev, folder.st_ino, None), synced[own + 1:], "its folder synced after")
                self.assertEqual(sorted(p.name for p in self.record.parent.iterdir()), [self.record.name])

    def test_a_link_that_fails_otherwise_writes_no_record(self):
        # Only a folder without hard links falls back: any other refusal is reported, not routed around.
        for number in (errno.EIO, errno.EACCES):
            with self.subTest(errno=errno.errorcode[number]), self.no_links(number), \
                    patch("sys.stderr", new_callable=io.StringIO):
                self.assertFalse(restore.write_record(self.record, "started", "a reopen started", first=True))
                self.assertEqual(list(self.record.parent.iterdir()), [])

    def test_without_hard_links_a_record_already_there_is_not_replaced(self):
        self.record.write_text("complete\nreopened 2 of 2 windows\n")
        with self.no_links(errno.EPERM), self.assertRaises(FileExistsError):
            restore.write_record(self.record, "started", "a reopen started", first=True)
        self.assertEqual(self.record.read_text(), "complete\nreopened 2 of 2 windows\n")
        self.assertEqual(sorted(p.name for p in self.record.parent.iterdir()), [self.record.name])

    def test_without_hard_links_a_record_that_cannot_be_written_is_not_left_empty(self):
        write = os.write

        def full(fd, data):  # the record itself, created in place, may hold no byte
            if self.record.exists() and os.path.samestat(os.fstat(fd), os.stat(self.record)):
                raise OSError(errno.ENOSPC, "No space left on device")
            return write(fd, data)

        with self.no_links(errno.EPERM), patch("os.write", full), patch("sys.stderr", new_callable=io.StringIO):
            self.assertFalse(restore.write_record(self.record, "started", "a reopen started", first=True))
        self.assertFalse(self.record.exists(), "an empty record would refuse every later reopen")
        self.assertEqual(list(self.record.parent.iterdir()), [])


LABEL = "Café ✓ 日本 \"q\" \\ 🎉"  # not ASCII, and JSON escapes


class FormatTest(unittest.TestCase):
    """Each writer's bytes are what its readers and restore.save's no-op check compare against: JSON with non-ASCII
    kept, encoded as UTF-8."""

    def test_each_writer_writes_non_ascii_text_as_utf8_json(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        groups_data = [{"id": "g", "label": LABEL, "members": ["a", "b"]}]
        groups.write(folder / "groups.json", groups_data)
        pins = [{"id": "p", "app_id": "a", "label": LABEL}]
        pin_store.write(folder / "spaces.json", pins, {}, 2)
        snapshot = {"version": 1, "session": None, "windows": [{"app_id": "a", "label": LABEL}], "groups": []}
        restore.write_snapshot(folder / "session.json", snapshot)
        expected = {"groups.json": {"version": 1, "groups": groups_data},
                    "spaces.json": {"version": 2, "displays": {}, "pins": pins},
                    "session.json": snapshot}
        for name, data in expected.items():
            with self.subTest(name=name):
                self.assertEqual((folder / name).read_bytes(), json.dumps(data, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(groups.load(folder)[0]["label"], LABEL)
        self.assertEqual(pin_store.read(folder / "spaces.json")[0][0]["label"], LABEL)

    def test_the_rollback_copy_keeps_the_originals_mode(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        target = folder / "spaces.json"
        target.write_text(json.dumps(LEGACY))
        target.chmod(0o640)
        pin_store.write(target, LEGACY, {}, 1)
        self.assertEqual(stat.S_IMODE(os.stat(folder / "spaces.v1.json").st_mode), 0o640)


# A child that writes the state folder as Flow's callers do, under its locks.
LOCKED = """import sys
from pathlib import Path
import groups, pin_store, restore
state = Path(sys.argv[1])
with restore.flow_locks(state):
    {write}
"""
WRITE_GROUPS = "groups.write(state / 'groups.json', [{'id': 'g', 'label': 'New', 'members': ['a', 'b']}])"
WRITE_PINS = "pin_store.write(state / 'spaces.json', [], {}, 2)"
RECORD = "x.json" + restore.REOPENED
WRITE_RECORD = f"assert restore.write_record(state / {RECORD!r}, 'started', 'a reopen started', first=True)"


class LeftBehindTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = self.tmp / "flow"
        self.state.mkdir()
        self.env = dict(os.environ, PYTHONPATH=str(SESSION), XDG_STATE_HOME=str(self.tmp))

    def child(self, write, **env):
        return subprocess.Popen([sys.executable, "-c", LOCKED.format(write=write), str(self.state)],
                                env=dict(self.env, **env), stderr=subprocess.PIPE, text=True)

    def left(self):
        return sorted(p.name for p in self.state.iterdir() if p.name.startswith(state_files.TEMP_PREFIX))

    def paused(self, flag, writer):
        end = time.monotonic() + 20
        while not flag.exists():
            self.assertIsNone(writer.poll(), "the writer ended before its pause")
            self.assertLess(time.monotonic(), end, "the writer never paused")
            time.sleep(0.01)

    def test_a_sweep_removes_writers_temporary_files_once_stale_and_nothing_else(self):
        now = time.time()
        stale = [state_files.TEMP_PREFIX + "a1b2c3", state_files.TEMP_PREFIX + "x"]
        fresh = [state_files.TEMP_PREFIX + "live"]
        kept = ["spaces.json", "groups.json", "spaces.lock", "notes"]
        for name in stale + fresh + kept:
            (self.state / name).write_text("{}")
            age = state_files.STALE + 1 if name in stale + kept else state_files.STALE - 60
            os.utime(self.state / name, (now - age, now - age))
        (self.state / (state_files.TEMP_PREFIX + "folder")).mkdir()  # not a file: left, and no error
        os.utime(self.state / (state_files.TEMP_PREFIX + "folder"), (now - 2 * state_files.STALE,) * 2)
        with patch("sys.stderr", new_callable=io.StringIO) as said:
            self.assertEqual(sorted(state_files.sweep(self.state, now)), sorted(stale))
        self.assertEqual(sorted(said.getvalue().splitlines()),
                         sorted(f"flow: removed {self.state / name}, a temporary file left by a writer that was stopped"
                                for name in stale))
        self.assertEqual(sorted(p.name for p in self.state.iterdir()),
                         sorted(fresh + kept + [state_files.TEMP_PREFIX + "folder"]))

    def test_a_sweep_removes_a_reopen_records_temporary_file_from_before_state_files_once_stale(self):
        now = time.time()
        aside = "session-before-automatic-recovery-20261127T101500Z-00.json"
        stale = [aside + ".reopened.4123.tmp", aside + ".reopened.7.tmp"]
        fresh = [aside + ".reopened.4124.tmp"]
        kept = [aside, aside + ".reopened", aside + ".dismissed", aside + ".reopened.tmp", aside + ".reopened.41a.tmp",
                aside + ".reopened.4123.tmp.bak", aside + ".4123.tmp", "session.json.4123.tmp", ".reopened.4123.tmp",
                "spaces.json.reopened.4123.tmp", "session-before-automatic-recovery-x.reopened.4123.tmp"]
        for name in stale + fresh + kept:
            (self.state / name).write_text("started\n")
            age = state_files.STALE + 1 if name not in fresh else state_files.STALE - 60
            os.utime(self.state / name, (now - age, now - age))
        with patch("sys.stderr", new_callable=io.StringIO) as said:
            self.assertEqual(sorted(state_files.sweep(self.state, now)), sorted(stale))
        self.assertEqual(sorted(said.getvalue().splitlines()),
                         sorted(f"flow: removed {self.state / name}, a temporary file left by a writer that was stopped"
                                for name in stale))
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), sorted(fresh + kept))

    def test_a_session_save_sweeps_a_reopen_records_temporary_file_from_before_state_files(self):
        left = self.state / "session-before-automatic-recovery-20261127T101500Z-00.json.reopened.4123.tmp"
        left.write_text("started\n")
        os.utime(left, (time.time() - state_files.STALE - 1,) * 2)
        with patch("sys.stderr", new_callable=io.StringIO):
            restore.write_snapshot(self.state / "session.json", {"windows": []})
        self.assertFalse(left.exists())

    def test_a_sweep_removes_tempfiles_own_names_from_before_the_prefix_once_stale(self):
        now = time.time()
        stale = ["tmpk3_x9qz0", "tmp" + "_" * 8, "tmp00000000", "tmpabcdwxyz"]
        fresh = ["tmpfresh0_1"]
        # no two differing in case alone, which a case-insensitive folder (macOS) takes for one
        kept = ["tmpk3_x9qz", "tmpk3_x9qz0a", "tmpWWWWWWWW", "tmpk3-x9qz0", "tmpk3.x9qz0", "xtmpk3_x9qz0", "TMPqqqqqqqq",
                "tmpk3_x9qz0.json", "session.json", "spaces.json"]
        for name in stale + fresh + kept:
            (self.state / name).write_text("{}")
            age = state_files.STALE + 1 if name not in fresh else state_files.STALE - 60
            os.utime(self.state / name, (now - age, now - age))
        (self.state / "tmpafolder1").mkdir()  # tempfile.mkdtemp's name, not a file: left, and no error
        os.utime(self.state / "tmpafolder1", (now - 2 * state_files.STALE,) * 2)
        with patch.dict(os.environ, XDG_STATE_HOME=str(self.tmp)), \
                patch("sys.stderr", new_callable=io.StringIO) as said:
            self.assertEqual(sorted(state_files.sweep(self.state, now)), sorted(stale))
        self.assertEqual(sorted(said.getvalue().splitlines()),
                         sorted(f"flow: removed {self.state / name}, a temporary file left by a writer that was stopped"
                                for name in stale))
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), sorted(fresh + kept + ["tmpafolder1"]))

    def test_a_session_save_sweeps_a_tempfile_name_from_before_the_prefix(self):
        left = self.state / "tmpab12_cd3"
        left.write_text('{"windows": []}')
        os.utime(left, (time.time() - state_files.STALE - 1,) * 2)
        with patch.dict(os.environ, XDG_STATE_HOME=str(self.tmp)), patch("sys.stderr", new_callable=io.StringIO):
            restore.write_snapshot(restore.state_path(), {"windows": []})
        self.assertFalse(left.exists())

    def test_a_tempfile_name_is_swept_only_in_flows_state_folder(self):
        now, old = time.time(), time.time() - state_files.STALE - 1
        elsewhere, link = self.tmp / "elsewhere", self.tmp / "state-link"
        elsewhere.mkdir()
        link.symlink_to(self.state)
        for folder in (self.state, elsewhere):
            for name in ("tmpabcdefgh", state_files.TEMP_PREFIX + "x"):
                (folder / name).write_text("{}")
                os.utime(folder / name, (old, old))
        with patch("sys.stderr", new_callable=io.StringIO):
            with patch.dict(os.environ, XDG_STATE_HOME=str(self.tmp)):
                self.assertEqual(state_files.sweep(elsewhere, now), [state_files.TEMP_PREFIX + "x"])
            with patch.dict(os.environ, XDG_STATE_HOME=str(self.tmp / "other")):
                self.assertEqual(state_files.sweep(self.state, now), [state_files.TEMP_PREFIX + "x"])
            self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["tmpabcdefgh"])
            with patch.dict(os.environ, XDG_STATE_HOME="", HOME=str(self.tmp / "home")):
                self.assertEqual(state_files.sweep(self.state, now), [])
            (self.tmp / "home" / ".local" / "state").mkdir(parents=True)
            (self.tmp / "home" / ".local" / "state" / "flow").symlink_to(self.state)
            with patch.dict(os.environ, XDG_STATE_HOME="", HOME=str(self.tmp / "home")):
                self.assertEqual(state_files.sweep(link, now), ["tmpabcdefgh"])
        self.assertEqual(sorted(p.name for p in elsewhere.iterdir()), ["tmpabcdefgh"])
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), [])

    def test_the_next_write_removes_what_a_killed_writer_left_once_stale_and_says_so(self):
        flag = self.tmp / "paused"
        writer = self.child(WRITE_GROUPS, FLOW_TEST_PAUSE=f"groups.write={flag}")
        self.paused(flag, writer)
        writer.send_signal(signal.SIGKILL)
        writer.communicate(timeout=10)
        left = self.left()
        self.assertEqual(len(left), 1, "the killed writer left its temporary file")
        again = self.child(WRITE_PINS)
        _, err = again.communicate(timeout=30)
        self.assertEqual(again.returncode, 0, err)
        self.assertEqual(self.left(), left, "a fresh one may be another writer's: kept")
        old = time.time() - state_files.STALE - 1
        os.utime(self.state / left[0], (old, old))
        again = self.child(WRITE_PINS)
        _, err = again.communicate(timeout=30)
        self.assertEqual(again.returncode, 0, err)
        self.assertEqual(self.left(), [])
        self.assertIn(f"removed {self.state / left[0]}", err)

    def test_a_reopen_record_writer_killed_mid_write_leaves_no_record_and_its_file_is_swept_once_stale(self):
        flag = self.tmp / "paused"
        writer = self.child(WRITE_RECORD, FLOW_TEST_PAUSE=f"session.reopened={flag}")
        self.paused(flag, writer)
        writer.send_signal(signal.SIGKILL)
        writer.communicate(timeout=10)
        left = self.left()
        self.assertEqual(len(left), 1, "the killed writer left its temporary file")
        self.assertFalse((self.state / RECORD).exists(), "no record, so the reopen may be tried again")
        old = time.time() - state_files.STALE - 1
        os.utime(self.state / left[0], (old, old))
        again = self.child(WRITE_RECORD)
        _, err = again.communicate(timeout=30)
        self.assertEqual(again.returncode, 0, err)
        self.assertEqual(self.left(), [])
        self.assertIn(f"removed {self.state / left[0]}", err)
        self.assertEqual((self.state / RECORD).read_text(), "started\na reopen started\n")

    def test_a_write_beside_one_in_progress_leaves_it_alone(self):
        """A writer paused before its rename; another write meanwhile, which does not wait on the locks (as a
        writer that skipped them would not). The first must still rename its temporary file into place."""
        flag = self.tmp / "paused"
        first = self.child("import pause_point; pause_point.PAUSE = 5.0\n    " + WRITE_GROUPS,
                           FLOW_TEST_PAUSE=f"groups.write={flag}")
        self.paused(flag, first)
        beside = subprocess.run([sys.executable, "-c", "import sys, pin_store; from pathlib import Path; "
                                 "pin_store.write(Path(sys.argv[1]) / 'spaces.json', [], {}, 2)", str(self.state)],
                                env=self.env, stderr=subprocess.PIPE, text=True, timeout=30)
        self.assertEqual(beside.returncode, 0, beside.stderr)
        self.assertIsNone(first.poll(), "the first writer was still paused while the other one wrote")
        self.assertEqual(len(self.left()), 1, "the first writer's temporary file was left alone")
        _, err = first.communicate(timeout=30)
        self.assertEqual(first.returncode, 0, f"the first writer did not finish its write: {err}")
        self.assertEqual(json.loads((self.state / "groups.json").read_text())["groups"][0]["label"], "New")
        self.assertEqual(self.left(), [])


if __name__ == "__main__":
    unittest.main()
