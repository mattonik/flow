import contextlib
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))  # search.py imports launching
spec = importlib.util.spec_from_file_location("flow_search", Path(__file__).parents[1] / "session/search.py")
search = importlib.util.module_from_spec(spec)
spec.loader.exec_module(search)


class SearchTest(unittest.TestCase):
    def test_local_results_include_available_pins_windows_and_apps(self):
        app = Mock()
        app.get_display_name.return_value = "Browser"
        app.get_id.return_value = "org.example.Browser.desktop"
        app.should_show.return_value = True
        hidden = Mock()
        hidden.get_display_name.return_value = "Hidden"
        hidden.should_show.return_value = False
        data = {"pins": [{"label": "Work", "id": "1", "available": True}, {"label": "Missing", "id": "2", "available": False}],
                "windows": [{"label": "My\nDocument", "id": 4, "app_id": "editor"}]}
        app.get_icon.return_value = None
        rows = search.results(data, [app, hidden])
        self.assertEqual([r[2] for r in rows], ["settings", "settings", "pin", "pin", "window", "app",
                                                *["action"] * 5, *["command"] * 5, "layer"])
        # Each shown app can also open as a Layer over the current space; hidden apps cannot.
        self.assertEqual(rows[-1], ("Browser", "Open as Layer", "layer", "org.example.Browser.desktop", ""))
        self.assertEqual(rows[4], ("My Document", "Open window · editor", "window", "4", ""))
        self.assertEqual(rows[3], ("Missing", "Pinned space · Open", "pin", "2", ""))

    def test_a_closed_group_opens_all_and_a_pin_not_installed_says_so(self):
        # A pinned Group with its apps closed is opened whole (spaces.GroupClosed, flow-recovery open-group); a pin
        # whose app is gone says so, as choosing it can only fail. A Group open but not as one (elsewhere, apart)
        # is unavailable: choosing it opens nothing.
        rows = search.results({"pins": [{"label": "Work", "id": "g", "kind": "group", "available": False, "installed": True,
                                         "closed": True},
                                        {"label": "Old", "id": "o", "kind": "app", "available": False, "installed": False},
                                        {"label": "Gone", "id": "x", "kind": "group", "available": False, "installed": False},
                                        {"label": "Apart", "id": "a", "kind": "group", "available": False, "installed": True,
                                         "closed": False}]}, [])
        self.assertEqual(rows[2:6], [("Work", "Pinned Group · Open all", "pin", "g", ""),
                                     ("Old", "Pinned space · Not installed", "pin", "o", ""),
                                     ("Gone", "Pinned Group · Not installed", "pin", "x", ""),
                                     ("Apart", "Pinned Group · Unavailable", "pin", "a", "")])

    def test_other_display_pins_are_labeled_and_closed_disconnected_pins_hidden(self):
        rows = search.results({"other_pins": [
            {"label": "Terminal", "id": "t", "display_state": "connected", "display_label": "Dell U2723QE", "available": True},
            {"label": "Notes", "id": "n", "display_state": "disconnected", "display_label": "Studio", "available": True},
            {"label": "Gone", "id": "g", "display_state": "disconnected", "display_label": "Studio", "available": False}]}, [])
        self.assertEqual([row for row in rows if row[2] == "pin"],
                         [("Terminal", "Pinned on Dell U2723QE", "pin", "t", ""), ("Notes", "Pinned on Studio", "pin", "n", "")])

    def test_recent_files_are_local_readable_and_within_the_users_home(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            home.mkdir()
            good = home / "My notes.txt"
            good.write_text("notes")
            outside = base / "private.txt"
            outside.write_text("private")
            link = home / "link.txt"
            link.symlink_to(outside)
            root = ET.Element("xbel")
            for uri, stamp in [(good.as_uri(), "2026-01-02"), (good.as_uri(), "2026-01-01"),
                               (outside.as_uri(), "2026-01-03"), (link.as_uri(), "2026-01-04"),
                               ("https://example.com/file", "2026-01-05"),
                               ("file://[invalid", "2026-01-07"),
                               ((home / "missing").as_uri(), "2026-01-06")]:
                ET.SubElement(root, "bookmark", href=uri, modified=stamp)
            history = base / "recent.xbel"
            ET.ElementTree(root).write(history)
            self.assertEqual(search.recent_files(history, home), [good.resolve()])
            self.assertEqual(search.results({}, [], [good])[2][2:4], ("file", good.as_uri()))
            history.write_text("broken")
            self.assertEqual(search.recent_files(history, home), [])

    def test_recent_files_merge_the_xbel_with_okulars_own_list(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            home.mkdir()
            names = {name: home / f"{name} one.pdf" for name in ("gtk-old", "okular-new", "both", "gtk-mid")}
            for path in names.values():
                path.write_text("x")
            outside = base / "private.pdf"
            outside.write_text("private")
            root = ET.Element("xbel")
            for name, stamp in [("gtk-old", "2026-01-01T00:00:00Z"), ("both", "2026-01-02T00:00:00Z"),
                                ("gtk-mid", "2026-01-04T00:00:00Z")]:
                ET.SubElement(root, "bookmark", href=names[name].as_uri(), modified=stamp)
            ET.ElementTree(root).write(base / "recently-used.xbel")
            config = base / "okularrc"
            config.write_text(
                "[General]\nShowSidebar=true\n\n[Recent Files]\n"
                f"File1[$e]=$HOME/{names['okular-new'].name}\nName1[$e]=a\n"
                f"File2={names['both'].as_uri()}\n"  # a duplicate of an older xbel entry
                f"File3={outside}\nFile4=[Desktop Entry\nFile5=%(oops)s\nFile6[$e]=$HOME/missing.pdf\n")
            stamp = datetime(2026, 1, 3, tzinfo=timezone.utc).timestamp()
            os.utime(config, (stamp, stamp))
            found = search.recent_files(base / "recently-used.xbel", home, config)
            # newest first across both sources; Okular's own order holds within its list
            expected = [names["gtk-mid"], names["okular-new"], names["both"], names["gtk-old"]]
            self.assertEqual(found, [path.resolve() for path in expected])

    def test_okulars_list_is_ordered_numerically_escaped_and_survives_huge_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            two, ten, odd = home / "two.pdf", home / "ten.pdf", home / "100% #1.pdf"
            for path in (two, ten, odd):
                path.write_text("x")
            config = home / "okularrc"
            config.write_text(
                "[Recent Files]\nFile10[$e]=$HOME/ten.pdf\nName1[$e]=$HOME/two.pdf\n"
                f"File2[$e]=$HOME/two.pdf\nFile3[$e]=$HOME/100% #1.pdf\nFile{'9' * 5000}=$HOME/two.pdf\n")
            self.assertEqual(search.recent_files(home / "none.xbel", home, config),
                             [two.resolve(), odd.resolve(), ten.resolve()])

    def test_okulars_list_is_found_through_the_xdg_config_folder_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            (home / ".config").mkdir(parents=True)
            (home / "xdg").mkdir()
            kept, other = home / "kept.pdf", home / "other.pdf"
            kept.write_text("x")
            other.write_text("x")
            (home / ".config/okularrc").write_text("[Recent Files]\nFile1[$e]=$HOME/other.pdf\n")
            (home / "xdg/okularrc").write_text("[Recent Files]\nFile1[$e]=$HOME/kept.pdf\n")
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(home / "xdg")}):
                self.assertEqual(search.recent_files(home / "none.xbel", home), [kept.resolve()])
            with patch.dict(os.environ):
                os.environ.pop("XDG_CONFIG_HOME", None)
                self.assertEqual(search.recent_files(home / "none.xbel", home), [other.resolve()])

    def test_an_xbel_time_without_a_zone_counts_as_utc(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"TZ": "JST-9"}):
            time.tzset()
            try:
                self.assertEqual(time.timezone, -9 * 3600)
                home = Path(directory)
                naive, aware = home / "naive", home / "aware"
                naive.write_text("x")
                aware.write_text("x")
                root = ET.Element("xbel")
                ET.SubElement(root, "bookmark", href=aware.as_uri(), modified="2026-01-02T00:30:00+01:00")
                ET.SubElement(root, "bookmark", href=naive.as_uri(), modified="2026-01-02T00:00:00")
                ET.ElementTree(root).write(home / "x.xbel")
                # UTC: the naive time is 00:00, the aware one 23:30 the evening before; read as Tokyo time it would be older
                self.assertEqual(search.recent_files(home / "x.xbel", home, home / "none"),
                                 [naive.resolve(), aware.resolve()])
            finally:
                os.environ.pop("TZ", None)
                time.tzset()

    def test_kates_recent_list_comes_from_its_session_files(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            kate = home / ".local/share/kate"
            (kate / "sessions").mkdir(parents=True)
            names = {name: home / f"{name}.txt" for name in ("anon", "work", "old", "huge", "xbel")}
            for path in names.values():
                path.write_text("x")
            january = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()

            def session(path, text, day):
                path.write_text(text)
                os.utime(path, (january + day * 86400, january + day * 86400))

            plugins = "[Kate Plugins]\nkatesearchplugin=true\n\n"
            session(kate / "anonymous.katesession", "[Document 0]\nURL=x\n\n" + plugins +
                    "[Recent Files]\nFile1[$e]=$HOME/anon.txt\nName1[$e]=anon.txt\n", 1)
            session(kate / "sessions/work.katesession", plugins + "[Recent Files]\nFile1[$e]=$HOME/work.txt\n", 3)
            session(kate / "sessions/old.katesession", "[Recent Files]\nFile1[$e]=$HOME/old.txt\n", 0)
            session(kate / "sessions/bad.katesession", "[Recent Files\nFile1=%(oops)s\n", 5)
            session(kate / "sessions/huge.katesession",
                    "[Recent Files]\nFile1[$e]=$HOME/huge.txt\n" + "#" * (1024 * 1024 + 1), 6)
            root = ET.Element("xbel")
            ET.SubElement(root, "bookmark", href=names["xbel"].as_uri(), modified="2026-01-04T12:00:00Z")
            ET.ElementTree(root).write(base / "recently-used.xbel")
            found = search.recent_files(base / "recently-used.xbel", home, base / "none", kate)
            self.assertEqual(found, [names[name].resolve() for name in ("xbel", "work", "anon", "old")])
            # by default the folder is kate/ next to the xbel
            default = search.recent_files(kate.parent / "recently-used.xbel", home, base / "none")
            self.assertEqual(default, [names[name].resolve() for name in ("work", "anon", "old")])
            self.assertEqual(search.recent_files(base / "x.xbel", home, base / "none", base / "missing"), [])

    def test_kates_named_sessions_are_capped_at_the_newest_20_and_a_broken_one_is_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            kate = home / "kate"
            (kate / "sessions").mkdir(parents=True)
            january = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
            files = []
            for number in range(22):  # file00 is the newest session and its name sorts last; file20 and file21 are the oldest
                path = home / f"file{number:02d}.txt"
                path.write_text("x")
                files.append(path)
                session = kate / f"sessions/s{21 - number:02d}.katesession"
                session.write_text(f"[Recent Files]\nFile1[$e]=$HOME/{path.name}\n")
                os.utime(session, (january + (100 - number) * 86400,) * 2)
            (kate / "sessions/dangling.katesession").symlink_to(home / "nowhere")
            found = search.recent_files(home / "none.xbel", home, home / "none", kate)
            self.assertEqual(found, [path.resolve() for path in files[:20]])
            self.assertNotIn(files[20].resolve(), found)  # the 21st named session is not read
            self.assertNotIn(files[21].resolve(), found)

    def test_a_kate_session_of_100_kib_is_read_but_okulars_file_is_limited_to_64_kib(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            kept = home / "kept.txt"
            kept.write_text("x")
            text = "[Document 0]\nURL=x\n" + "#" * 100_000 + "\n[Recent Files]\nFile1[$e]=$HOME/kept.txt\n"
            (home / "kate").mkdir()
            (home / "kate/anonymous.katesession").write_text(text)
            (home / "okularrc").write_text(text)
            self.assertEqual(search.recent_files(home / "none.xbel", home, home / "none", home / "kate"), [kept.resolve()])
            self.assertEqual(search.recent_files(home / "none.xbel", home, home / "okularrc", home / "none"), [])

    def test_home_is_expanded_only_for_keys_marked_for_expansion(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "marked.txt").write_text("x")
            (home / "plain.txt").write_text("x")
            config = home / "okularrc"
            config.write_text("[Recent Files]\nFile1=$HOME/plain.txt\nFile2[$e]=$HOME/marked.txt\n")
            self.assertEqual(search.recent_files(home / "none.xbel", home, config), [(home / "marked.txt").resolve()])

    def test_a_non_utf8_name_or_a_repeated_group_or_key_does_not_hide_the_good_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "good.txt").write_text("x")
            config = home / "okularrc"
            config.write_bytes(b"[General]\na=1\n[General]\na=2\n[Recent Files]\nFile1=\xff\xfe\n"
                               b"File2[$e]=$HOME/good.txt\nFile2[$e]=$HOME/good.txt\n")
            self.assertEqual(search.recent_files(home / "none.xbel", home, config), [(home / "good.txt").resolve()])

    def test_recent_files_stop_at_100_newest_first(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            root = ET.Element("xbel")
            for number in range(105):
                path = home / f"f{number:03d}.txt"
                path.write_text("x")
                ET.SubElement(root, "bookmark", href=path.as_uri(), modified=f"2026-01-01T00:{number // 60:02d}:{number % 60:02d}Z")
            ET.ElementTree(root).write(home / "x.xbel")
            found = search.recent_files(home / "x.xbel", home, home / "none")
            self.assertEqual(len(found), 100)
            self.assertEqual(found[0], (home / "f104.txt").resolve())
            self.assertEqual(found[-1], (home / "f005.txt").resolve())

    def test_junk_elsewhere_in_the_file_a_bom_and_a_fifo_do_not_hide_or_hang_the_list(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "good.txt").write_text("x")
            (home / "other.txt").write_text("x")
            config = home / "session"
            config.write_bytes("\ufeff[Other]\njustaword\n  indented\nFile1[$e]=$HOME/other.txt\n[Recent Files]\nFile1[$e]=$HOME/good.txt\n"
                               "[Document 1]\nmore junk\n".encode())
            self.assertEqual(search.recent_files(home / "none.xbel", home, config), [(home / "good.txt").resolve()])
            fifo = home / "fifo"
            os.mkfifo(fifo)
            reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)  # a reader, so a writer can fill the pipe
            writer = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            try:
                os.write(writer, b"[Recent Files]\nFile1[$e]=$HOME/good.txt\n")
                self.assertEqual(search.recent_files(home / "none.xbel", home, fifo), [])
            finally:
                os.close(writer)
                os.close(reader)

    def test_the_line_scanner_reads_what_kconfig_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            names = ["a.txt", "b.txt", "odd\x85name\x0c.txt", "last.txt", "plain.txt", "marked.txt", "ghost.txt"]
            for name in names:
                (home / name).write_text("x")
            config = home / "rc"

            def listed(text):
                config.write_bytes(text.encode())
                return [path.name for path in search.recent_files(home / "none.xbel", home, config)]

            # a BOM before the group header, spaces and tabs around "=", CRLF, a header's [$i] marker
            self.assertEqual(listed("\ufeff[Recent Files][$i]\r\nFile1 = $HOME/a.txt\r\n"), [])  # no [$e]: literal
            self.assertEqual(listed("\ufeff[Recent Files]\r\nFile1[$e]\t=\t$HOME/a.txt\r\n"), ["a.txt"])
            self.assertEqual(listed("[Recent Files][$i]\nFile1[$e] =$HOME/b.txt\n"), ["b.txt"])
            self.assertEqual(listed("[Recent Files] x\nFile1[$e]=$HOME/a.txt\n"), [])  # another group
            # a path with characters str.splitlines() would split on
            self.assertEqual(listed("[Recent Files]\nFile1[$e]=$HOME/odd\x85name\x0c.txt\n"), ["odd\x85name\x0c.txt"])
            # a repeated key keeps the last value; numbers sort numerically, and File1 before File1[$e]
            self.assertEqual(listed("[Recent Files]\nFile1[$e]=$HOME/a.txt\nFile1[$e]=$HOME/last.txt\n"), ["last.txt"])
            self.assertEqual(listed("[Recent Files]\nFile1[$e]=$HOME/marked.txt\nFile1=" + (home / "plain.txt").as_uri() + "\n"),
                             ["plain.txt", "marked.txt"])
            # only the first MAX_KDE_ENTRIES keys are read
            lines = [f"File{number}=file:///outside{number}" for number in range(1, search.MAX_KDE_ENTRIES + 1)]
            lines.append("File1001[$e]=$HOME/ghost.txt")
            self.assertEqual(listed("[Recent Files]\n" + "\n".join(lines) + "\n"), [])

    def test_a_fifo_nobody_writes_to_does_not_block_the_listing(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            fifo = home / "fifo"
            os.mkfifo(fifo)
            result = []
            worker = threading.Thread(target=lambda: result.append(search.recent_files(home / "none.xbel", home, fifo)),
                                      daemon=True)
            worker.start()
            worker.join(5)
            self.assertFalse(worker.is_alive(), "reading the FIFO blocked")
            self.assertEqual(result, [[]])

    def test_the_xbels_rules_hold_in_the_merge(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            good, locked, folder = home / "good.txt", home / "locked.txt", home / "folder"
            for path in (good, locked):
                path.write_text("x")
            (home / "remote.txt").write_text("x")
            folder.mkdir()
            locked.chmod(0)
            untimed = home / "untimed.txt"
            untimed.write_text("x")
            root = ET.Element("xbel")
            for href, stamp in [(folder.as_uri(), "2026-01-09T00:00:00Z"), (locked.as_uri(), "2026-01-08T00:00:00Z"),
                                (f"file://remote.example{(home / 'remote.txt').as_posix()}", "2026-01-07T00:00:00Z"),
                                (untimed.as_uri(), "not a time"), (good.as_uri(), "2026-01-01T00:00:00Z")]:
                ET.SubElement(root, "bookmark", href=href, modified=stamp)
            ET.ElementTree(root).write(home / "x.xbel")
            config = home / "okularrc"
            config.write_text("[Recent Files]\nFile1=" + (home / "kde.txt").as_uri() + "\n")
            (home / "kde.txt").write_text("x")
            expected = [(home / "kde.txt").resolve(), good.resolve(), untimed.resolve()]
            if os.access(locked, os.R_OK):  # running as root: the mode proves nothing
                expected.insert(1, locked.resolve())
            try:
                self.assertEqual(search.recent_files(home / "x.xbel", home, config), expected)
            finally:
                locked.chmod(0o600)

    def test_recent_kde_lists_can_push_older_xbel_entries_out_of_the_100(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            old = home / "old.txt"
            old.write_text("x")
            root = ET.Element("xbel")
            ET.SubElement(root, "bookmark", href=old.as_uri(), modified="2020-01-01T00:00:00Z")
            ET.ElementTree(root).write(home / "x.xbel")
            lines = []
            for number in range(100):
                (home / f"k{number}.txt").write_text("x")
                lines.append(f"File{number + 1}[$e]=$HOME/k{number}.txt")
            config = home / "okularrc"
            config.write_text("[Recent Files]\n" + "\n".join(lines) + "\n")
            found = search.recent_files(home / "x.xbel", home, config)
            self.assertEqual(len(found), 100)
            self.assertNotIn(old.resolve(), found)

    def test_recent_files_without_okulars_file_its_section_or_the_xbel(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            kept = home / "kept"
            kept.write_text("x")
            self.assertEqual(search.recent_files(home / "none.xbel", home, home / "none"), [])
            config = home / "okularrc"
            config.write_text("[General]\nA=1\n")
            self.assertEqual(search.recent_files(home / "none.xbel", home, config), [])
            config.write_text("[Recent Files]\nFile1[$e]=$HOME/kept\n")
            self.assertEqual(search.recent_files(home / "none.xbel", home, config), [kept.resolve()])
            config.write_text("[Recent Files]\nFile1[$e]=$HOME/kept\n" + "#" * 70000)
            self.assertEqual(search.recent_files(home / "none.xbel", home, config), [])

    def test_user_folders_are_the_xdg_ones_wherever_they_are(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home, config, elsewhere = base / "home", base / "config", base / "elsewhere"
            for folder in (home / "Documents", home / "Pictures", home / "Work/Papers", home / "Music",
                           config, elsewhere):
                folder.mkdir(parents=True)
            (home / "Desktop").write_text("not a folder")
            (home / "Videos").symlink_to(elsewhere)  # a user folder kept on another disk is walked there
            self.assertEqual(search.user_folders(home, config),
                             [(home / name).resolve() for name in ("Documents", "Pictures", "Music")] + [elsewhere.resolve()])
            (config / "user-dirs.dirs").write_text(
                '# xdg-user-dirs\n'
                'XDG_DESKTOP_DIR="$HOME"\n'                       # turned off
                'XDG_DOWNLOAD_DIR="/"\n'                          # holds the home folder: never walked
                'XDG_DOCUMENTS_DIR="$HOME/Work/Papers"\n'
                'XDG_PICTURES_DIR="$HOME/Work"\n'                 # holds Documents, which it then replaces
                f'XDG_MUSIC_DIR="{elsewhere}"\n'                  # the same folder as Videos: walked once
                'XDG_TEMPLATES_DIR="$HOME/Templates"\n')          # not a folder search walks
            self.assertEqual(search.user_folders(home, config), [(home / "Work").resolve(), elsewhere.resolve()])

    def test_find_files_matches_names_level_by_level_with_hidden_files_and_no_links(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            docs, outside = base / "Documents", base / "outside"
            (docs / "deep/deeper").mkdir(parents=True)
            (docs / ".notes").mkdir()
            (docs / "mounted").mkdir()
            outside.mkdir()
            for path in (docs / "deep/deeper/Report draft.txt", docs / "report final.odt", docs / ".notes/report.md",
                         docs / "annual report.pdf", docs / "Budget report.ods", docs / "summary.txt", docs / "mounted/report on a share.txt",
                         outside / "report secret.txt", docs / "report locked.txt"):
                path.write_text("x")
            (docs / "report link.txt").symlink_to(outside / "report secret.txt")
            (docs / "linked folder").symlink_to(outside)
            if os.geteuid() != 0:  # root reads anything
                (docs / "report locked.txt").chmod(0)
            mounts = frozenset({str(docs / "mounted")})
            found = search.find_files("REPORT", [docs], mounts=mounts)
            readable = [docs / "report locked.txt"] if os.geteuid() == 0 else []
            self.assertEqual(found, [docs / "annual report.pdf", docs / "Budget report.ods", docs / "report final.odt", *readable,
                                     docs / ".notes/report.md", docs / "deep/deeper/Report draft.txt"])
            self.assertIn(docs / "mounted/report on a share.txt", search.find_files("report", [docs]))
            self.assertEqual(search.find_files("draft report", [docs]), [docs / "deep/deeper/Report draft.txt"])
            self.assertEqual(search.find_files("deep", [docs]), [docs / "deep", docs / "deep/deeper"])
            self.assertEqual(search.find_files("re", [docs]), [])  # too short to walk for
            rows = json.loads(search.file_rows([docs / "deep", docs / "summary.txt"]))
            self.assertEqual([(r["title"], r["detail"], r["kind"]) for r in rows],
                             [("deep", f"Folder · {docs}", "file"), ("summary.txt", f"File · {docs}", "file")])
            self.assertEqual(rows[1]["value"], (docs / "summary.txt").as_uri())

    def test_find_files_stops_at_its_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            docs = Path(directory)
            for index in range(5):
                (docs / f"note {index}.txt").write_text("x")
            nested = docs / "a/b/c"
            nested.mkdir(parents=True)
            (nested / "note deep.txt").write_text("x")
            bounds = dict(search.WALK)
            self.assertEqual(len(search.find_files("note", [docs], dict(bounds, results=3))), 3)
            self.assertNotIn(nested / "note deep.txt", search.find_files("note", [docs], dict(bounds, depth=3)))
            self.assertIn(nested / "note deep.txt", search.find_files("note", [docs], dict(bounds, depth=4)))
            ticks = iter(range(100))
            self.assertEqual(search.find_files("note", [docs], dict(bounds, seconds=2.5), clock=lambda: next(ticks)),
                             [docs / "note 0.txt"])

    def test_find_files_checks_the_clock_while_it_reads_a_folder(self):
        pulled = []

        class Huge:
            def __enter__(self):
                def entries():
                    for index in range(100000):
                        pulled.append(index)
                        yield SimpleNamespace(name=f"x{index}", path=f"/huge/x{index}", is_dir=lambda **_: False,
                                              is_file=lambda **_: True)
                return entries()

            def __exit__(self, *_):
                return False

        times = iter([0] + [10] * 100)  # the walk starts at 0 s; every later look at the clock says 10 s
        with patch.object(search.os, "scandir", return_value=Huge()):
            self.assertEqual(search.find_files("report", [Path("/huge")], clock=lambda: next(times)), [])
        self.assertEqual(len(pulled), 256)

    def test_files_mode_walks_the_users_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "Documents").mkdir()
            (home / "Documents/Quarterly report.txt").write_text("x")
            (home / "report outside the user folders.txt").write_text("x")
            out = io.StringIO()
            with patch.dict("os.environ", {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}), \
                    patch.object(search.sys, "stdin", io.StringIO("report\n")), contextlib.redirect_stdout(out):
                self.assertEqual(search.main(["--files"]), 0)
            self.assertEqual([r["title"] for r in json.loads(out.getvalue())], ["Quarterly report.txt"])

    def test_json_lists_the_kde_apps_recent_files_found_through_the_xdg_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            (home / "data/kate").mkdir(parents=True)
            (home / "config").mkdir()
            (home / "okular.pdf").write_text("x")
            (home / "kate.txt").write_text("x")
            (home / "config/okularrc").write_text("[Recent Files]\nFile1[$e]=$HOME/okular.pdf\n")
            (home / "data/kate/anonymous.katesession").write_text("[Recent Files]\nFile1[$e]=$HOME/kate.txt\n")
            gio = SimpleNamespace(AppInfo=SimpleNamespace(get_all=lambda: []))
            repository = SimpleNamespace(Gio=gio)
            out = io.StringIO()
            with patch.dict(sys.modules, {"gi": SimpleNamespace(repository=repository), "gi.repository": repository}), \
                 patch.dict(os.environ, {"XDG_DATA_HOME": str(home / "data"), "XDG_CONFIG_HOME": str(home / "config")}), \
                 patch.object(search.Path, "home", return_value=home), \
                 patch.object(search.subprocess, "check_output", side_effect=OSError), \
                 contextlib.redirect_stdout(out):
                self.assertEqual(search.main(["--json"]), 0)
            files = {row["value"] for row in json.loads(out.getvalue()) if row["kind"] == "file"}
            self.assertEqual(files, {(home / "okular.pdf").resolve().as_uri(), (home / "kate.txt").resolve().as_uri()})

    def test_json_lists_the_results_and_names_apps_by_their_desktop_file(self):
        app = Mock()
        app.get_display_name.return_value = "Browser"
        app.get_id.return_value = "browser.desktop"
        app.get_filename.return_value = "/usr/share/applications/browser.desktop"
        app.should_show.return_value = True
        app.get_icon.return_value.to_string.return_value = "browser"
        gio = SimpleNamespace(AppInfo=SimpleNamespace(get_all=lambda: [app]))
        repository = SimpleNamespace(Gio=gio)
        out = io.StringIO()
        with patch.dict(sys.modules, {"gi": SimpleNamespace(repository=repository), "gi.repository": repository}), \
             patch.object(search, "recent_files", return_value=[]), \
             patch.object(search.subprocess, "check_output", return_value='{"pins":[{"label":"Work","id":"p","available":true}]}'), \
             contextlib.redirect_stdout(out):
            self.assertEqual(search.main(["--json"]), 0)
        rows = json.loads(out.getvalue())
        self.assertEqual([(r["kind"], r["value"]) for r in rows],
                         [("settings", "settings"), ("settings", "quick_open"), ("pin", "p"),
                          ("app", "/usr/share/applications/browser.desktop"),
                          *[(kind, value) for _, _, kind, value in search.COMMANDS], ("layer", "browser.desktop")])
        self.assertEqual(rows[3]["icon"], "browser")
        # Ending the session or stopping the computer asks first; nothing else does.
        self.assertEqual({r["value"] for r in rows if r.get("confirm")}, {"logout", "restart", "poweroff"})

    def test_open_launches_apps_and_files_through_gio_in_an_app_scope(self):
        for kind, value, command in (("app", "/a/browser.desktop", ["gio", "launch", "/a/browser.desktop"]),
                                     ("file", "file:///home/u/notes.txt", ["gio", "open", "file:///home/u/notes.txt"])):
            # An app with no window open (focus_app: tests/test_app_focus.py) is started.
            with self.subTest(kind=kind), patch.dict(search.os.environ, {"FLOW_APP_SCOPES": "1"}), \
                 patch.object(search, "focus_app", return_value=False), \
                 patch.object(search.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
                self.assertEqual(search.main(["--open", kind, value]), 0)
                args = run.call_args.args[0]
                # An app's scope is named for it (app-flow-<desktop id>-<random>.scope); a file's opener is not known.
                unit = [f"--unit={args[5][7:]}"] if kind == "app" else []
                if kind == "app":
                    self.assertRegex(args[5], r"^--unit=app-flow-browser-[0-9a-f]{8}\.scope$")
                self.assertEqual(args, ["systemd-run", "--user", "--scope", "--collect", "--quiet", *unit, "--", *command])
                # None of the app's streams may be the shell's pipe.
                for stream in ("stdin", "stdout", "stderr"):
                    self.assertIs(run.call_args.kwargs[stream], search.subprocess.DEVNULL)

    def test_open_runs_system_commands_outside_any_app_scope(self):
        expected = {"lock": ["flow-lock", "-f"], "suspend": ["systemctl", "suspend"],
                    "logout": ["flow-logout"],
                    "restart": ["flow-power", "reboot"], "poweroff": ["flow-power", "poweroff"]}
        self.assertEqual({value for _, _, kind, value in search.COMMANDS if kind == "command"}, set(expected))
        for value, command in expected.items():
            with self.subTest(command=value), patch.dict(search.os.environ, {"FLOW_APP_SCOPES": "1"}), \
                 patch.object(search.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
                self.assertEqual(search.main(["--open", "command", value]), 0)
                self.assertEqual(run.call_args.args[0], command)
                for stream in ("stdin", "stdout", "stderr"):
                    self.assertIs(run.call_args.kwargs[stream], search.subprocess.DEVNULL)
        with patch.object(search.subprocess, "run") as run, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(search.main(["--open", "command", "rm -rf"]), 2)
            run.assert_not_called()

    def test_open_reports_failure_and_refuses_other_kinds(self):
        with patch.object(search.subprocess, "run", return_value=SimpleNamespace(returncode=4)), \
             patch.object(search, "focus_app", return_value=False):
            self.assertEqual(search.main(["--open", "app", "/a/gone.desktop"]), 4)
        with patch.object(search.subprocess, "run", return_value=SimpleNamespace(returncode=4)):
            self.assertEqual(search.main(["--open", "app-new", "/a/gone.desktop"]), 4)
        with patch.object(search.subprocess, "run", side_effect=FileNotFoundError("gio")), \
             contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(search.main(["--open", "file", "file:///x"]), 127)
        with patch.object(search.subprocess, "run") as run, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(search.main(["--open", "pin", "1"]), 2)
            self.assertEqual(search.main([]), 2)   # no fuzzel fallback: the shell is the only caller
            run.assert_not_called()

    def test_listing_only_observes_flow_state(self):
        """Listing results reads pins and windows with ``flow-spaces observe``: a refresh could reconcile pins,
        move windows and write Flow's state."""
        snapshot = {"pins": [{"label": "Work", "id": "1", "available": True}], "windows": []}
        gio = SimpleNamespace(AppInfo=SimpleNamespace(get_all=lambda: []))
        repository = SimpleNamespace(Gio=gio)
        with patch.dict(sys.modules, {"gi": SimpleNamespace(repository=repository), "gi.repository": repository}), \
             patch.object(search.subprocess, "check_output", return_value=json.dumps(snapshot)) as read, \
             tempfile.TemporaryDirectory() as home, patch.dict("os.environ", {"HOME": home, "XDG_DATA_HOME": home}), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(search.main(["--json"]), 0)
        read.assert_called_once_with(["flow-spaces", "observe"], text=True)
        self.assertIn("Work", [row["title"] for row in json.loads(out.getvalue())])


if __name__ == "__main__":
    unittest.main()
