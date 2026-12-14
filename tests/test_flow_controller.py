"""The resident controller: when it refreshes, what it pushes, and that it never waits on an action."""
import fcntl
import io
import json
import os
from pathlib import Path
import signal
import socket
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import flow_controller as fc  # noqa: E402
import restore  # noqa: E402  the module the controller saves with, so patches reach it
import spaces  # noqa: E402  the module the controller runs, so patches reach it


class CoalescerTest(unittest.TestCase):
    def test_a_refresh_waits_for_a_quiet_moment(self):
        c = fc.Coalescer()
        self.assertIsNone(c.due())
        c.event(10.0)
        c.event(10.1)
        self.assertAlmostEqual(c.due(), 10.1 + fc.QUIET)

    def test_a_steady_stream_still_refreshes_after_the_maximum_wait(self):
        c = fc.Coalescer()
        for step in range(40):
            c.event(10.0 + step * 0.05)
        self.assertAlmostEqual(c.due(), 10.0 + fc.MAX_WAIT)

    def test_refreshes_keep_the_minimum_interval(self):
        c = fc.Coalescer()
        c.ran(10.0)
        c.event(10.05)
        self.assertAlmostEqual(c.due(), 10.0 + fc.MIN_INTERVAL)

    def test_a_title_shows_at_once_then_at_most_once_a_second(self):
        c = fc.Coalescer()
        c.event(10.0, title_only=True)
        self.assertAlmostEqual(c.due(), 10.0)
        c.ran(10.0)
        c.event(10.05, title_only=True)
        self.assertAlmostEqual(c.due(), 10.0 + fc.TITLE_INTERVAL)
        c.event(10.6, title_only=True)
        self.assertAlmostEqual(c.due(), 10.0 + fc.TITLE_INTERVAL)

    def test_a_requested_refresh_runs_at_once(self):
        c = fc.Coalescer()
        c.ran(10.0)
        c.now()
        self.assertLess(c.due(), 10.0)
        c.ran(10.01)
        self.assertIsNone(c.due())


class TitleOnlyTest(unittest.TestCase):
    def test_only_a_title_change_is_title_only(self):
        window = {"id": 1, "title": "a", "app_id": "foot", "is_focused": True, "layout": {"tile_size": [1, 2]}}
        self.assertTrue(fc.title_only(window, {**window, "title": "b"}))
        self.assertFalse(fc.title_only(window, {**window, "title": "b", "is_focused": False}))
        self.assertFalse(fc.title_only(window, dict(window)))
        self.assertFalse(fc.title_only(None, window))


WORKSPACE = {"id": 1, "idx": 1, "output": "Virtual-1", "is_active": True, "is_focused": True, "active_window_id": 7}
OUTPUTS = {"Virtual-1": {"name": "Virtual-1", "make": "Flow", "model": "Test", "serial": None,
                         "logical": {"width": 1280, "height": 800, "transform": "Normal"}}}


def window(ident, title, column):
    return {"id": ident, "title": title, "app_id": "foot", "pid": 100 + ident, "workspace_id": 1,
            "is_focused": ident == 7, "is_floating": False, "is_urgent": False,
            "layout": {"pos_in_scrolling_layout": [column, 1], "tile_size": [600.0, 800.0]}}


def end(stream):
    """Close a client's stream. Closing flushes what is still buffered, and that raises once the client has hung
    up: the client is gone either way, and the socket is closed even when the flush fails."""
    try:
        stream.close()
    except OSError:
        pass


class FakeNiri:
    """Niri's socket: queries answered from ``self.windows``; an event stream the test writes to."""

    def __init__(self, path):
        self.windows = [window(7, "one", 1), window(8, "two", 2)]
        self.actions = []  # the actions asked for, in order
        self.action_reply = {"Ok": "Handled"}  # Niri's answer to each
        self.streams = []
        self.lock = threading.Lock()  # the streams are shared by each connection's thread and the test's
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(path)
        self.server.listen()
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(connection,), daemon=True).start()

    def handle(self, connection):
        stream = connection.makefile("rwb")
        connection.close()  # the stream keeps the socket open until it is closed
        try:
            for line in stream:
                request = json.loads(line)
                if request == "EventStream":
                    stream.write(b'{"Ok":"Handled"}\n')
                    stream.flush()
                    with self.lock:
                        self.streams.append(stream)
                    self.send({"WorkspacesChanged": {"workspaces": [WORKSPACE]}})
                    self.send({"WindowsChanged": {"windows": self.windows}})
                    return
                if isinstance(request, dict) and "Action" in request:
                    self.actions.append(request["Action"])
                    stream.write(json.dumps(self.action_reply).encode() + b"\n")
                    stream.flush()
                    continue
                answer = {"Workspaces": [WORKSPACE], "Windows": self.windows, "Outputs": OUTPUTS}[request]
                stream.write(json.dumps({"Ok": {request: answer}}).encode() + b"\n")
                stream.flush()
        except OSError:
            pass  # the client hung up before it had its answer
        end(stream)

    def send(self, event):
        with self.lock:  # so a stream is not ended between writing an event and flushing it
            for stream in list(self.streams):
                try:
                    stream.write(json.dumps(event).encode() + b"\n")
                    stream.flush()
                except OSError:
                    self.streams.remove(stream)
                    end(stream)

    def end_streams(self):
        with self.lock:
            for stream in self.streams:
                end(stream)
            self.streams = []

    def close(self):
        self.end_streams()
        self.server.close()


class FakeNiriTest(unittest.TestCase):
    def test_a_stream_whose_reader_has_gone_ends_quietly(self):
        """The controller hangs up while an event is written to its stream but not yet flushed: ending the
        stream flushes it, which fails, and the stream is closed all the same."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = str(Path(folder.name) / "niri.sock")
        niri = FakeNiri(path)
        reader = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        reader.connect(path)
        reader.sendall(b'"EventStream"\n')
        with reader.makefile("rb") as lines:
            for _ in range(3):  # Handled, then the workspaces and the windows
                lines.readline()
        reader.close()
        [stream] = niri.streams
        stream.write(b"{}\n")  # written, not yet flushed
        niri.close()
        self.assertTrue(stream.closed)


class ControllerCase(unittest.TestCase):
    """A controller on a fake Niri, and one client of it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.niri = FakeNiri(str(self.tmp / "niri.sock"))
        self.addCleanup(self.niri.close)
        for name, value in (("RECONNECT", 0.2), ("TITLE_INTERVAL", 0.3)):
            patcher = patch.object(fc, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for patcher in (patch.dict(os.environ, {"NIRI_SOCKET": str(self.tmp / "niri.sock"),
                                                "XDG_RUNTIME_DIR": str(self.tmp / "runtime"),
                                                "XDG_STATE_HOME": str(self.tmp / "state-home")}),
                        patch.object(spaces, "session_id", return_value="session")):
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.tmp / "runtime").mkdir()
        server, lock = fc.listen(self.tmp / "runtime", wait=False)
        self.first_lock = lock
        self.addCleanup(lock.close)
        self.addCleanup(server.close)
        self.controller = fc.Controller(self.tmp / "state", str(self.tmp / "niri.sock"), server)
        self.addCleanup(self.controller.close)
        self.client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.client.connect(str(fc.socket_path()))
        self.addCleanup(self.client.close)
        self.client.settimeout(0)
        self.received = b""

    def ask(self, request):
        self.client.sendall(json.dumps(request).encode() + b"\n")

    def messages(self, seconds):
        """Run the controller for ``seconds`` and return what this client received meanwhile."""
        end, timeout = time.monotonic() + seconds, 0.0
        while time.monotonic() < end:
            timeout = self.controller.turn(min(timeout, 0.02))
            try:
                self.received += self.client.recv(1 << 20)
            except BlockingIOError:
                pass
        *lines, self.received = self.received.split(b"\n")
        return [json.loads(line) for line in lines]

    def states(self, seconds):
        return [m["state"] for m in self.messages(seconds) if "state" in m]

    # What should happen is waited for, up to a deadline: a slow or busy machine must not fail a test, only one
    # where it never comes. Each wait runs the controller first, so a condition true from the start proves nothing
    # without it, and a test that must show nothing more happened looks for a short while after.
    DEADLINE = 20.0  # s of real time a wait may take: it guards against a hang, so a busy machine has room

    def wait_until(self, test, timeout=None):
        """Run the controller until ``test(messages received since)`` holds; those messages."""
        timeout = self.DEADLINE if timeout is None else timeout
        seen, end = [], time.monotonic() + timeout
        while True:
            seen += self.messages(0.02)
            if test(seen):
                return seen
            if time.monotonic() >= end:
                self.fail(f"the controller did not get there within {timeout} s; last received: {seen[-3:]}")

    def wait_for_states(self, test=bool, timeout=None):
        """Run the controller until the states received since pass ``test``; those states."""
        states = lambda seen: [m["state"] for m in seen if "state" in m]
        return states(self.wait_until(lambda seen: test(states(seen)), timeout))

    def wait_for_labels(self, labels, timeout=None):
        """The states received until one shows ``labels``."""
        return self.wait_for_states(lambda states: bool(states) and self.labels(states[-1]) == labels, timeout)

    def watching(self):
        """Watch, and run the controller until it has settled: the first state sent, Niri's first two events read
        (FakeNiri's WorkspacesChanged and WindowsChanged) and the refresh they ask for run. The messages received."""
        self.ask({"watch": True})
        return self.wait_until(lambda seen: any("state" in m for m in seen) and self.controller.stats["events"] >= 2
                               and self.controller.coalescer.due() is None)

    def labels(self, state):
        return [w["label"] for w in state["windows"]]


class ControllerTest(ControllerCase):
    def test_a_watcher_gets_the_state_then_each_change(self):
        self.ask({"watch": True})
        [state] = self.wait_for_states() + self.states(0.1)  # one state, and no second one
        self.assertEqual((self.labels(state), state["action"]), (["one", "two"], "refresh"))
        self.niri.windows = [window(7, "one", 1), window(8, "two", 2), window(9, "three", 3)]
        self.niri.send({"WindowOpenedOrChanged": {"window": self.niri.windows[-1]}})
        self.wait_for_labels(["one", "two", "three"])
        self.assertEqual(self.controller.stats["pushes"], 2)

    def test_a_refresh_asked_for_is_answered_even_unchanged(self):
        self.watching()
        self.ask({"refresh": 7})
        seen = self.wait_until(lambda seen: any("refreshed" in m for m in seen)) + self.messages(0.1)
        [message] = [m for m in seen if "state" in m]
        self.assertEqual((message["refreshed"], self.labels(message["state"])), (7, ["one", "two"]))
        # It records how long the ask waited, by its id, and says so with its counters (the smoke reads it).
        [[asked, waited]] = self.controller.answered
        self.assertEqual(asked, 7)
        self.assertTrue(0 <= waited < 1000, waited)
        self.ask({"get": "stats"})
        [reply] = [m["reply"] for m in self.wait_until(lambda seen: any("reply" in m for m in seen)) if "reply" in m]
        self.assertEqual(reply["answered"], [[7, waited]])
        refreshes = self.controller.stats["refreshes"]
        self.niri.send({"WindowLayoutsChanged": {"changes": []}})  # the next refresh answers nobody
        seen = self.wait_until(lambda _: self.controller.stats["refreshes"] > refreshes) + self.messages(0.1)
        self.assertEqual([m for m in seen if "refreshed" in m], [])
        self.assertEqual(len(self.controller.answered), 1)  # and records nothing for a refresh nobody asked for

    def test_an_unchanged_state_is_not_pushed_again(self):
        self.watching()
        refreshes, pushes = self.controller.stats["refreshes"], self.controller.stats["pushes"]
        self.niri.send({"WindowLayoutsChanged": {"changes": []}})  # a refresh, and nothing changed
        seen = self.wait_until(lambda _: self.controller.stats["refreshes"] > refreshes) + self.messages(0.1)
        self.assertEqual(([m for m in seen if "state" in m], self.controller.stats["pushes"]), ([], pushes))

    def test_forwarded_events_reach_watchers(self):
        self.watching()
        self.niri.send({"WindowFocusChanged": {"id": 8}})
        self.niri.send({"OverviewOpenedOrClosed": {"is_open": True}})
        self.niri.send({"KeyboardLayoutSwitched": {"idx": 1}})
        seen = self.wait_until(lambda seen: sum("event" in m for m in seen) >= 2)
        seen += self.messages(0.1)  # and nothing for the third, sent after them
        events = [m["event"] for m in seen if "event" in m]
        self.assertEqual([next(iter(e)) for e in events], ["WindowFocusChanged", "OverviewOpenedOrClosed"])

    def test_an_action_holding_the_lock_is_waited_for_never_blocked_on_nor_spun_on(self):
        self.watching()
        refreshes = self.controller.stats["refreshes"]
        with (self.tmp / "state" / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.ask({"refresh": 1})
            self.ask({"get": "observe"})
            end, timeout = time.monotonic() + 0.5, 0.0
            while time.monotonic() < end:  # the loop as it runs: each turn waits as long as the last one said
                timeout = self.controller.turn(timeout)
            self.assertEqual(self.controller.stats["refreshes"], refreshes)
            self.assertTrue(1 <= self.controller.stats["busy"] <= 2 * (0.5 / fc.BUSY_RETRY + 1),
                            self.controller.stats["busy"])
        self.wait_until(lambda _: self.controller.stats["refreshes"] > refreshes)
        self.messages(0.1)
        self.assertEqual(self.controller.stats["refreshes"], refreshes + 1)

    def test_desktop_names_are_read_afresh_for_each_refresh(self):
        with patch.object(spaces.app_name, "cache_clear") as clear:
            self.wait_until(lambda _: self.controller.stats["refreshes"] >= 1)
        self.assertGreaterEqual(clear.call_count, 1)

    def test_a_focus_timestamp_does_not_make_the_next_title_change_structural(self):
        self.watching()
        events = self.controller.stats["events"]
        stamp = {"secs": 9, "nanos": 1}
        self.niri.send({"WindowFocusTimestampChanged": {"id": 7, "focus_timestamp": stamp}})
        self.niri.windows[0] = {**self.niri.windows[0], "title": "renamed", "focus_timestamp": stamp}
        self.niri.send({"WindowOpenedOrChanged": {"window": self.niri.windows[0]}})
        self.wait_until(lambda _: self.controller.stats["events"] >= events + 2)
        self.assertEqual(self.controller.stats["title_only"], 1)

    def test_a_client_that_floods_is_dropped(self):
        flood = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        flood.connect(str(fc.socket_path()))
        self.addCleanup(flood.close)

        def send():
            try:
                flood.sendall(b"x" * (fc.INBOX_LIMIT + 65536))
            except OSError:
                pass  # dropped part-way: the point

        sender = threading.Thread(target=send)
        sender.start()
        self.wait_until(lambda _: not sender.is_alive())  # its sendall ends when the controller drops it
        self.messages(0.05)
        sender.join(timeout=5)
        self.assertEqual(len(self.controller.clients), 1)  # only this test's quiet client is left
        flood.settimeout(1)
        try:
            self.assertEqual(flood.recv(10), b"")
        except ConnectionResetError:
            pass

    def test_layers_to_reshape_go_to_a_process_of_their_own_once(self):
        state = {"pins": [], "windows": [], "action": "refresh", "reshape_due": True}
        process = unittest.mock.Mock()
        process.poll.return_value = None
        with patch.object(spaces, "run_locked", return_value=state) as run, \
             patch.object(fc.subprocess, "Popen", return_value=process) as popen:
            self.controller.refresh(time.monotonic())
            self.controller.refresh(time.monotonic())
        self.assertEqual(run.call_args.kwargs["reshape"], False)
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], ["flow-spaces", "refresh"])
        process.poll.return_value = 0  # it finished: the next display turn reshapes again
        with patch.object(spaces, "run_locked", return_value=state), \
             patch.object(fc.subprocess, "Popen", return_value=process) as popen:
            self.controller.step(time.monotonic())
            self.controller.refresh(time.monotonic())
        popen.assert_called_once()

    def test_a_failing_refresh_is_an_error_state_and_the_loop_goes_on(self):
        self.watching()
        with patch.object(spaces, "run_locked", side_effect=TypeError("a bug")), \
             patch("sys.stderr", new_callable=io.StringIO):
            self.ask({"refresh": 5})
            seen = self.wait_until(lambda seen: any(m.get("refreshed") == 5 for m in seen))
            self.assertIn("TypeError", next(m for m in seen if m.get("refreshed") == 5)["state"]["error"])
            self.messages(fc.MIN_INTERVAL + 0.3)  # not tried again while nothing asks: a retry would come by now
            self.assertEqual(self.controller.stats["failures"], 1)
        self.niri.send({"WindowLayoutsChanged": {"changes": []}})
        self.wait_for_labels(["one", "two"])

    def test_observe_is_answered_fresh_and_writes_nothing(self):
        self.ask({"get": "observe"})
        seen = self.wait_until(lambda seen: any("reply" in m for m in seen)) + self.messages(0.1)
        [reply] = [m["reply"] for m in seen if "reply" in m]
        self.assertEqual((self.labels(reply), reply["action"]), (["one", "two"], "observe"))

    def test_ask_answers_one_request_for_the_platform_api(self):
        answer = {}
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(self.tmp / "runtime")}):
            asking = threading.Thread(target=lambda: answer.update(fc.ask({"get": "observe"})))
            asking.start()
            self.wait_until(lambda _: not asking.is_alive())
            asking.join(timeout=5)
        self.assertEqual((self.labels(answer), answer["action"]), (["one", "two"], "observe"))
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(self.tmp / "nowhere")}), self.assertRaises(OSError):
            fc.ask({"get": "observe"})

    def test_a_malformed_niri_event_is_logged_and_the_loop_goes_on(self):
        self.watching()
        with patch("sys.stderr", new_callable=io.StringIO):
            self.niri.send({"WindowOpenedOrChanged": {"window": 5}})
            self.niri.windows = [window(7, "one", 1), window(8, "two", 2), window(9, "three", 3)]
            self.niri.send({"WindowOpenedOrChanged": {"window": self.niri.windows[-1]}})
            self.wait_for_labels(["one", "two", "three"])
        self.assertEqual(self.controller.stats["failures"], 1)

    def test_every_observer_is_answered_when_one_has_gone(self):
        class Gone:
            """A client connection whose reader has gone: every send fails."""
            def __init__(self, connection):
                self.connection = connection
            def fileno(self):
                return self.connection.fileno()
            def send(self, data):
                raise BrokenPipeError
            def close(self):
                self.connection.close()

        ours, theirs = socket.socketpair()
        self.addCleanup(theirs.close)
        gone = fc.Client(Gone(ours))
        self.controller.clients.append(gone)
        self.controller.selector.register(gone.connection, fc.selectors.EVENT_READ, gone)
        self.controller.observers.append(gone)
        self.ask({"get": "observe"})
        seen = self.wait_until(lambda seen: any("reply" in m for m in seen)) + self.messages(0.1)
        replies = [m for m in seen if "reply" in m]
        self.assertEqual(len(replies), 1)
        self.assertNotIn(gone, self.controller.clients)

    def test_a_client_that_stops_reading_is_dropped(self):
        self.ask({"watch": True})
        with patch.object(fc, "OUTBOX_LIMIT", 64):
            # The state it sends this client once it reads the watch, after its first refresh, is more than the
            # outbox holds: the client is dropped then.
            self.wait_until(lambda _: self.controller.stats["refreshes"] >= 1)
            self.messages(0.1)
        self.assertEqual(self.controller.clients, [])

    def test_it_counts_how_soon_its_first_watcher_came_not_other_clients(self):
        self.messages(0.1)  # this test's client, connected in setUp, only connected
        self.assertIsNone(self.controller.stats["first_watcher_ms"])
        self.ask({"get": "stats"})
        self.messages(0.1)
        self.assertIsNone(self.controller.stats["first_watcher_ms"])  # asking for stats is not watching
        self.ask({"watch": True})
        self.wait_until(lambda _: self.controller.stats["first_watcher_ms"] is not None)
        first = self.controller.stats["first_watcher_ms"]
        self.assertIsInstance(first, int)
        self.ask({"watch": True})
        self.messages(0.1)
        self.assertEqual(self.controller.stats["first_watcher_ms"], first)  # only the first counts

    def test_a_second_controller_waits_until_the_first_has_gone(self):
        taken = []
        with patch("sys.stderr", new_callable=io.StringIO):
            waiting = threading.Thread(target=lambda: taken.append(fc.listen(self.tmp / "runtime")))
            waiting.start()
            time.sleep(0.3)
            self.assertEqual(taken, [])  # it waits while this controller holds the lock
            self.controller.server.close()
            self.first_lock.close()
            waiting.join(timeout=5)
        server, lock = taken[0]
        self.addCleanup(lock.close)
        self.addCleanup(server.close)
        self.assertTrue(fc.socket_path().exists())

    def test_one_controller_per_runtime_folder_and_flow_state(self):
        self.assertEqual(fc.listen(self.tmp / "runtime", wait=False), (None, None))
        with patch.dict(os.environ, {"XDG_STATE_HOME": str(self.tmp / "other-state")}):
            server, lock = fc.listen(self.tmp / "runtime", wait=False)  # a development shell's own state
            self.assertIsNotNone(server)
            server.close()
            lock.close()



class Clock:
    """The controller's clock in a ClockedCase: ``monotonic()`` moves only as the test runs the loop, so when
    something comes, measured on it, does not depend on how busy the machine is. Everything else is ``time``'s."""

    def __init__(self, now):
        self.now = now

    def monotonic(self):
        return self.now

    def __getattr__(self, name):
        return getattr(time, name)


class ClockedCase(ControllerCase):
    """A controller on a ``Clock`` of its own, moved STEP at a time as the test runs the loop: for tests of when
    things happen. What should happen is still waited for up to a deadline in real time (the fake Niri answers from
    a thread of its own); what should not is watched for a stretch of the controller's clock."""

    STEP = 0.01
    # Real time only guards against a hang here: what is waited for comes on the controller's clock, a STEP per
    # turn, and a turn takes longer in real time the busier the machine.
    DEADLINE = 60.0
    # On the controller's clock, though, what is waited for must come soon: it moves however long the wait, and
    # given long enough something else (the stream reconnected, a safety refresh) could meet the condition.
    WITHIN = 5.0

    def setUp(self):
        super().setUp()
        self.clock = Clock(time.monotonic())  # the controller was made on the real clock: start from there
        patcher = patch.object(fc, "time", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.refreshed = []  # when each refresh ran, on the controller's clock
        refresh = self.controller.refresh

        def recorded(now):
            ran = refresh(now)
            if ran:
                self.refreshed.append(now)
            return ran
        self.controller.refresh = recorded

    def wait_until(self, test, timeout=None, within=None):
        """As ControllerCase's, and within ``within`` (WITHIN) s of the controller's clock."""
        within, start = self.WITHIN if within is None else within, self.clock.now

        def soon(seen):
            if test(seen):
                return True
            if self.clock.now - start > within:
                self.fail(f"not within {within} s of the controller's clock; last received: {seen[-3:]}")
            return False
        return super().wait_until(soon, timeout)

    def messages(self, seconds):
        """Run the controller for ``seconds`` of its clock, a STEP at a time: each turn reads what has arrived and
        does what is due at the clock's time. What this client received meanwhile."""
        end = self.clock.now + seconds - 1e-9
        while self.clock.now < end:
            self.controller.turn(0.001)
            self.clock.now += self.STEP
            try:
                self.received += self.client.recv(1 << 20)
            except BlockingIOError:
                pass
        *lines, self.received = self.received.split(b"\n")
        return [json.loads(line) for line in lines]


class TimingTest(ClockedCase):
    """When the controller refreshes, on its own clock."""

    def test_a_title_change_shows_at_once_then_at_most_once_an_interval(self):
        self.watching()
        self.messages(fc.TITLE_INTERVAL + self.STEP)  # an interval since the last refresh
        refreshes, seen, started = self.controller.stats["refreshes"], [], self.clock.now
        for index in range(12):  # a title every 0.05 s for 0.6 s
            self.niri.windows[0] = {**self.niri.windows[0], "title": f"title {index}"}
            self.niri.send({"WindowOpenedOrChanged": {"window": self.niri.windows[0]}})
            seen += [(round(self.clock.now - started, 3), self.labels(s)[0]) for s in self.states(0.05)]
        seen += [(round(self.clock.now - started, 3), self.labels(s)[0]) for s in self.states(fc.TITLE_INTERVAL + 0.1)]
        self.assertEqual(self.controller.stats["title_only"], 12)
        self.assertEqual(seen[0], (0.05, "title 0"))  # the first title at once: in the first 0.05 s
        self.assertEqual(seen[-1][1], "title 11")  # the last one within an interval of the stream's end
        # At most one refresh an interval: 0.6 s / 0.3 s, plus the first and the last; never two sooner.
        self.assertLessEqual(self.controller.stats["refreshes"] - refreshes, 4)
        times = [when for when in self.refreshed if when >= started]
        self.assertGreaterEqual(min(b - a for a, b in zip(times, times[1:])), fc.TITLE_INTERVAL - 1e-9, times)

    def test_a_refresh_asked_for_skips_the_minimum_interval(self):
        self.watching()
        refreshes = self.controller.stats["refreshes"]
        self.niri.send({"WindowLayoutsChanged": {"changes": []}})
        self.wait_until(lambda _: self.controller.stats["refreshes"] > refreshes)  # a refresh for the event has just run
        self.ask({"refresh": 3})
        asked = self.clock.now
        self.wait_until(lambda seen: any(m.get("refreshed") == 3 for m in seen))
        self.assertLessEqual(self.refreshed[-1] - asked, self.STEP + 1e-9)  # at once, not MIN_INTERVAL later

    def test_each_ask_answered_records_how_long_it_waited_there(self):
        run = self.controller.run

        def taking_a_while(op):  # each refresh that runs takes 30 ms of the controller's clock
            result = run(op)
            if op == "refresh" and result is not None:
                self.clock.now += 0.03
            return result
        self.controller.run = taking_a_while
        self.watching()
        self.wait_until(lambda _: self.controller.stats["refreshes"] >= 1)
        self.messages(0.1)
        before = len(self.controller.answered)
        with (self.tmp / "state" / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # an action holds Flow's locks: the asks wait
            first = self.clock.now
            self.ask({"refresh": 7})
            self.messages(0.1)
            second = self.clock.now
            self.ask({"refresh": 8})  # asked again before the answer: each ask keeps its own wait
            self.messages(0.2)
        self.wait_until(lambda seen: any(m.get("refreshed") == 8 for m in seen))
        answered = self.refreshed[-1] + 0.03  # when the refresh that answered them had run
        waits = list(self.controller.answered)[before:]
        self.assertEqual([asked for asked, _ in waits], [7, 8])
        for (asked, waited), since in zip(waits, (first, second)):
            self.assertAlmostEqual(waited, (answered - since) * 1000, delta=self.STEP * 1000 + 0.1, msg=asked)
        self.assertGreaterEqual(waits[0][1], 300)  # the lock was held 0.3 s after the first ask
        self.ask({"refresh": 9})  # a later ask is answered alone: the earlier ones are not recorded again
        self.wait_until(lambda seen: any(m.get("refreshed") == 9 for m in seen))
        self.assertEqual([asked for asked, _ in list(self.controller.answered)[before:]], [7, 8, 9])

    def test_the_stream_is_reconnected_and_refreshed_after(self):
        self.watching()
        self.niri.end_streams()
        self.messages(fc.RECONNECT / 2)
        self.assertIsNone(self.controller.stream)  # not before RECONNECT
        self.niri.windows = [window(7, "renamed", 1), window(8, "two", 2)]
        self.wait_for_labels(["renamed", "two"])
        self.assertIsNotNone(self.controller.stream)



class ResizeSettleTest(ClockedCase):
    """A Group app resized by something other than Flow (a drag with the mouse): settled once its size stops changing."""

    GROUP = {"pins": [], "windows": [], "action": "refresh",
             "spaces": [{"id": 7, "group_id": "g", "group_layout": "side-by-side", "members": [{"id": 7}, {"id": 8}]}]}

    def setUp(self):
        super().setUp()
        patcher = patch.object(spaces, "run_locked", side_effect=lambda *a, **k: json.loads(json.dumps(self.state)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.state = self.GROUP
        self.started = []  # the settle processes started: their command lines
        self.answer = b'{"pins": []}'  # what a settle prints
        self.running = False

        def popen(args, stdin=None, stdout=None):
            self.started.append(args)
            stdout.write(self.answer)
            process = unittest.mock.Mock()
            process.poll.side_effect = lambda: None if self.running else 0
            return process
        patcher = patch.object(fc.subprocess, "Popen", side_effect=popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def settled(self):
        """The settles started: the window each names and where the Group's apps were before."""
        return [(str(json.loads(args[2])["window"]), json.loads(args[2])["before"]) for args in self.started]

    def width(self, ident, px):
        self.niri.send({"WindowLayoutsChanged": {"changes": [[ident, {"pos_in_scrolling_layout": [1, 1],
                                                                       "tile_size": [float(px), 800.0]}]]}})

    def drag(self, ident, widths, gap):
        """A drag: one size every ``gap`` s of the controller's clock. When the last size came."""
        for px in widths:
            self.width(ident, px)
            self.messages(gap)
        return self.clock.now - gap

    def test_a_drag_is_settled_once_its_size_has_stopped_changing(self):
        self.watching()
        last = self.drag(7, range(606, 700, 6), 0.02)
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.settled(), [("7", {"7": [600.0, 800.0], "8": [600.0, 800.0]})])
        settled = self.clock.now
        self.assertGreaterEqual(settled - last, fc.RESIZE_QUIET - self.STEP)
        self.assertLessEqual(settled - last, fc.RESIZE_QUIET + 0.1)
        self.messages(1.0)
        self.assertEqual(len(self.started), 1)  # once

    def test_the_loop_sleeps_until_the_refresh_a_drag_waits_for(self):
        """A settle waits for the refresh its resize asked for, which can come up to MIN_INTERVAL after the last one:
        until then the loop sleeps, rather than turning without a pause from RESIZE_QUIET on."""
        self.watching()  # a refresh has just run
        self.width(7, 650)
        self.messages(0.01)
        refresh = self.controller.coalescer.due()
        self.assertIsNotNone(refresh)
        self.assertGreater(refresh, self.controller.resized_at + fc.RESIZE_QUIET)  # the case at hand
        self.assertGreaterEqual(self.controller.settle_due(), refresh)
        self.assertGreater(self.controller.next_deadline(), self.clock.now + fc.RESIZE_QUIET)
        self.wait_until(lambda _: self.started)

    def test_a_slow_drag_is_not_settled_while_its_size_keeps_changing(self):
        self.watching()
        last = self.drag(8, range(606, 680, 6), fc.RESIZE_QUIET - 0.05)  # a cell every quarter of a second
        self.assertEqual(self.started, [])
        self.wait_until(lambda _: self.started)
        self.assertGreaterEqual(self.clock.now - last, fc.RESIZE_QUIET - self.STEP)
        self.assertEqual(self.settled(), [("8", {"7": [600.0, 800.0], "8": [600.0, 800.0]})])

    def test_a_drag_is_not_settled_while_the_shell_says_input_is_not_still(self):
        # A slow vertical drag: a terminal's height moves a line at a time, longer apart than RESIZE_QUIET, while
        # the pointer keeps moving.
        self.watching()
        self.ask({"input_idle": False})
        last = self.drag(7, (620, 640, 660), fc.RESIZE_QUIET + 0.2)
        self.messages(1.0)
        self.assertEqual(self.started, [])
        self.ask({"input_idle": True})  # the button released, and the pointer still for RESIZE_QUIET
        said = self.clock.now
        self.wait_until(lambda _: self.started)
        self.assertLessEqual(self.clock.now - said, 0.1)
        self.assertEqual(self.settled(), [("7", {"7": [600.0, 800.0], "8": [600.0, 800.0]})])
        # Input still while sizes still change: the quiet timer still holds it off.
        self.started.clear()
        last = self.drag(8, range(606, 680, 6), fc.RESIZE_QUIET - 0.05)
        self.assertEqual(self.started, [])
        self.wait_until(lambda _: self.started)
        self.assertGreaterEqual(self.clock.now - last, fc.RESIZE_QUIET - self.STEP)

    def test_a_shell_that_goes_while_input_is_busy_holds_nothing_up(self):
        self.watching()
        shell = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(shell.close)
        shell.connect(str(fc.socket_path()))
        shell.sendall(b'{"watch": true, "input_idle": false}\n')
        self.drag(7, (650,), 0.02)
        self.messages(fc.RESIZE_QUIET + 0.5)
        self.assertEqual(self.started, [])
        shell.close()
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.settled(), [("7", {"7": [600.0, 800.0], "8": [600.0, 800.0]})])

    def test_sizes_a_flow_action_changes_are_its_own(self):
        self.watching()
        self.controller.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.controller.state_dir / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.drag(7, (650, 700), 0.02)
            self.messages(0.5)
        self.messages(fc.RESIZE_QUIET + 0.5)
        self.assertEqual(self.started, [])
        # A drag waiting to be settled when a Flow action changes sizes: the action saves what it makes.
        self.drag(8, (650,), 0.02)
        with (self.controller.state_dir / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.drag(7, (606,), 0.02)
        self.messages(fc.AFTERGLOW + 0.1)  # past the action's late commits
        self.assertEqual(self.started, [])
        self.drag(8, (700, 640), 0.02)  # and the next drag is measured from where the last left the apps
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.settled(), [("8", {"7": [606.0, 800.0], "8": [650.0, 800.0]})])

    def test_only_group_apps_sizes_are_watched(self):
        """A window in no Group resized while a Flow action runs (a Layer it shapes) doesn't drop a Group app's drag
        waiting to be settled."""
        self.watching()
        self.controller.niri.windows[9] = {"id": 9, "layout": {"tile_size": [500.0, 800.0]}}
        self.drag(8, (650,), 0.02)
        self.controller.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.controller.state_dir / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.width(9, 520)
            self.messages(0.02)
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.settled(), [("8", {"7": [600.0, 800.0], "8": [600.0, 800.0]})])

    def test_windows_in_no_group_and_unchanged_sizes_are_let_go(self):
        self.watching()
        self.state = {**self.GROUP, "spaces": [{"id": 9, "group_id": None, "members": [{"id": 7}]}]}
        self.drag(7, (650,), 0.02)
        self.messages(fc.RESIZE_QUIET + 0.5)
        self.state = self.GROUP
        self.width(8, 600)  # the size it had: nothing changed
        self.niri.send({"WindowLayoutsChanged": {"changes": [[8, {"pos_in_scrolling_layout": [2, 1]}]]}})
        self.messages(fc.RESIZE_QUIET + 0.5)
        self.assertEqual(self.started, [])
        # A window's first size (one just opened, with none before it): Niri placed it, nobody resized it.
        self.controller.niri.windows[8].pop("layout", None)
        self.width(8, 650)
        self.messages(fc.RESIZE_QUIET + 0.5)
        self.assertEqual(self.started, [])

    # Whose resize: one that comes just after a Flow action changed sizes is the app's own, the action's late end.

    def own(self):
        """Whether each settle started says the app changed its own size."""
        return [json.loads(args[2]).get("own", False) for args in self.started]

    def flow_action(self, ident, px):
        """A Flow action that changes an app's size with the locks held, as recovery or Taller does."""
        self.controller.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.controller.state_dir / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.width(ident, px)
            self.messages(0.02)

    def test_a_size_an_app_commits_just_after_a_flow_action_puts_the_saved_sizes_back(self):
        """Chromium commits a height recovery asked for about half a second later, after recovery let go of the
        locks: the app's own change, so the settle puts the saved sizes back and counts it apart from drags."""
        self.watching()
        self.flow_action(7, 640)
        self.messages(0.4)
        self.width(7, 660)
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.settled(), [("7", {"7": [640.0, 800.0], "8": [600.0, 800.0]})])
        self.assertEqual(self.own(), [True])
        self.assertEqual((self.controller.stats["own_put_backs"], self.controller.stats["settles"]), (1, 0))
        gaps = self.controller.stats["own_gaps_ms"]
        self.assertEqual(len(gaps), 1, gaps)
        # From the let-go, which the controller sees within BUSY_RETRY of it.
        self.assertTrue(1000 * (0.4 - fc.BUSY_RETRY) <= gaps[0] <= 1000 * (0.4 + 2 * self.STEP), gaps)

    def test_the_afterglow_counts_from_the_let_go_not_the_last_size(self):
        """An action may hold the locks for seconds after its last size (Taller waits for the apps), and recovery
        its own lock: an app's commit soon after either lets go is its own, however long ago the last size was."""
        import restore
        self.watching()
        self.controller.state_dir.mkdir(parents=True, exist_ok=True)
        for name, paths in (("an action", ["session.lock"]), ("recovery", ["session.lock", "recovery"])):
            with self.subTest(name):
                self.started.clear()
                self.wait_until(lambda _: self.controller.settler is None)
                locks = [(restore.recovery_marker().with_suffix(".lock") if path == "recovery"
                          else self.controller.state_dir / path).open("a") for path in paths]
                for lock in locks:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                self.width(7, 600 + 10 * len(paths))
                self.messages(0.02)
                early = locks[:-1]  # recovery lets go of Flow's locks after its checks, and holds its own
                for lock in early:
                    lock.close()
                self.messages(2 * fc.AFTERGLOW)  # still holding on, past the afterglow of its last size
                locks[-1].close()
                self.messages(0.5)
                self.width(7, 640 + 10 * len(paths))
                self.wait_until(lambda _: self.started)
                self.assertEqual(self.own(), [True])
                self.messages(fc.OWN_WINDOW)

    def test_a_commit_before_the_controller_looks_again_counts_the_let_go_as_now(self):
        self.watching()
        self.controller.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.controller.state_dir / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.width(7, 610)
            self.messages(2 * fc.AFTERGLOW)
        self.width(7, 640)  # at once, before the controller looks at the locks again
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.own(), [True])

    def test_the_input_says_nothing_of_whose_resize_it_is(self):
        """A key may have started the action (Taller), and the user may touch the pointer while recovery runs: the
        late commit is still the app's own."""
        self.watching()
        for name, before, during in (("a key started the action", [False, True], []),
                                     ("the pointer moved just after the commit", [], [False, True]),
                                     ("input busy throughout, still only after", [False], [True])):
            with self.subTest(name):
                self.started.clear()
                self.wait_until(lambda _: self.controller.settler is None)
                for idle in before:
                    self.ask({"input_idle": idle})
                    self.messages(0.05)
                self.flow_action(7, 600 + len(name))
                self.messages(0.3)
                self.width(7, 640 + len(name))
                self.messages(0.1)
                for idle in during:
                    self.ask({"input_idle": idle})
                    self.messages(0.05)
                self.wait_until(lambda _: self.started)
                self.assertEqual(self.own(), [True])
                self.messages(fc.OWN_WINDOW)  # the next subtest's put-back is not held back by this one's

    def test_a_size_long_after_a_flow_action_or_with_none_is_a_hands(self):
        self.watching()
        self.drag(7, (650,), 0.02)  # no Flow action has changed a size yet
        self.wait_until(lambda _: self.started)
        self.wait_until(lambda _: self.controller.settler is None)
        self.messages(fc.AFTERGLOW + 0.1)  # the settle's own afterglow over
        self.started.clear()
        self.flow_action(8, 640)
        self.messages(fc.AFTERGLOW + 0.1)
        self.drag(7, (700,), 0.02)
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.own(), [False])
        self.assertEqual(self.controller.stats["own_put_backs"], 0)

    def test_a_late_commit_of_an_app_recovery_reopened_is_its_own(self):
        """Recovery reopens the apps (new windows) and sizes them with the locks held, when no refresh can run, so the
        last state has them in no Group yet. Its late commit, after the refresh, is still the app's own."""
        self.watching()
        self.controller.niri.windows[9] = {"id": 9, "layout": {"tile_size": [500.0, 800.0]}}
        self.flow_action(9, 520)
        self.state = {**self.GROUP, "spaces": [{"id": 9, "group_id": "g", "group_layout": "stack",
                                                "members": [{"id": 9}, {"id": 7}]}]}
        self.wait_until(lambda _: (self.controller.last_state or {}).get("spaces") == self.state["spaces"])
        self.width(9, 540)
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.own(), [True])

    def test_a_size_that_changes_while_recovery_runs_is_put_back_once_it_is_done(self):
        """Recovery takes Flow's locks only for its checks, so the sizes Niri gives its apps, and their late commits,
        come with the locks free. Each is the apps' own, and settled only once recovery is done: a put-back on the way
        would look to recovery's checks like a change of the user's."""
        import restore
        self.watching()
        with restore.recovery_marker().with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.width(7, 640)  # recovery's height, its locks free
            self.messages(fc.AFTERGLOW + 1.0)
            self.width(7, 660)  # an app's late commit, long after: still while recovery runs
            self.messages(fc.AFTERGLOW + 1.0)
            self.assertEqual(self.started, [])
            self.assertGreater(self.controller.settle_due(), self.clock.now)  # asked again later, not at once
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.own(), [True])
        gaps = self.controller.stats["own_gaps_ms"]
        self.assertEqual(len(gaps), 1, gaps)
        self.assertLessEqual(gaps[0], 1000 * self.STEP)

    def test_a_resize_that_goes_on_past_the_afterglow_is_a_hands(self):
        """A drag begun just after a Flow action, its sizes still changing after AFTERGLOW."""
        self.watching()
        self.flow_action(8, 640)
        self.drag(7, range(606, 700, 6), 0.1)  # 1.5 s of sizes
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.own(), [False])

    def test_a_drag_flow_niri_reports_just_after_an_action_is_a_hands(self):
        self.watching()
        self.flow_action(8, 640)
        self.edged(7, 600, self.LEFT)
        self.edged(7, 620, self.LEFT)
        self.edged(7, 620, None)
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.own(), [False])
        self.assertEqual(self.edges_of(self.started[0]), {"7": self.LEFT})

    def test_a_settles_late_commits_are_its_own(self):
        """A drag's settle asks for sizes too, and the app commits late after it as after any action."""
        self.watching()
        self.drag(7, (650,), 0.02)
        self.wait_until(lambda _: self.started)
        self.wait_until(lambda _: self.controller.settler is None)
        self.width(8, 560)
        self.wait_until(lambda _: len(self.started) == 2)
        self.assertEqual(self.own(), [False, True])

    def test_a_size_while_recovery_runs_just_after_a_settle_is_its_apps_own_whatever_the_input(self):
        """The input counts only after a settle: recovery that starts just after one is not the next drag."""
        import restore
        self.watching()
        self.drag(7, (650,), 0.02)
        self.wait_until(lambda _: self.started)
        self.wait_until(lambda _: self.controller.settler is None)
        with restore.recovery_marker().with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.ask({"input_idle": False})  # the user moves the pointer while recovery runs
            self.width(8, 560)
            self.messages(0.1)
            self.ask({"input_idle": True})
            self.messages(0.5)
        self.wait_until(lambda _: len(self.started) == 2)
        self.assertEqual(self.own(), [False, True])

    def test_a_drag_just_after_a_settle_is_a_hands(self):
        """A settle follows a drag, and the next drag may start at once: a change with the input busy after a settle
        is that drag, even when its last size comes once the input is still."""
        self.watching()
        self.drag(7, (650,), 0.02)
        self.wait_until(lambda _: self.started)
        self.wait_until(lambda _: self.controller.settler is None)
        self.ask({"input_idle": False})
        self.drag(8, (640,), 0.02)
        self.ask({"input_idle": True})
        self.messages(0.05)
        self.drag(8, (660,), 0.02)  # within AFTERGLOW of the settle, the input still
        self.wait_until(lambda _: len(self.started) == 2)
        self.assertEqual(self.own(), [False, False])
        # The next resize waiting to be settled starts untouched: the second settle's late commit is its own.
        self.wait_until(lambda _: self.controller.settler is None)
        self.width(7, 610)
        self.wait_until(lambda _: len(self.started) == 3)
        self.assertEqual(self.own(), [False, False, True])

    def test_an_app_that_keeps_changing_its_own_size_is_not_fought(self):
        self.watching()
        self.flow_action(7, 610)
        first = self.clock.now
        for px in range(fc.OWN_PUT_BACKS + 1):
            self.wait_until(lambda _: self.controller.settler is None)
            self.width(7, 650 + px)  # within AFTERGLOW of the action, then of each put-back's end
            self.messages(fc.RESIZE_QUIET + 0.2)
        self.assertEqual(self.own(), [True] * fc.OWN_PUT_BACKS)
        self.assertEqual(self.controller.stats["own_resizes_kept"], 1)
        self.assertLess(self.clock.now - first, fc.OWN_WINDOW)
        # Once OWN_WINDOW has gone by since the first put-back, its sizes are put back again after the next action.
        self.messages(fc.OWN_WINDOW - (self.clock.now - first) + 1.0)
        self.flow_action(7, 620)
        self.width(7, 700)
        self.wait_until(lambda _: len(self.started) > fc.OWN_PUT_BACKS)
        self.assertEqual(self.own(), [True] * (fc.OWN_PUT_BACKS + 1))

    def test_the_put_back_limit_is_each_groups_own(self):
        self.watching()
        self.controller.niri.windows[9] = {"id": 9, "layout": {"tile_size": [500.0, 800.0]}}
        self.state = {**self.GROUP, "spaces": [*self.GROUP["spaces"], {"id": 9, "group_id": "h",
                                                                        "group_layout": "stack",
                                                                        "members": [{"id": 9}]}]}
        for px in range(fc.OWN_PUT_BACKS):
            self.wait_until(lambda _: self.controller.settler is None)
            self.flow_action(7, 610 + px)
            self.width(7, 650 + px)
            self.wait_until(lambda _: len(self.started) == px + 1)
        self.wait_until(lambda _: self.controller.settler is None)
        self.flow_action(9, 520)  # another Group's app, within OWN_WINDOW of the first Group's put-backs
        self.width(9, 540)
        self.wait_until(lambda _: len(self.started) == fc.OWN_PUT_BACKS + 1)
        self.assertEqual(self.own(), [True] * (fc.OWN_PUT_BACKS + 1))
        self.assertEqual(json.loads(self.started[-1][2])["window"], 9)

    def test_with_no_runtime_folder_a_resize_is_still_settled(self):
        """No recovery can run without one (its lock lives there): nothing is held back for it."""
        self.watching()
        with patch.dict(os.environ):
            os.environ.pop("XDG_RUNTIME_DIR")
            self.drag(7, (650,), 0.02)
            self.wait_until(lambda _: self.started)
        self.assertEqual(self.own(), [False])

    # Flow's Niri (patches/niri-resize-edges.patch) reports the edges a drag holds, from its start to its end.

    LEFT = {"top": False, "bottom": False, "left": True, "right": False}

    def edged(self, ident, px, edges):
        """A layout from Flow's Niri: ``edges`` while a drag resizes the window, None otherwise."""
        self.niri.send({"WindowLayoutsChanged": {"changes": [[ident, {
            "pos_in_scrolling_layout": [1, 1], "tile_size": [float(px), 800.0], "interactive_resize_edges": edges}]]}})

    def edges_of(self, args):
        return json.loads(args[2]).get("edges")

    def test_with_flow_niri_a_drag_is_settled_once_it_ends_whatever_the_input(self):
        """While Niri says a drag goes on, nothing is settled however long sizes and input are still (the button held
        with the pointer at rest); once it ends, the settle comes RESIZE_QUIET after the last size, though the shell
        says input is busy (the pointer moving on), and it carries the edge the drag held."""
        self.watching()
        self.ask({"input_idle": True})
        self.edged(7, 600, self.LEFT)  # the drag begins: no size has changed yet
        for px in (620, 640):
            self.edged(7, px, self.LEFT)
            self.messages(0.02)
        self.messages(fc.RESIZE_QUIET + 1.0)
        self.assertEqual(self.started, [])
        self.ask({"input_idle": False})
        self.edged(7, 640, None)  # the button released
        ended = self.clock.now
        self.edged(7, 646, None)  # the app's last commit, after the end
        last = self.clock.now
        self.wait_until(lambda _: self.started)
        self.assertGreaterEqual(self.clock.now - last, fc.RESIZE_QUIET - self.STEP)
        self.assertLessEqual(self.clock.now - ended, fc.RESIZE_QUIET + 0.1)
        self.assertEqual(self.settled(), [("7", {"7": [600.0, 800.0], "8": [600.0, 800.0]})])
        self.assertEqual(self.edges_of(self.started[0]), {"7": self.LEFT})
        # The next resize of the same app, made some other way than a drag, carries no edges.
        self.started.clear()
        self.wait_until(lambda _: self.controller.settler is None)  # a size during a settle is the settle's
        self.edged(7, 660, None)
        self.wait_until(lambda _: self.started)
        self.assertIsNone(self.edges_of(self.started[0]))

    def test_with_flow_niri_the_settle_waits_for_the_apps_last_commits_after_a_drag_held_still(self):
        """The button held still before it comes up: the drag's sizes are long quiet when it ends, and the settle still
        waits RESIZE_QUIET after the end, the time in which the app's last commits are the drag's (a slow app's)."""
        self.watching()
        self.edged(7, 600, self.LEFT)
        self.edged(7, 640, self.LEFT)
        self.messages(1.0)
        self.edged(7, 640, None)
        ended = self.clock.now
        self.wait_until(lambda _: self.started)
        self.assertGreaterEqual(self.clock.now - ended, fc.RESIZE_QUIET - self.STEP)
        self.assertEqual(self.edges_of(self.started[0]), {"7": self.LEFT})

    def test_a_flow_action_drops_the_edges_of_a_drag_waiting_to_be_settled(self):
        """A drag that ends and a Flow action that changes sizes before it is settled (a key): the action saves what
        it makes, and a later resize made otherwise carries none of the drag's edges."""
        self.watching()
        self.edged(7, 600, self.LEFT)
        self.edged(7, 640, self.LEFT)
        self.edged(7, 640, None)
        self.messages(0.02)  # the drag read: it waits to be settled
        self.assertEqual(self.started, [])
        self.controller.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.controller.state_dir / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.width(8, 560)
            self.messages(0.02)
        self.messages(fc.RESIZE_QUIET + 0.5)
        self.assertEqual(self.started, [])
        self.width(8, 580)  # a late commit, made by no drag
        self.wait_until(lambda _: self.started)
        self.assertIsNone(self.edges_of(self.started[0]))

    def test_a_drag_that_changed_no_size_lends_its_edges_to_nothing(self):
        self.watching()
        self.edged(8, 600, self.LEFT)
        self.edged(8, 600, None)
        self.edged(7, 650, None)  # a resize of another app, not by a drag
        self.wait_until(lambda _: self.started)
        self.assertIsNone(self.edges_of(self.started[0]))

    def test_a_drag_of_the_same_app_that_changed_no_size_lends_its_edges_only_to_its_last_commits(self):
        """Super and the right button pressed and let go without a move (or the first click of Niri's double-click
        reset): a later resize of that app made otherwise carries no edges. A size the app commits just after the drag
        ended is the drag's."""
        self.watching()
        self.edged(7, 600, self.LEFT)
        self.edged(7, 600, None)
        self.messages(fc.RESIZE_QUIET + 0.2)
        self.edged(7, 650, None)
        self.wait_until(lambda _: self.started)
        self.assertIsNone(self.edges_of(self.started[0]))
        self.started.clear()
        self.wait_until(lambda _: self.controller.settler is None)  # a size during a settle is the settle's
        self.edged(7, 650, self.LEFT)
        self.edged(7, 650, None)
        self.messages(0.1)
        self.edged(7, 700, None)  # the app's commit, a moment after the button came up
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.edges_of(self.started[0]), {"7": self.LEFT})

    def test_a_drag_ends_whichever_event_carries_the_layout(self):
        """Niri sends a window's layout in WindowOpenedOrChanged when its title changed too, and every window's in
        WindowsChanged: a drag that ends in either ends."""
        self.watching()
        self.edged(7, 600, self.LEFT)
        self.edged(7, 640, self.LEFT)
        self.niri.send({"WindowOpenedOrChanged": {"window": {**window(7, "done", 1), "layout": {
            "pos_in_scrolling_layout": [1, 1], "tile_size": [640.0, 800.0], "interactive_resize_edges": None}}}})
        self.wait_until(lambda _: self.started)
        self.assertEqual(self.edges_of(self.started[0]), {"7": self.LEFT})
        self.started.clear()
        self.messages(0.5)
        self.edged(8, 600, self.LEFT)
        self.edged(8, 560, self.LEFT)
        self.niri.send({"WindowsChanged": {"windows": [window(7, "one", 1), {**window(8, "two", 2), "layout": {
            "pos_in_scrolling_layout": [2, 1], "tile_size": [560.0, 800.0], "interactive_resize_edges": None}}]}})
        self.wait_until(lambda _: self.started)

    def test_a_window_closed_mid_drag_holds_nothing_up(self):
        self.watching()
        self.niri.send({"WindowOpenedOrChanged": {"window": {"id": 9, "layout": {"tile_size": [500.0, 800.0]}}}})
        self.edged(9, 500, self.LEFT)
        self.niri.send({"WindowClosed": {"id": 9}})
        self.edged(7, 650, None)
        self.wait_until(lambda _: self.started)

    def test_a_niri_started_again_is_asked_afresh(self):
        """A drag that a Niri of Flow's had begun when its stream ended holds nothing up after, and a Niri as released
        answering the new stream (a switch to another build) is waited on through the input again."""
        self.watching()
        self.edged(7, 600, self.LEFT)
        with patch.object(fc, "RECONNECT", 0.2):
            self.niri.end_streams()
            self.wait_until(lambda _: self.controller.stream is not None)
        self.messages(0.5)
        self.ask({"input_idle": False})
        self.drag(7, (620, 640), 0.02)
        self.messages(fc.RESIZE_QUIET + 1.0)
        self.assertEqual(self.started, [])
        self.ask({"input_idle": True})
        self.wait_until(lambda _: self.started)

    def test_niri_as_released_still_waits_for_the_input(self):
        """With no interactive_resize_edges in Niri's layouts the shell's input-idle is what holds a drag."""
        self.watching()
        self.ask({"input_idle": False})
        self.drag(7, (620, 640), 0.02)
        self.messages(fc.RESIZE_QUIET + 1.0)
        self.assertEqual(self.started, [])
        self.assertFalse(self.controller.niri_edges)
        self.ask({"input_idle": True})
        self.wait_until(lambda _: self.started)
        self.assertIsNone(self.edges_of(self.started[0]))

    def test_a_refused_settle_is_told_to_watchers_and_sizes_changed_meanwhile_are_its_own(self):
        self.watching()
        self.answer = b'{"error": "An app can\'t be narrower than 15% of the display; the Group keeps its widths"}'
        self.running = True
        self.drag(7, (650,), 0.02)
        self.wait_until(lambda _: self.started)
        self.drag(7, (606,), 0.02)  # the settle putting it back
        self.messages(fc.RESIZE_QUIET + 0.2)
        refreshes = self.controller.stats["refreshes"]
        self.running = False
        seen = self.wait_until(lambda seen: any("resize_refused" in m for m in seen))
        self.assertEqual([m["resize_refused"] for m in seen if "resize_refused" in m],
                         ["An app can't be narrower than 15% of the display; the Group keeps its widths"])
        self.wait_until(lambda _: self.controller.stats["refreshes"] > refreshes)  # what it changed is read
        self.messages(fc.RESIZE_QUIET + 0.5)
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.controller.stats["settles_refused"], 1)


class TrialLogTest(ClockedCase):
    """ADR-0020's daily log (session/trial_log.py), as the controller records it from Niri's events."""

    def setUp(self):
        super().setUp()
        patcher = patch.dict(os.environ, {"FLOW_TRIAL_LOG": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.controller.trial = True
        self.state = self.group_state(pin_open=True)
        patcher = patch.object(spaces, "run_locked", side_effect=lambda *a, **k: json.loads(json.dumps(self.state)))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(spaces, "app_name", side_effect=lambda app: {"foot": "Foot"}.get(app))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.units = {107: "app-foot-a.scope", 108: "app-foot-b.scope"}  # each window's process, launched apart
        patcher = patch.object(fc, "unit_of", side_effect=lambda pid: self.units.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.started, self.processes = [], []

        def popen(args, stdin=None, stdout=None):
            self.started.append(args)
            if stdout is not None and hasattr(stdout, "write"):
                stdout.write(b"{}")
            process = unittest.mock.Mock()
            process.poll.return_value = None if "app-closed" in args else 0  # a checker is still looking
            self.processes.append(process)
            return process
        patcher = patch.object(fc.subprocess, "Popen", side_effect=popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def group_state(pin_open):
        return {"pins": [{"id": "p", "window_ids": [7, 8] if pin_open else []}], "windows": [], "action": "refresh",
                "spaces": [{"id": 7, "group_id": "g", "group_layout": "side-by-side", "members": [{"id": 7}, {"id": 8}]}],
                "all_windows": [{"id": 7, "app_id": "foot", "title": "one"}, {"id": 8, "app_id": "foot", "title": "two"}]}

    def recorded(self, kind):
        import trial_log
        days = trial_log.days()
        return [e for d in days for e in trial_log.read_day(d) if e["kind"] == kind]

    def width(self, ident, px):
        self.niri.send({"WindowLayoutsChanged": {"changes": [[ident, {"pos_in_scrolling_layout": [1, 1],
                                                                       "tile_size": [float(px), 800.0]}]]}})

    def test_a_hand_resize_of_a_group_app_is_one_rearrangement(self):
        self.watching()
        for px in range(606, 700, 6):
            self.width(7, px)
            self.messages(0.05)
        self.wait_until(lambda _: self.recorded("rearranged"))
        self.messages(1.0)
        self.assertEqual([(e["place"], e["how"]) for e in self.recorded("rearranged")], [("Foot + Foot", "by hand")])

    def test_a_resize_just_after_flow_acted_is_flows(self):
        self.watching()
        import trial_log
        trial_log.flow_acted()  # as spaces.command does for each Niri action
        self.width(7, 650)
        self.messages(2.0)  # past SETTLE, when a change is judged
        self.assertEqual(self.recorded("rearranged"), [])

    def test_a_resize_while_an_action_holds_flows_lock_is_flows(self):
        self.watching()
        (self.tmp / "state").mkdir(exist_ok=True)
        with (self.tmp / "state" / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.width(7, 650)
            self.messages(2.0)
        self.assertEqual(self.recorded("rearranged"), [])

    def test_a_change_niri_tells_before_the_close_that_made_it_is_no_rearrangement(self):
        self.watching()
        self.width(7, 650)
        self.niri.send({"WindowClosed": {"id": 8}})
        self.messages(2.0)
        self.assertEqual(self.recorded("rearranged"), [])

    def test_a_closed_window_is_looked_at_for_a_core_dump_with_its_place(self):
        self.watching()
        self.niri.send({"WindowClosed": {"id": 7}})
        self.wait_until(lambda _: any("app-closed" in a for a in self.started))
        args = next(a for a in self.started if "app-closed" in a)
        self.assertEqual(args[args.index("--pid") + 1:args.index("--pid") + 2], ["107"])
        self.assertEqual(args[args.index("--place") + 1], "Foot + Foot")
        self.assertEqual(args[args.index("--app") + 1], "foot")
        self.assertEqual(args[args.index("--pin") + 1], "p")

    def test_a_process_whose_windows_close_together_is_looked_at_once(self):
        self.watching()
        self.controller.niri.windows[8]["pid"] = 107  # both windows are one process's
        for ident in (7, 8):
            self.niri.send({"WindowClosed": {"id": ident}})
        self.messages(0.5)
        self.assertEqual([a[a.index("--pid") + 1] for a in self.started if "app-closed" in a], ["107"])

    def test_a_checker_done_is_let_go(self):
        self.watching()
        self.niri.send({"WindowClosed": {"id": 7}})
        self.wait_until(lambda _: self.controller.checkers)
        for process in self.processes:
            process.poll.return_value = 0
        self.messages(0.1)
        self.assertEqual(self.controller.checkers, {})

    def test_each_apps_unit_is_known_by_its_places_and_pins(self):
        """For a crash the controller sees itself: systemd-oomd names the unit it stopped."""
        self.watching()
        self.assertEqual(self.controller.unit_places, {"app-foot-a.scope": [("Foot + Foot", "p")],
                                                       "app-foot-b.scope": [("Foot + Foot", "p")]})

    def test_a_unit_whose_windows_are_in_no_place_has_none(self):
        """Though another launch of its app has a window in a pinned place."""
        self.state = {**self.group_state(pin_open=True), "pins": [{"id": "p", "window_ids": [7]}], "spaces": []}
        self.watching()
        self.assertEqual(self.controller.unit_places, {"app-foot-a.scope": [("Foot", "p")]})

    def test_the_loop_wakes_when_a_change_is_due_to_be_judged(self):
        self.watching()
        self.width(7, 650)
        self.wait_until(lambda _: self.controller.rearrangements.pending and self.controller.coalescer.due() is None)
        self.assertLessEqual(self.controller.next_deadline(), self.controller.rearrangements.next_due())

    def test_a_window_of_no_place_is_looked_at_without_one(self):
        self.state = {**self.group_state(pin_open=True), "pins": [], "spaces": []}
        self.watching()
        self.niri.send({"WindowClosed": {"id": 8}})
        self.wait_until(lambda _: any("app-closed" in a for a in self.started))
        args = next(a for a in self.started if "app-closed" in a)
        self.assertNotIn("--place", args)
        self.assertNotIn("--pin", args)

    @staticmethod
    def two_places_state():
        """Windows 7 and 8, of one process, each in a pinned place of its own."""
        return {"pins": [{"id": "p", "window_ids": [7]}, {"id": "q", "window_ids": [8]}], "windows": [],
                "action": "refresh", "spaces": [],
                "all_windows": [{"id": 7, "app_id": "foot", "title": "one"}, {"id": 8, "app_id": "foot", "title": "two"}]}

    def test_a_process_with_windows_in_two_places_is_looked_at_with_each(self):
        self.state = self.two_places_state()
        self.watching()
        self.controller.niri.windows[8]["pid"] = 107  # one process's windows, so one unit
        self.refresh_with(self.two_places_state(), 1)
        self.assertEqual(self.controller.unit_places, {"app-foot-a.scope": [("Foot", "p"), ("Foot", "q")]})
        for ident in (7, 8):
            self.niri.send({"WindowClosed": {"id": ident}})
        self.messages(0.5)
        self.assertEqual([(a[a.index("--pid") + 1], a[a.index("--pin") + 1], a[a.index("--place") + 1])
                          for a in self.started if "app-closed" in a], [("107", "p", "Foot"), ("107", "q", "Foot")])

    def test_a_process_with_windows_in_two_groups_is_looked_at_with_each(self):
        """Places with no pin, named by their apps."""
        groups = [{"id": 7, "group_id": "g", "group_layout": "side-by-side", "members": [{"id": 7}, {"id": 10}]},
                  {"id": 8, "group_id": "h", "group_layout": "side-by-side", "members": [{"id": 8}, {"id": 11}]}]
        self.state = {**self.group_state(pin_open=False), "pins": [], "spaces": groups}
        self.state["all_windows"] += [{"id": 10, "app_id": "figma", "title": "three"},
                                      {"id": 11, "app_id": "kate", "title": "four"}]
        self.watching()
        self.controller.niri.windows[8]["pid"] = 107
        for ident in (7, 8):
            self.niri.send({"WindowClosed": {"id": ident}})
        self.messages(0.5)
        self.assertEqual([(a[a.index("--pid") + 1], a[a.index("--place") + 1], "--pin" in a)
                          for a in self.started if "app-closed" in a],
                         [("107", "Foot + figma", False), ("107", "Foot + kate", False)])

    def test_a_pin_listing_a_window_the_state_does_not_show_is_still_judged(self):
        self.watching()
        self.niri.send({"WindowClosed": {"id": 7}})
        self.messages(0.1)
        both = {**self.group_state(pin_open=True), "pins": [{"id": "p", "window_ids": [8, 9, 99]}], "spaces": [],
                "all_windows": [{"id": 8, "app_id": "foot", "title": "two"}, {"id": 9, "app_id": "foot", "title": "3"}]}
        self.refresh_with(both, 1)
        self.assertEqual(([(e["pin"], e["app"]) for e in self.recorded("place-back")], self.controller.stats["failures"]),
                         ([("p", "foot")], 0))

    def refresh_with(self, state, number):
        self.state = state
        self.ask({"refresh": number})
        self.wait_until(lambda seen: any(m.get("refreshed") == number for m in seen))

    def test_a_window_of_the_app_left_in_its_place_is_not_its_return(self):
        self.watching()
        self.niri.send({"WindowClosed": {"id": 7}})
        self.messages(0.1)
        self.assertEqual(self.controller.pins_missing, {("p", "foot"): 2})  # the place had two Foot windows
        self.refresh_with({**self.group_state(pin_open=True), "pins": [{"id": "p", "window_ids": [8]}], "spaces": []}, 1)
        self.assertEqual(self.recorded("place-back"), [])
        both = {**self.group_state(pin_open=True), "pins": [{"id": "p", "window_ids": [8, 9]}], "spaces": [],
                "all_windows": [{"id": 8, "app_id": "foot", "title": "two"}, {"id": 9, "app_id": "foot", "title": "3"}]}
        self.refresh_with(both, 2)
        self.assertEqual([(e["pin"], e["app"], e["place"]) for e in self.recorded("place-back")],
                         [("p", "foot", "Foot + Foot")])

    def test_a_place_waits_for_as_many_of_the_apps_windows_as_it_had_there(self):
        """Not those of another app in it, nor the app's in another place."""
        self.state = {**self.two_places_state(), "pins": [{"id": "p", "window_ids": [7, 10]},
                                                          {"id": "q", "window_ids": [8]}]}
        self.state["all_windows"].append({"id": 10, "app_id": "figma", "title": "three"})
        self.watching()
        self.controller.niri.windows[10] = {**window(10, "three", 3), "app_id": "figma"}
        self.niri.send({"WindowClosed": {"id": 7}})
        self.messages(0.1)
        self.assertEqual(self.controller.pins_missing, {("p", "foot"): 1})

    def test_a_window_niri_never_told_of_closing_waits_for_nothing(self):
        self.state = {**self.group_state(pin_open=True), "pins": [{"id": "p", "window_ids": [7, 8, 99]}]}
        self.watching()
        self.niri.send({"WindowClosed": {"id": 99}})
        self.messages(0.1)
        self.refresh_with(self.group_state(pin_open=True), 1)
        self.assertEqual((self.controller.pins_missing, self.recorded("place-back"), self.controller.stats["failures"]),
                         ({}, [], 0))

    def test_a_pinned_place_that_opens_with_no_window_closed_before_is_not_back(self):
        self.state = self.group_state(pin_open=False)
        self.watching()
        self.refresh_with(self.group_state(pin_open=True), 1)
        self.assertEqual(self.recorded("place-back"), [])

    def test_an_empty_place_waits_for_its_app(self):
        self.watching()
        for ident in (7, 8):
            self.niri.send({"WindowClosed": {"id": ident}})
        self.messages(0.1)
        self.refresh_with(self.group_state(pin_open=False), 1)  # the pin, with no window
        self.assertEqual((self.recorded("place-back"), self.controller.pins_missing, self.controller.stats["failures"]),
                         ([], {("p", "foot"): 1}, 0))
        one = {**self.group_state(pin_open=True), "pins": [{"id": "p", "window_ids": [7]}], "spaces": []}
        self.refresh_with(one, 2)
        self.assertEqual([(e["pin"], e["app"], e["place"]) for e in self.recorded("place-back")], [("p", "foot", "Foot")])

    def test_a_group_app_whose_window_closed_and_opened_again_is_back(self):
        self.state = self.group_state(pin_open=True)
        self.watching()
        self.niri.send({"WindowClosed": {"id": 7}})  # the place keeps its other window
        self.messages(0.1)
        self.ask({"refresh": 1})  # the app opened again meanwhile
        self.wait_until(lambda seen: any(m.get("refreshed") == 1 for m in seen))
        self.assertEqual([(e["pin"], e["app"]) for e in self.recorded("place-back")], [("p", "foot")])

    def test_a_place_unpinned_meanwhile_is_not_back(self):
        self.watching()
        self.niri.send({"WindowClosed": {"id": 7}})
        self.messages(0.1)
        self.refresh_with({**self.group_state(pin_open=True), "pins": []}, 1)
        self.assertEqual(self.controller.pins_missing, {})
        self.refresh_with(self.group_state(pin_open=True), 2)  # pinned again, a new place: no "back" from before
        self.assertEqual(self.recorded("place-back"), [])

    def test_a_window_opened_or_changed(self):
        """A window Niri tells of for the first time opened: a change waiting to be judged is its reflow. One it knew
        changed: a hand change, if its size did."""
        self.watching()
        changed = {**self.controller.niri.windows[7], "layout": {"pos_in_scrolling_layout": [1, 1],
                                                                  "tile_size": [650.0, 800.0]}}
        self.niri.send({"WindowOpenedOrChanged": {"window": changed}})
        self.messages(2.0)
        self.assertEqual(len(self.recorded("rearranged")), 1)
        self.width(8, 640)
        self.niri.send({"WindowOpenedOrChanged": {"window": window(9, "new", 3)}})
        self.messages(2.0)
        self.assertEqual(len(self.recorded("rearranged")), 1)

    def test_a_place_closed_and_open_again_between_two_refreshes_is_back(self):
        self.state = self.group_state(pin_open=True)
        self.watching()
        for ident in (7, 8):
            self.niri.send({"WindowClosed": {"id": ident}})
        self.messages(0.1)
        self.ask({"refresh": 1})  # the place's apps opened again meanwhile: this state shows it open
        self.wait_until(lambda seen: any(m.get("refreshed") == 1 for m in seen))
        self.assertEqual([(e["pin"], e["app"]) for e in self.recorded("place-back")], [("p", "foot")])

    def test_nothing_is_recorded_without_the_trial(self):
        self.controller.trial = False
        self.watching()
        self.width(7, 650)
        self.niri.send({"WindowClosed": {"id": 8}})
        self.messages(2.0)
        self.assertEqual((self.recorded("rearranged"), [a for a in self.started if "app-closed" in a]), ([], []))


class UnitOfTest(unittest.TestCase):
    def test_a_process_unit_is_the_deepest_scope_or_service_of_its_cgroup(self):
        cgroup = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-flow-hog-0badcafe.scope\n"
        with patch.object(fc.Path, "read_text", return_value=cgroup):
            self.assertEqual(fc.unit_of(5), "app-flow-hog-0badcafe.scope")
        with patch.object(fc.Path, "read_text", side_effect=FileNotFoundError):
            self.assertIsNone(fc.unit_of(5))  # the process is gone


class AutoSaveTest(ClockedCase):
    """Automatic session saving, with restore.automatic faked: when the controller saves and whom it tells, on the
    controller's own clock."""

    def setUp(self):
        super().setUp()
        for name, value in (("AUTO_SAVE_WAIT", 0.2), ("AUTO_SAVE_EVERY", 0.8), ("AUTO_SAVE_RETRY", 0.15),
                            ("SAFETY", 0.3)):
            patcher = patch.object(fc, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.saved = []  # (when, pause) of each save, by the test's clock
        self.answers = [{"message": "Saved 2 open windows.", "written": True}]
        self.told = []  # what this client was told

        def save(op, path, wait=True, pause=True):
            self.assertEqual((op, path, wait), ("auto-save", self.tmp / "state/session.json", False))
            self.saved.append((self.clock.now, pause))
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, BaseException):
                raise answer
            return answer
        patcher = patch.object(restore, "automatic", side_effect=save)
        patcher.start()
        self.addCleanup(patcher.stop)

    def focus(self, ident):
        self.niri.send({"WindowFocusChanged": {"id": ident}})

    def run_for(self, seconds):
        self.told += [m["auto_saved"] for m in self.messages(seconds) if "auto_saved" in m]

    def until(self, test, timeout=None, within=None):
        """Run the loop until ``test()`` holds, within ``within`` (WITHIN) s of the controller's clock; a deadline in
        real time guards against a hang."""
        timeout = self.DEADLINE if timeout is None else timeout
        within = self.WITHIN if within is None else within
        end, start = time.monotonic() + timeout, self.clock.now
        while True:
            self.run_for(self.STEP)
            if test():
                return
            if self.clock.now - start > within or time.monotonic() >= end:
                self.fail(f"the controller did not get there; saved {self.saved}, told {self.told}")

    def settled(self):
        """Watch, and run until Niri's first two events are read and the refresh they ask for has run."""
        self.ask({"watch": True})
        self.until(lambda: self.controller.stats["events"] >= 2 and self.controller.stats["refreshes"] >= 2
                   and self.controller.coalescer.due() is None)

    def started(self):
        """The shell's way: watch first, Niri's first events and their refresh, then ask for saving."""
        self.settled()
        self.ask({"auto_save": True})
        self.until(lambda: len(self.saved) == 1)

    def test_nothing_is_saved_until_a_client_asks(self):
        self.settled()
        self.focus(8)
        self.run_for(1.0)
        self.assertEqual(self.saved, [])
        self.ask({"auto_save": True})
        self.until(lambda: self.told)
        self.assertEqual(self.told, [{"message": "Saved 2 open windows.", "written": True}])
        self.assertEqual((self.controller.stats["auto_saves"], self.controller.stats["auto_save_writes"]), (1, 1))

    def test_with_nothing_changed_it_does_not_save_again_though_it_refreshes(self):
        self.started()
        refreshes = self.controller.stats["refreshes"]
        self.run_for(2.0)  # several safety refreshes, and more than two saves' intervals
        self.assertGreater(self.controller.stats["refreshes"], refreshes + 3)
        self.assertEqual(len(self.saved), 1)

    def test_a_change_is_saved_a_wait_after_it_and_an_interval_after_the_last_save(self):
        self.started()
        first = self.saved[0][0]
        self.focus(8)
        self.until(lambda: len(self.saved) == 2)
        self.assertAlmostEqual(self.saved[1][0] - first, fc.AUTO_SAVE_EVERY, delta=self.STEP + 1e-9)  # not at the wait's end
        self.run_for(1.0)  # idle again: once more after a change is all
        self.assertEqual(len(self.saved), 2)
        self.focus(7)
        changed = self.clock.now
        self.until(lambda: len(self.saved) == 3)
        # An interval after the last save: due the wait after the first refresh since the change, which comes up to
        # MIN_INTERVAL after the previous one.
        answered = next(when for when in self.refreshed if when >= changed)
        self.assertAlmostEqual(self.saved[2][0] - answered, fc.AUTO_SAVE_WAIT, delta=self.STEP + 1e-9)
        self.assertLess(self.saved[2][0] - changed, fc.MIN_INTERVAL + fc.AUTO_SAVE_WAIT + 0.15)

    def test_with_the_event_stream_down_its_refreshes_call_for_saves(self):
        self.started()
        with patch.object(fc, "RECONNECT", 30.0), patch.object(fc, "STREAM_DOWN", 0.3):
            self.niri.end_streams()
            self.until(lambda: self.controller.stream is None)
            self.until(lambda: len(self.saved) == 2)  # the save the stream's end asks for
            self.niri.windows = list(reversed(self.niri.windows))  # a change no event reports
            self.until(lambda: len(self.saved) == 3)
            self.assertIsNone(self.controller.stream)  # saved on the stream-down refreshes, not after a reconnect

    def test_a_held_lock_is_tried_again_a_retry_later_never_in_a_spin(self):
        self.answers = [BlockingIOError(), BlockingIOError(), {"message": "Saved", "written": True}]
        self.ask({"watch": True, "auto_save": True})
        self.until(lambda: self.told)
        self.assertEqual(self.told, [{"message": "Saved", "written": True}])
        self.assertEqual(len(self.saved), 3)
        self.assertAlmostEqual(self.saved[1][0] - self.saved[0][0], fc.AUTO_SAVE_RETRY, delta=self.STEP + 1e-9)
        self.assertEqual(self.controller.stats["auto_saves"], 1)

    def test_a_refusal_is_kept_back_once_and_only_the_next_pauses(self):
        refused = {"error": "foot: no matching installed application", "refused": True}
        self.answers = [refused, refused, {"message": "Saved", "written": True}]
        self.started()
        self.run_for(0.3)
        self.assertEqual(self.told, [])  # the first refusal is not the client's
        self.assertEqual(self.saved[0][1], False)
        self.until(lambda: self.told)  # an interval later, with nothing new: the change is still unsaved
        self.assertEqual(self.told, [refused])
        self.assertEqual(self.saved[1][1], True)
        self.assertAlmostEqual(self.saved[1][0] - self.saved[0][0], fc.AUTO_SAVE_EVERY, delta=self.STEP + 1e-9)
        self.focus(8)
        self.until(lambda: len(self.told) == 2)  # after a save that was not a refusal, the next one is tentative
        self.assertEqual(self.saved[2][1], False)

    def test_asking_again_starts_with_a_tentative_refusal(self):
        refused = {"error": "two windows", "refused": True}
        self.answers = [refused, refused]
        self.started()
        self.assertEqual(self.saved[0][1], False)
        self.ask({"auto_save": False})  # a Save session or Restore session in the shell
        self.run_for(0.1)
        self.ask({"auto_save": True})
        self.focus(8)
        self.until(lambda: len(self.saved) == 2)
        self.assertEqual(self.saved[1][1], False)
        self.assertEqual(self.told, [])

    def test_a_refusal_that_went_away_never_pauses(self):
        self.answers = [{"error": "two windows", "refused": True}, {"message": "Saved", "written": True}]
        self.started()
        self.until(lambda: self.told)
        self.assertEqual(self.told, [{"message": "Saved", "written": True}])
        self.assertEqual([pause for _, pause in self.saved], [False, True])

    def test_an_error_from_niri_is_reported_as_it_is_not_as_a_bug(self):
        self.answers = [ValueError("No focused workspace"), {"message": "Saved", "written": False}]
        self.ask({"watch": True, "auto_save": True})
        self.until(lambda: self.told)
        self.assertEqual(self.told, [{"error": "No focused workspace", "lifts": True}])  # the next save that works
        self.assertEqual(self.controller.stats["failures"], 0)

    def test_an_error_raised_before_restore_could_pause_unmarks_the_saved_session(self):
        # The shell pauses on it (autoSaved), with the marker still "ready": session.json is no longer what is
        # open, so the next login must not reopen it (restore.CURRENT_BESIDE), as at restore's own pauses.
        mark = self.tmp / "state/session.json.current"
        for answer in (ValueError("No focused workspace"), FileNotFoundError("No such file: niri.sock"), TypeError("bug")):
            with self.subTest(answer=answer):
                mark.parent.mkdir(exist_ok=True)
                mark.write_text("")
                self.told.clear()
                self.answers = [answer, {"message": "Saved", "written": False}]
                self.ask({"watch": True, "auto_save": True})
                self.focus(8)
                with patch("sys.stderr", io.StringIO()):
                    self.until(lambda: self.told)
                self.assertIn("error", self.told[0])
                self.assertEqual(self.told[0].get("lifts"), None if isinstance(answer, TypeError) else True)  # a bug waits
                self.assertFalse(mark.exists())

    def test_a_bug_in_saving_is_reported_and_the_loop_goes_on(self):
        self.answers = [TypeError("bug"), {"message": "Saved", "written": False}]
        self.ask({"watch": True, "auto_save": True})
        with patch("sys.stderr", io.StringIO()):
            self.until(lambda: self.told)
        self.assertIn("preserved", self.told[0]["error"])
        self.assertEqual(self.controller.stats["failures"], 1)
        self.focus(8)
        self.until(lambda: len(self.told) == 2)
        self.assertEqual(self.told[1], {"message": "Saved", "written": False})

    def test_only_the_clients_that_asked_are_told_and_stopping_stops_it(self):
        other = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        other.connect(str(fc.socket_path()))
        self.addCleanup(other.close)
        other.settimeout(0)
        other.sendall(b'{"watch": true}\n')
        self.ask({"watch": True, "auto_save": True})
        self.until(lambda: self.told)
        heard = b""
        try:
            heard = other.recv(1 << 20)
        except BlockingIOError:
            pass
        self.assertNotIn(b"auto_saved", heard)
        self.ask({"auto_save": False})
        self.run_for(0.1)
        self.focus(8)
        self.run_for(1.2)
        self.assertEqual(len(self.saved), 1)


class MainTest(unittest.TestCase):
    def test_it_says_listening_once_its_socket_takes_connections(self):
        """The shell connects when it reads the line, instead of at its next try a quarter of a second on."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tmp = Path(folder.name)
        (tmp / "runtime").mkdir()
        said, before_listening = [], []
        listen = fc.listen

        def listening(*args, **kwargs):
            before_listening.append(output.getvalue())  # nothing said while it waits for the socket
            return listen(*args, **kwargs)

        class Serving:
            def __init__(self, *args, **kwargs):
                pass

            def serve(self):
                said.append(output.getvalue())
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as shell:
                    shell.connect(str(fc.socket_path()))  # as the shell would on reading it

        with patch.dict(os.environ, {"NIRI_SOCKET": str(tmp / "niri.sock"), "XDG_RUNTIME_DIR": str(tmp / "runtime"),
                                     "XDG_STATE_HOME": str(tmp / "state-home")}), \
                patch.object(fc, "Controller", Serving), patch.object(fc, "listen", listening), \
                patch.object(fc.signal, "signal"), patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(fc.main(), 0)
        self.assertEqual(before_listening, [""])
        self.assertEqual(said, ["listening\n"])


    def test_it_records_its_start_and_counts_only_when_the_trial_is_on(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tmp = Path(folder.name)
        (tmp / "runtime").mkdir()
        made = []

        class Counting:
            def __init__(self, *args, trial=False, **kwargs):
                made.append(trial)

            def serve(self):
                pass

        import trial_log
        for on in ("1", ""):
            with patch.dict(os.environ, {"NIRI_SOCKET": str(tmp / "niri.sock"), "XDG_RUNTIME_DIR": str(tmp / "runtime"),
                                         "XDG_STATE_HOME": str(tmp / "state-home"), "FLOW_TRIAL_LOG": on}), \
                    patch.object(fc, "Controller", Counting), patch.object(fc.signal, "signal"), \
                    patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(fc.main(), 0)
                starts = [e for d in trial_log.days() for e in trial_log.read_day(d) if e["kind"] == "controller-start"]
            self.assertEqual(len(starts), 1)  # the first start only: the second had the trial off
        self.assertEqual(made, [True, False])

    def test_on_sigterm_it_closes_its_socket_and_removes_its_name_before_it_releases_its_lock(self):
        """A controller waiting on the lock must find nothing listening once it has it."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tmp = Path(folder.name)
        (tmp / "runtime").mkdir()
        listen, seen = fc.listen, []

        def listening(*args, **kwargs):
            server, lock = listen(*args, **kwargs)

            class Lock:
                def close(self):
                    seen.append((server.fileno(), fc.socket_path().exists()))
                    lock.close()
            return server, Lock()

        class Terminated:
            def __init__(self, *args, **kwargs):
                pass

            def serve(self):
                os.kill(os.getpid(), signal.SIGTERM)
                time.sleep(5)

        with patch.dict(os.environ, {"NIRI_SOCKET": str(tmp / "niri.sock"), "XDG_RUNTIME_DIR": str(tmp / "runtime"),
                                     "XDG_STATE_HOME": str(tmp / "state-home")}), \
                patch.object(fc, "Controller", Terminated), patch.object(fc, "listen", listening), \
                patch("sys.stdout", new_callable=io.StringIO):
            previous = signal.getsignal(signal.SIGTERM)
            try:
                with self.assertRaises(SystemExit):
                    fc.main()
            finally:
                signal.alarm(0)  # the handler's deadline, in this test's own process
                signal.signal(signal.SIGTERM, previous)
        self.assertEqual(seen, [(-1, False)])


CALL_APP = "chrome-127.0.0.1__call_-Default"  # a Chromium --app web app's ID (ADR-0022)


def call(ident=7, **changes):
    """The call: a web app's window, focused, of process 107."""
    return {**window(ident, "call", 1), "app_id": CALL_APP, **changes}


def bar(ident=9, pid=107, **changes):
    """Chromium's "… is sharing your screen" bar, as Niri tells it: floating, of no app ID, of the call's process."""
    return {"id": ident, "title": "127.0.0.1 is sharing your screen.", "app_id": "", "pid": pid, "workspace_id": 1,
            "is_focused": True, "is_floating": True, "is_urgent": False,
            "layout": {"pos_in_scrolling_layout": None, "tile_size": [480.0, 66.0]}, **changes}


class FocusBackToTest(unittest.TestCase):
    """Which window an app's window opened unasked hands the focus back to."""

    def test_a_floating_window_of_no_app_id_of_the_focused_web_apps_process_hands_it_back(self):
        self.assertEqual(fc.focus_back_to(bar(), call()), 7)
        self.assertEqual(fc.focus_back_to(bar(app_id=None), call()), 7)

    def test_a_window_with_an_app_id_keeps_the_focus(self):
        self.assertIsNone(fc.focus_back_to(bar(app_id="chrome-x-Default"), call()))

    def test_a_tiled_window_keeps_the_focus(self):
        self.assertIsNone(fc.focus_back_to(bar(is_floating=False), call()))

    def test_another_processs_window_keeps_the_focus(self):
        self.assertIsNone(fc.focus_back_to(bar(pid=999), call()))
        self.assertIsNone(fc.focus_back_to(bar(pid=None), call(pid=None)))

    def test_a_window_opened_with_nothing_focused_keeps_the_focus(self):
        self.assertIsNone(fc.focus_back_to(bar(), None))

    def test_the_focused_window_itself_hands_nothing_back(self):
        self.assertIsNone(fc.focus_back_to(bar(ident=7), call()))

    def test_a_dialog_over_an_app_that_is_no_web_app_keeps_the_focus(self):
        """xwayland-satellite's process owns every X11 window: an X11 app's dialog of no class, over that app."""
        self.assertIsNone(fc.focus_back_to(bar(), call(app_id="gimp")))
        self.assertIsNone(fc.focus_back_to(bar(), call(app_id="")))
        self.assertIsNone(fc.focus_back_to(bar(), call(app_id="chromebook-tool")))


class FocusBackTest(ClockedCase):
    """The controller hands the focus back from Chromium's sharing bar (focus_back_to) to the call it opened over."""

    def setUp(self):
        super().setUp()
        self.niri.windows[0] = call()  # the focused window, 7, is a web app's

    def opened(self, window, focused=True):
        self.niri.send({"WindowOpenedOrChanged": {"window": window}})
        if focused:
            self.niri.send({"WindowFocusChanged": {"id": window["id"]}})

    def handed_back(self, actions):
        self.wait_until(lambda seen: self.niri.actions == actions)
        self.messages(0.3)  # and nothing more
        self.assertEqual(self.niri.actions, actions)

    def test_the_bar_niri_focuses_as_it_opens_hands_the_focus_back_once(self):
        self.watching()
        self.opened(bar())
        self.handed_back([{"FocusWindow": {"id": 7}}])
        self.assertEqual(self.controller.stats["focus_handed_back"], 1)
        self.niri.send({"WindowFocusChanged": {"id": 7}})
        self.niri.send({"WindowFocusChanged": {"id": 9}})  # the user clicks the bar: it keeps the focus
        self.messages(0.3)
        self.assertEqual(self.niri.actions, [{"FocusWindow": {"id": 7}}])

    def test_the_opening_event_alone_hands_it_back(self):
        """Niri's window record says it is focused before its WindowFocusChanged comes: no wait for that."""
        self.watching()
        self.opened(bar(), focused=False)
        self.handed_back([{"FocusWindow": {"id": 7}}])

    def test_a_bar_focused_within_a_second_of_opening_hands_it_back_too(self):
        self.watching()
        self.opened(bar(is_focused=False), focused=False)
        self.messages(0.9)
        self.assertEqual(self.niri.actions, [])
        self.niri.send({"WindowFocusChanged": {"id": 9}})
        self.handed_back([{"FocusWindow": {"id": 7}}])

    def test_a_bar_focused_more_than_a_second_after_it_opened_keeps_it(self):
        self.watching()
        self.opened(bar(is_focused=False), focused=False)
        self.messages(1.1)
        self.niri.send({"WindowFocusChanged": {"id": 9}})
        self.messages(0.3)
        self.assertEqual(self.niri.actions, [])

    def test_a_window_of_another_process_or_with_an_app_id_keeps_the_focus(self):
        self.watching()
        self.opened(bar(ident=9, pid=999))
        self.opened(bar(ident=10, app_id="chrome-x-Default"))
        self.opened(bar(ident=11, is_floating=False))
        self.messages(0.3)
        self.assertEqual(self.niri.actions, [])

    def test_the_window_it_came_from_closed_meanwhile_is_not_asked_for(self):
        self.watching()
        self.opened(bar(is_focused=False), focused=False)
        self.niri.send({"WindowClosed": {"id": 7}})
        self.niri.send({"WindowFocusChanged": {"id": 9}})
        self.messages(0.3)
        self.assertEqual(self.niri.actions, [])

    def test_a_change_to_a_known_window_is_no_opening(self):
        self.watching()
        self.niri.send({"WindowOpenedOrChanged": {"window": {**window(8, "two", 2), "app_id": "", "pid": 107,
                                                             "is_floating": True, "is_focused": True}}})
        self.messages(0.3)
        self.assertEqual(self.niri.actions, [])

    def test_a_second_bar_opened_over_the_first_goes_back_to_the_call_not_to_the_first(self):
        """The first bar is no web app, so the second, opened while it still had the focus, hands nothing back."""
        self.watching()
        self.opened(bar(ident=9, is_focused=False), focused=False)
        self.niri.send({"WindowFocusChanged": {"id": 9}})
        self.opened(bar(ident=10, is_focused=False), focused=False)  # before the hand-back's focus change came
        self.niri.send({"WindowFocusChanged": {"id": 10}})
        self.messages(0.3)
        self.assertEqual(self.niri.actions, [{"FocusWindow": {"id": 7}}])

    def test_a_refusal_from_niri_is_logged_and_not_counted(self):
        self.niri.action_reply = {"Err": "no such window"}
        self.watching()
        with patch("sys.stderr", new_callable=io.StringIO) as errors:
            self.opened(bar())
            self.handed_back([{"FocusWindow": {"id": 7}}])
        self.assertEqual(self.controller.stats["focus_handed_back"], 0)
        self.assertIn("Niri refused to focus window 7", errors.getvalue())

    def test_a_niri_that_does_not_answer_is_a_failure_the_loop_goes_past(self):
        self.watching()
        with patch.object(fc, "niri_action", side_effect=TimeoutError("timed out")), \
                patch("sys.stderr", new_callable=io.StringIO) as errors:
            self.opened(bar())
            self.wait_until(lambda seen: self.controller.stats["failures"] == 1)
        self.assertIn("Handing the focus back failed", errors.getvalue())
        self.assertEqual(self.controller.stats["focus_handed_back"], 0)


class NiriStateFocusTimestampTest(unittest.TestCase):
    def test_a_focus_timestamp_updates_the_known_window(self):
        from niri_state import NiriState
        state = NiriState()
        state.apply({"WindowsChanged": {"windows": [{"id": 1, "title": "a", "focus_timestamp": None}]}})
        self.assertTrue(state.apply({"WindowFocusTimestampChanged": {"id": 1, "focus_timestamp": {"secs": 5, "nanos": 1}}}))
        self.assertEqual(state.windows[1]["focus_timestamp"], {"secs": 5, "nanos": 1})
        self.assertFalse(state.apply({"WindowFocusTimestampChanged": {"id": -1, "focus_timestamp": None}}))


if __name__ == "__main__":
    unittest.main()
