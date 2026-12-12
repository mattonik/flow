"""The touchpad's sideways three-finger swipe, landed on a place (docs/engineering/ADR-0021-swipe-lands-on-a-place.md).

Niri 26.04 draws the swipe: it moves the view over the columns under the fingers, and when they lift it snaps to the
nearest column edge, which may be inside a side-by-side Group or several places on. Floe reads the same swipe from
the touchpad and, when the fingers lift, focuses one place on from the one the swipe began on, or that place again,
through ``flow-spaces navigate`` (session/spaces.py). Niri's animation then turns towards Floe's place.

``Swipe`` decides direction as Niri does. Floe and Niri can still differ on which swipes count: Niri ignores swipes
while its window switcher (MRU) is open and pairs the keyboard for disable-while-typing, and Floe's own libinput
context has no keyboard. Floe ignores swipes while Niri's overview is open, as Niri makes them its own there, and
while the session isn't the seat's active one (``Touchpads.session_active``), as libinput keeps reading after
logind has taken the devices from Niri. ``Touchpads`` reads
libinput's gesture events from the touchpads only, through libinput's C API; the resident controller
(session/flow_controller.py) polls its file descriptor. A udev rule (modules/flow.nix) lets the seat's user read
touchpads, and nothing else of the input devices.
"""
import ctypes
import errno
import os

FINGERS = 3  # Niri's view and workspace gestures; four fingers are its overview
DECIDE = 16.0  # Niri picks a direction once the fingers have moved this far (src/input/mod.rs, from GNOME Shell)
# Travel, in libinput's unaccelerated units, past which a swipe moves one place: about 6 mm of the fingers (ADR-0021).
# Niri moves the view by the working area's width per 1200 units, so this is a twentieth of the display. A shorter
# swipe stays.
DISTANCE = 60.0


class Swipe:
    """One touchpad's swipe, from libinput's gesture events, as Niri reads it (``on_gesture_swipe_*`` in Niri's
    src/input/mod.rs). ``natural`` is the touchpad's natural scrolling, which Niri applies to swipes too."""

    def __init__(self, natural=True):
        self.natural = natural
        self.active = False
        self.cumulative = None  # (x, y) until a direction is chosen
        self.sideways = False
        self.travel = 0.0

    def begin(self, fingers):
        self.active = fingers == FINGERS
        self.cumulative = (0.0, 0.0) if self.active else None
        self.sideways = False
        self.travel = 0.0
        return self.active

    def update(self, dx, dy):
        """Unaccelerated deltas. Returns True on the update that makes it a sideways swipe."""
        if not self.active:
            return False
        if self.natural:
            dx, dy = -dx, -dy
        began = False
        if self.cumulative is not None:
            cx, cy = self.cumulative[0] + dx, self.cumulative[1] + dy
            self.cumulative = (cx, cy)
            if cx * cx + cy * cy >= DECIDE * DECIDE:
                self.cumulative = None
                self.sideways = began = abs(cx) > abs(cy)
        if self.sideways:
            self.travel += dx  # Niri moves the view from the deciding update on, not by what came before it
        return began

    def end(self):
        """Where the swipe lands: "right" (the next place), "left", "stay", or None for a swipe Niri does not move
        the view for (up or down, another number of fingers, or one that never moved far enough to decide)."""
        sideways, self.active, self.sideways, self.cumulative = self.active and self.sideways, False, False, None
        if not sideways:
            return None
        if self.travel >= DISTANCE:
            return "right"
        if self.travel <= -DISTANCE:
            return "left"
        return "stay"


# libinput.h
EVENT_GESTURE_SWIPE_BEGIN, EVENT_GESTURE_SWIPE_UPDATE, EVENT_GESTURE_SWIPE_END = 800, 801, 802
OPEN = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
CLOSE = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_void_p)


class Interface(ctypes.Structure):
    _fields_ = [("open_restricted", OPEN), ("close_restricted", CLOSE)]


def is_touchpad(path, udev_data="/run/udev/data"):
    """Whether udev says the input device at ``path`` is a touchpad (``ID_INPUT_TOUCHPAD``), from its database
    record for the device number."""
    try:
        number = os.stat(path).st_rdev
        with open(f"{udev_data}/c{os.major(number)}:{os.minor(number)}", encoding="utf-8", errors="replace") as record:
            return any(line.strip() == "E:ID_INPUT_TOUCHPAD=1" for line in record)
    except OSError:
        return False


class Touchpads:
    """libinput's events from the seat's touchpads, hot-plugged through udev. Other devices are refused when
    libinput asks to open them, so a keyboard is never read even where the user may."""

    def __init__(self, libinput, libudev, libsystemd=None, seat="seat0"):
        self.li = ctypes.CDLL(libinput)
        self.udev_lib = ctypes.CDLL(libudev)
        self.sd = ctypes.CDLL(libsystemd) if libsystemd else None
        if self.sd is not None:
            self.sd.sd_session_is_active.argtypes = [ctypes.c_char_p]
            self.sd.sd_uid_get_display.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
            self.libc = ctypes.CDLL(None)
            self.libc.free.argtypes = [ctypes.c_void_p]
        li = self.li
        li.libinput_udev_create_context.restype = ctypes.c_void_p
        li.libinput_udev_create_context.argtypes = [ctypes.POINTER(Interface), ctypes.c_void_p, ctypes.c_void_p]
        li.libinput_udev_assign_seat.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        li.libinput_get_fd.argtypes = [ctypes.c_void_p]
        li.libinput_dispatch.argtypes = [ctypes.c_void_p]
        li.libinput_get_event.restype = ctypes.c_void_p
        li.libinput_get_event.argtypes = [ctypes.c_void_p]
        li.libinput_event_get_type.argtypes = [ctypes.c_void_p]
        li.libinput_event_get_gesture_event.restype = ctypes.c_void_p
        li.libinput_event_get_gesture_event.argtypes = [ctypes.c_void_p]
        li.libinput_event_gesture_get_finger_count.argtypes = [ctypes.c_void_p]
        for name in ("libinput_event_gesture_get_dx_unaccelerated", "libinput_event_gesture_get_dy_unaccelerated"):
            getattr(li, name).restype = ctypes.c_double
            getattr(li, name).argtypes = [ctypes.c_void_p]
        li.libinput_event_destroy.argtypes = [ctypes.c_void_p]
        li.libinput_unref.argtypes = [ctypes.c_void_p]
        self.udev_lib.udev_new.restype = ctypes.c_void_p
        self.udev_lib.udev_unref.argtypes = [ctypes.c_void_p]
        # Kept for as long as libinput may call them.
        self.interface = Interface(OPEN(self.open_restricted), CLOSE(self.close_restricted))
        self.udev = self.udev_lib.udev_new()
        if not self.udev:
            raise OSError("udev_new failed")
        self.context = li.libinput_udev_create_context(ctypes.byref(self.interface), None, self.udev)
        if not self.context:
            self.udev_lib.udev_unref(self.udev)
            raise OSError("libinput_udev_create_context failed")
        if li.libinput_udev_assign_seat(self.context, seat.encode()) != 0:
            self.close()
            raise OSError(f"libinput could not take {seat}")

    @staticmethod
    def open_restricted(path, flags, _data):
        path = path.decode(errors="replace")
        if not is_touchpad(path):
            return -errno.ENODEV  # libinput leaves the device out
        try:
            return os.open(path, flags | os.O_CLOEXEC)
        except OSError as exc:
            return -(exc.errno or errno.EIO)

    @staticmethod
    def close_restricted(fd, _data):
        try:
            os.close(fd)
        except OSError:
            pass

    def fileno(self):
        return self.li.libinput_get_fd(self.context)

    def session(self):
        """The user's graphical login session, as logind names it (``sd_uid_get_display``), or None. Not
        ``XDG_SESSION_ID``: the controller is a user service, and the user manager's environment is whatever was last
        imported into it, from an ssh session as readily as from the graphical one."""
        if self.sd is None:
            return None
        found = ctypes.c_void_p()
        if self.sd.sd_uid_get_display(os.getuid(), ctypes.byref(found)) < 0 or not found.value:
            return None
        try:
            return ctypes.string_at(found.value).decode()
        finally:
            self.libc.free(found)

    def session_active(self, session=None):
        """Whether the user's graphical session (``session()``) is the seat's active one, as logind says
        (``sd_session_is_active``). Floe opens the touchpads itself, so logind doesn't take them away when another
        session or a text console comes to the front. True when it can't tell: no libsystemd, no graphical session,
        or an error from logind."""
        session = session if session is not None else self.session()
        if self.sd is None or not session:
            return True
        return self.sd.sd_session_is_active(session.encode()) != 0

    def read(self):
        """The gesture events waiting, each ("begin", fingers), ("update", dx, dy) or ("end",)."""
        li, found = self.li, []
        li.libinput_dispatch(self.context)
        while True:
            event = li.libinput_get_event(self.context)
            if not event:
                return found
            kind = li.libinput_event_get_type(event)
            if kind in (EVENT_GESTURE_SWIPE_BEGIN, EVENT_GESTURE_SWIPE_UPDATE, EVENT_GESTURE_SWIPE_END):
                gesture = li.libinput_event_get_gesture_event(event)
                if kind == EVENT_GESTURE_SWIPE_BEGIN:
                    found.append(("begin", li.libinput_event_gesture_get_finger_count(gesture)))
                elif kind == EVENT_GESTURE_SWIPE_UPDATE:
                    found.append(("update", li.libinput_event_gesture_get_dx_unaccelerated(gesture),
                                  li.libinput_event_gesture_get_dy_unaccelerated(gesture)))
                else:
                    found.append(("end",))
            li.libinput_event_destroy(event)

    def close(self):
        if self.context:
            self.li.libinput_unref(self.context)
            self.context = None
        if self.udev:
            self.udev_lib.udev_unref(self.udev)
            self.udev = None


def open_touchpads():
    """The seat's touchpads, when the installed controller says where libinput, libudev and libsystemd are
    (``FLOW_LIBINPUT``, ``FLOW_LIBUDEV``, ``FLOW_LIBSYSTEMD``); None elsewhere, or if anything about them fails:
    swipes are then Niri's own. Says in the log whether swipes are ignored while the session isn't the active one."""
    libinput, libudev = os.environ.get("FLOW_LIBINPUT"), os.environ.get("FLOW_LIBUDEV")
    if not libinput or not libudev:
        return None
    try:
        touchpads = Touchpads(libinput, libudev, os.environ.get("FLOW_LIBSYSTEMD"))
    except Exception as exc:  # noqa: BLE001 — an optional reader must not stop the controller
        print(f"flow-controller: no touchpad swipes: {exc!r}", flush=True)
        return None
    session = touchpads.session()
    print(f"flow-controller: touchpad swipes on; the session check is "
          f"{f'on, for session {session}' if session else 'off'}", flush=True)
    return touchpads
