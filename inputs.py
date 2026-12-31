"""Mouse, keyboard and multi-touch injection for Linux (uinput) and Windows (SendInput). Standard library only."""
import contextlib
import ctypes
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

# KeyboardEvent.code names, in Linux keycode order starting at 1. Keys up to 88 have the same
# number as their Windows scan code.
_MAIN = ("Escape Digit1 Digit2 Digit3 Digit4 Digit5 Digit6 Digit7 Digit8 Digit9 Digit0 Minus Equal "
         "Backspace Tab KeyQ KeyW KeyE KeyR KeyT KeyY KeyU KeyI KeyO KeyP BracketLeft BracketRight "
         "Enter ControlLeft KeyA KeyS KeyD KeyF KeyG KeyH KeyJ KeyK KeyL Semicolon Quote Backquote "
         "ShiftLeft Backslash KeyZ KeyX KeyC KeyV KeyB KeyN KeyM Comma Period Slash ShiftRight "
         "NumpadMultiply AltLeft Space CapsLock F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 NumLock ScrollLock "
         "Numpad7 Numpad8 Numpad9 NumpadSubtract Numpad4 Numpad5 Numpad6 NumpadAdd Numpad1 Numpad2 "
         "Numpad3 Numpad0 NumpadDecimal").split()
# name: (Linux keycode, Windows scan code); these need the "extended key" flag on Windows
_EXTENDED = {"NumpadEnter": (96, 0x1C), "ControlRight": (97, 0x1D), "NumpadDivide": (98, 0x35),
             "PrintScreen": (99, 0x37), "AltRight": (100, 0x38), "Home": (102, 0x47), "ArrowUp": (103, 0x48),
             "PageUp": (104, 0x49), "ArrowLeft": (105, 0x4B), "ArrowRight": (106, 0x4D), "End": (107, 0x4F),
             "ArrowDown": (108, 0x50), "PageDown": (109, 0x51), "Insert": (110, 0x52), "Delete": (111, 0x53),
             "MetaLeft": (125, 0x5B), "MetaRight": (126, 0x5C), "ContextMenu": (127, 0x5D)}
KEYCODES = {name: code for code, name in enumerate(_MAIN, 1)}
KEYCODES.update({"IntlBackslash": 86, "F11": 87, "F12": 88})
KEYCODES.update({name: codes[0] for name, codes in _EXTENDED.items()})

_DEAD = {"\u0300": "dead_grave", "\u0301": "dead_acute", "\u0302": "dead_circumflex",
         "\u0303": "dead_tilde", "\u0308": "dead_diaeresis"}
# Characters that layouts have only as a dead key: that and a space
_ALONE = {"`": "dead_grave", "^": "dead_circumflex", "~": "dead_tilde"}
# What phones write by themselves, and what comes closest where the layout lacks it
_PLAIN = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2013": "-", "\u2014": "-",
          "\u2026": "...", "\u00a0": " ", "\u202f": " "}


def wayland_keymap():
    """The keymap that a Wayland desktop gives to every program, or None. This is its protocol, without its library.
    X11's answer is no help there: it is that of Xwayland, which often says "us" whatever the desktop uses."""
    place, fds, data, seat = os.environ.get("WAYLAND_DISPLAY"), [], b"", None
    if not place:
        return None

    def request(target, what, *numbers, text=b""):  # the only text comes after the first number
        body = b"".join([struct.pack("=I", numbers[0]), text, struct.pack(f"={len(numbers) - 1}I", *numbers[1:])])
        return struct.pack("=II", target, (8 + len(body)) << 16 | what) + body

    try:
        with socket.socket(socket.AF_UNIX) as desktop:
            desktop.settimeout(2)
            desktop.connect(os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), place))
            desktop.sendall(request(1, 1, 2) + request(1, 0, 3))  # what is there? 2 lists it, 3 says that it is done
            while True:
                while len(data) < 8 or len(data) < struct.unpack_from("=I", data, 4)[0] >> 16:
                    part, more, _flags, _from = socket.recv_fds(desktop, 4096, 4)
                    if not part:
                        return None
                    data, fds = data + part, fds + more
                target, what = struct.unpack_from("=II", data)
                body, data = data[8:what >> 16], data[max(8, what >> 16):]
                if target == 2 and body[8:16] == b"wl_seat\0":
                    seat = seat or struct.unpack_from("=I", body)[0]
                elif target == 3 and seat:  # the seat becomes 4, its keyboard 5, and 6 says that it is done
                    desktop.sendall(request(2, 0, seat, 1, 4, text=struct.pack("=I", 8) + b"wl_seat\0")
                                    + request(4, 1, 5) + request(1, 0, 6))
                elif target == 5 and what & 0xFFFF == 0:
                    return os.pread(fds[0], struct.unpack_from("=I", body, 4)[0], 0).rstrip(b"\0") or None
                elif target in (3, 6) or (target == 1 and what & 0xFFFF == 0):  # no seat, no keyboard, or an error
                    return None
    except (OSError, struct.error, IndexError):
        return None
    finally:
        for fd in fds:
            os.close(fd)


def host_layout():
    """(layout, variant) of this Linux desktop, where wayland_keymap() finds nothing."""
    # shortcut: with several layouts the first is assumed active, query the desktop if that is wrong
    found = {"layout": os.environ.get("XKB_DEFAULT_LAYOUT", "us"),
             "variant": os.environ.get("XKB_DEFAULT_VARIANT", "")}
    try:
        query = "" if os.environ.get("WAYLAND_DISPLAY") else subprocess.run(
            ["setxkbmap", "-query"], capture_output=True, text=True, timeout=3).stdout
        found.update((k, v.strip()) for k, _, v in (line.partition(":") for line in query.splitlines())
                     if k in found)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return found["layout"].split(",")[0], found["variant"].split(",")[0]


def key_table(layout, variant="", keymap=None):
    """Which key, with which modifiers, types each character in this layout, or in this keymap (uses libxkbcommon)."""
    from ctypes import POINTER, byref, c_char_p, c_int, c_uint32, c_void_p
    xkb = ctypes.CDLL("libxkbcommon.so.0")
    xkb.xkb_context_new.restype = xkb.xkb_keymap_new_from_names.restype = xkb.xkb_keymap_new_from_string.restype = c_void_p
    xkb.xkb_keymap_new_from_names.argtypes = [c_void_p, c_void_p, c_int]
    xkb.xkb_keymap_new_from_string.argtypes = [c_void_p, c_char_p, c_int, c_int]
    xkb.xkb_keymap_key_get_syms_by_level.argtypes = [c_void_p, c_uint32, c_uint32, c_uint32,
                                                    POINTER(POINTER(c_uint32))]
    xkb.xkb_keysym_to_utf32.argtypes = [c_uint32]
    xkb.xkb_keysym_to_utf32.restype = c_uint32
    xkb.xkb_keysym_get_name.argtypes = [c_uint32, c_char_p, ctypes.c_size_t]

    class Names(ctypes.Structure):
        _fields_ = [(n, c_char_p) for n in ("rules", "model", "layout", "variant", "options")]

    names = Names(b"evdev", b"pc105", layout.encode(), variant.encode(), None)
    context = xkb.xkb_context_new(0)
    keymap = keymap and xkb.xkb_keymap_new_from_string(context, keymap, 1, 0)
    keymap = keymap or xkb.xkb_keymap_new_from_names(context, byref(names), 0)
    if not keymap:
        return {}
    table, name = {}, ctypes.create_string_buffer(64)
    for code in range(1, 128):
        for level, modifiers in enumerate(((), (42,), (100,), (42, 100))):  # plain, Shift, AltGr, both
            symbols = POINTER(c_uint32)()
            if xkb.xkb_keymap_key_get_syms_by_level(keymap, code + 8, 0, level, byref(symbols)) != 1:
                continue
            xkb.xkb_keysym_get_name(symbols[0], name, len(name))
            character = xkb.xkb_keysym_to_utf32(symbols[0])
            if name.value.startswith(b"dead_"):
                table.setdefault(name.value.decode(), (code, modifiers))
            elif character >= 32:
                table.setdefault(chr(character), (code, modifiers))
    table.update({"\n": (28, ()), "\t": (15, ())})
    return table


def keystrokes(table, text):
    """The (keycode, modifiers) presses that type `text`. Characters the layout lacks are skipped."""
    for character in text:
        if character in table:
            yield table[character]
            continue
        base, *marks = unicodedata.normalize("NFD", character)
        if len(marks) == 1 and _DEAD.get(marks[0]) in table and base in table:
            yield table[_DEAD[marks[0]]]
            yield table[base]
        elif _ALONE.get(character) in table:
            yield table[_ALONE[character]]
            yield table[" "]
        else:
            yield from keystrokes(table, _PLAIN.get(character, ""))


class Touches:
    """Which fingers are on the screen. A backend's `_frame(slot, phase)` injects the change."""

    def __init__(self):
        self.fingers = {}  # slot: (x, y)
        self.lock = threading.RLock()

    def touch(self, slot, x, y, down):
        """down: True to press, False to lift, None to slide a finger that is already down."""
        with self.lock:
            if slot not in self.fingers and not down:
                return  # a move that arrived before its press or after its lift
            phase = "up" if down is False else "move" if slot in self.fingers else "down"
            self.fingers[slot] = (x, y)
            self._frame(slot, phase)
            if phase == "up":
                del self.fingers[slot]

    def lift(self):
        """Take every finger and the pen off, for when whoever held them is gone."""
        with self.lock:
            for slot, (x, y) in list(self.fingers.items()):
                self.touch(slot, x, y, False)
            self.pen_away()

    # The pen, if any: (x, y, pressure 0..1, tilt x, tilt y in degrees, tip down, side button). None out of range.
    ink = None

    def pen(self, x, y, pressure, tilt_x, tilt_y, down, side):
        """down: True to put the tip down, False to lift it, None to leave it as it is."""
        with self.lock:
            before = self.ink
            if down is None:
                down = bool(before and before[5])
            self.ink = (x, y, pressure, tilt_x, tilt_y, down, side)
            self._pen(before)

    def pen_away(self):
        with self.lock:
            if self.ink:
                before, self.ink = self.ink, None
                self._pen(before)


class Screen(Touches):
    """Linux: a touchscreen and a pen through /dev/uinput."""

    def __init__(self, name=""):
        super().__init__()
        self.tracked = 0
        # event types, then key, relative-axis and absolute-axis codes
        # BTN_TOUCH; X, Y and the multi-touch slot, position and tracking id
        self.screen = self._create(f"commander touchscreen{name}", (1, 3), (0x14A,), absolute=(0, 1, 0x2F, 0x35, 0x36, 0x39),
                                   direct=True)
        # pen near, tip, side button; X, Y, pressure and tilt
        try:
            self.stylus = self._create(f"commander pen{name}", (1, 3), (0x140, 0x14A, 0x14B),
                                       absolute=(0, 1, 0x18, 0x1A, 0x1B), direct=True)
        except OSError:
            os.close(self.screen)
            raise

    @staticmethod
    def _create(label, types, keys, relative=(), absolute=(), direct=False):
        from fcntl import ioctl
        fd = os.open("/dev/uinput", os.O_WRONLY)
        try:
            for request, values in ((0x40045564, types), (0x40045565, keys),
                                    (0x40045566, relative), (0x40045567, absolute)):
                for value in values:
                    ioctl(fd, request, value)
            if direct:
                ioctl(fd, 0x4004556E, 1)  # INPUT_PROP_DIRECT: a touchscreen, not a touchpad
            for axis in absolute:
                # A touchscreen needs a size: 200 units per millimetre makes it about 33 cm.
                resolution = 200 if direct and axis in (0, 1, 0x35, 0x36) else 0
                low, high = 0, 9 if axis == 0x2F else 65535
                if axis in (0x1A, 0x1B):  # tilt in degrees, 57 to the radian
                    low, high, resolution = -90, 90, 57
                ioctl(fd, 0x401C5504, struct.pack("H2x6i", axis, 0, low, high, 0, 0, resolution))
            ioctl(fd, 0x405C5503, struct.pack("4H80sI", 6, 1, 1, 1, label.encode(), 0))
            ioctl(fd, 0x5501)
        except OSError:
            os.close(fd)
            raise
        return fd

    @staticmethod
    def _emit(fd, *events):
        if fd is not None:  # closed meanwhile, by another thread
            os.write(fd, b"".join(struct.pack("llHHi", 0, 0, *event) for event in (*events, (0, 0, 0))))

    def close(self):
        with self.lock:
            self.lift()
            os.close(self.screen)
            os.close(self.stylus)
            self.screen = self.stylus = None

    def _frame(self, slot, phase):
        x, y = (round(v * 65535) for v in self.fingers[slot])
        events = [(3, 0x2F, slot)]
        if phase == "down":
            self.tracked = (self.tracked + 1) % 65536
            events.append((3, 0x39, self.tracked))
        events += [(3, 0x39, -1)] if phase == "up" else [(3, 0x35, x), (3, 0x36, y)]
        if phase != "move" and len(self.fingers) == 1:
            events.append((1, 0x14A, int(phase == "down")))
        if phase != "up" and slot == min(self.fingers):  # the same for programs that know one finger
            events += [(3, 0, x), (3, 1, y)]
        self._emit(self.screen, *events)

    def _pen(self, before):
        if not self.ink:
            return self._emit(self.stylus, (3, 0x18, 0), (1, 0x14A, 0), (1, 0x14B, 0), (1, 0x140, 0))
        x, y, pressure, tilt_x, tilt_y, down, side = self.ink
        # The desktop goes by the pressure, not the tip, and takes under 5% for a pen that only hovers.
        force = round(max(pressure, 0.06) * 65535) if down else 0
        self._emit(self.stylus, (1, 0x140, 1), (3, 0, round(x * 65535)), (3, 1, round(y * 65535)), (3, 0x18, force),
                   (3, 0x1A, tilt_x), (3, 0x1B, tilt_y), (1, 0x14A, int(down)), (1, 0x14B, int(side)))


def put_on(device, monitor):
    """KDE: what this device touches is on that monitor, not on one that KDE picks. Raises OSError if that fails."""
    from fcntl import ioctl
    name = ioctl(device, 0x8040552C, bytes(64)).rstrip(b"\0").decode()  # UI_GET_SYSNAME
    for _ in range(20):  # KDE notices a new device a moment later
        for event in Path("/sys/class/input", name).glob("event*"):
            with contextlib.suppress(subprocess.TimeoutExpired):
                if not subprocess.run(["busctl", "--user", "set-property", "org.kde.KWin", f"/org/kde/KWin/InputDevice/{event.name}",
                                       "org.kde.KWin.InputDevice", "outputName", "s", monitor],
                                      stderr=subprocess.DEVNULL, timeout=5).returncode:
                    return
        time.sleep(0.1)
    raise OSError(f"KDE does not know the input device {name}")


class UInput(Screen):
    """Linux: a mouse, a keyboard and a touchscreen through /dev/uinput. Works on X11 and Wayland."""
    BUTTONS = (0x110, 0x112, 0x111)  # left, middle, right: browser button order

    def __init__(self):
        super().__init__()
        self.pointer = self._create("commander pointer", (1, 2, 3), self.BUTTONS, (6, 8), (0, 1))
        self.keyboard = self._create("commander keyboard", (1,), range(1, 128))
        self.table = None
        self.screens = {}  # the name of a guest's own monitor -> what touches only that
        self.changing = threading.Lock()  # one own_screen at a time

    def own_screen(self, monitor, on):
        with self.changing:
            old = self.screens.pop(monitor, None)
            if old:
                old.close()
            if on:
                screen = Screen(" " + monitor[-40:])  # KDE keeps its settings by this name
                try:
                    put_on(screen.screen, monitor)
                    put_on(screen.stylus, monitor)
                except OSError:
                    screen.close()
                    raise
                self.screens[monitor] = screen

    def lift(self):
        super().lift()
        for screen in tuple(self.screens.values()):
            screen.lift()

    def move(self, x, y):
        self._emit(self.pointer, (3, 0, round(x * 65535)), (3, 1, round(y * 65535)))

    def button(self, button, down):
        self._emit(self.pointer, (1, self.BUTTONS[button], int(down)))

    def scroll(self, dx, dy):
        self._emit(self.pointer, (2, 6, dx), (2, 8, dy))

    def key(self, name, down):
        self._emit(self.keyboard, (1, KEYCODES[name], int(down)))

    def text(self, text):
        if self.table is None:
            try:
                self.table = key_table(*host_layout(), wayland_keymap())
            except OSError:  # no libxkbcommon
                self.table = {}
        for code, modifiers in keystrokes(self.table, text):
            for key in (*modifiers, code):
                self._emit(self.keyboard, (1, key, 1))
            for key in (code, *reversed(modifiers)):
                self._emit(self.keyboard, (1, key, 0))
            time.sleep(.001)  # the kernel holds 64 events: of a long text, the desktop would miss some


class TouchInfo(ctypes.Structure):
    """Windows POINTER_TOUCH_INFO, in fixed-width types so that its layout can be checked anywhere."""
    _fields_ = [(name, kind) for names, kind in (
        ("type id frame flags", ctypes.c_uint32),
        ("device window", ctypes.c_void_p),
        ("x y himetric_x himetric_y raw_x raw_y raw_himetric_x raw_himetric_y", ctypes.c_int32),
        ("time history", ctypes.c_uint32), ("data", ctypes.c_int32), ("keys", ctypes.c_uint32),
        ("counter", ctypes.c_uint64),
        ("button_change padding touch_flags touch_mask", ctypes.c_uint32),
        ("left top right bottom raw_left raw_top raw_right raw_bottom", ctypes.c_int32),
        ("orientation pressure", ctypes.c_uint32)) for name in names.split()]


class PenInfo(ctypes.Structure):
    """Windows POINTER_TYPE_INFO holding a POINTER_PEN_INFO, checked the same way. Its union is as large as TouchInfo."""
    _fields_ = [("kind", ctypes.c_uint32), ("gap", ctypes.c_uint32),
                *TouchInfo._fields_[:[name for name, _ in TouchInfo._fields_].index("button_change") + 2],
                *((name, ctypes.c_uint32) for name in ("pen_flags", "pen_mask", "pressure", "rotation")),
                ("tilt_x", ctypes.c_int32), ("tilt_y", ctypes.c_int32), ("rest", ctypes.c_uint32 * 6)]


class WinInput(Touches):
    """Windows SendInput and InjectTouchInput."""
    BUTTONS = ((0x02, 0x04), (0x20, 0x40), (0x08, 0x10))  # (down, up) for left, middle, right

    def __init__(self):
        from ctypes import wintypes

        super().__init__()
        self.keeper = None
        self.modifiers = set()
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()  # touches are placed in real pixels
        user32.InitializeTouchInjection(10, 1)
        try:
            create = user32.CreateSyntheticPointerDevice
            create.restype = ctypes.c_void_p
            self.stylus = create(3, 1, 1)  # a pen
        except AttributeError:  # before Windows 10 version 1809
            self.stylus = None

        class MouseInput(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

        class KeyInput(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

        class Union(ctypes.Union):
            _fields_ = [("mouse", MouseInput), ("key", KeyInput)]

        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("union", Union)]

        def send(event):
            ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))

        self._mouse = lambda flags, x=0, y=0, data=0: send(
            Input(0, Union(mouse=MouseInput(x, y, data & 0xFFFFFFFF, flags, 0, 0))))
        self._key = lambda scan, flags: send(Input(1, Union(key=KeyInput(0, scan, flags, 0, 0))))

    def move(self, x, y):
        self._mouse(0x0001 | 0x8000 | 0x4000, round(x * 65535), round(y * 65535))  # move|absolute|virtualdesk

    def button(self, button, down):
        self._mouse(self.BUTTONS[button][0 if down else 1])

    def scroll(self, dx, dy):
        if dy:
            self._mouse(0x0800, data=dy * 120)
        if dx:
            self._mouse(0x1000, data=dx * 120)

    def _inject(self, changed=None, phase="move"):
        """One frame holds every finger that is down, with what happened to each."""
        flags = {"down": 0x10006, "move": 0x20006, "up": 0x40000}  # event, in range, in contact
        frame = (TouchInfo * len(self.fingers))()
        for info, (slot, (x, y)) in zip(frame, self.fingers.items()):
            info.type, info.id = 2, slot  # PT_TOUCH
            info.flags = flags[phase if slot == changed else "move"]
            info.x, info.y = self._pixel(x, y)
        ctypes.windll.user32.InjectTouchInput(len(frame), frame)

    @staticmethod
    def _pixel(x, y):
        metric = ctypes.windll.user32.GetSystemMetrics
        left, top, width, height = (metric(n) for n in (76, 77, 78, 79))  # all monitors together
        return left + round(x * (width - 1)), top + round(y * (height - 1))

    def _pen(self, before):
        if not self.stylus:  # then it is a mouse
            if self.ink:
                self.move(*self.ink[:2])
            was, now = bool(before and before[5]), bool(self.ink and self.ink[5])
            if was != now:
                self.button(0, now)
            return
        self._ink(self.ink or before, before)
        self._repeat()

    def _ink(self, ink, before):
        x, y, pressure, tilt_x, tilt_y, down, side = ink
        was, near = bool(before and before[5]), self.ink is not None
        down = down and near
        info = PenInfo(kind=3, type=3, id=0, pen_flags=int(side), pen_mask=13,  # pressure and both tilts
                       pressure=round(pressure * 1024) if down else 0, tilt_x=tilt_x, tilt_y=tilt_y)
        info.flags = ((0x10000 if down and not was else 0x40000 if was and not down else 0x20000)  # down, up, update
                      | (2 if near else 0) | (4 if down else 0))  # in range, in contact
        info.x, info.y = self._pixel(x, y)
        ctypes.windll.user32.InjectSyntheticPointerInput(ctypes.c_void_p(self.stylus), ctypes.byref(info), 1)

    def _frame(self, slot, phase):
        if phase == "up":
            self._inject()  # Windows rejects a lift anywhere but where the finger was last
        self._inject(slot, phase)
        self._repeat()

    def _repeat(self):
        if self.keeper is None:
            self.keeper = threading.Thread(target=self._keep, daemon=True)
            self.keeper.start()

    def _keep(self):
        """Windows drops a contact that is not repeated, so a finger or pen held still has to be."""
        while True:
            time.sleep(0.05)
            with self.lock:
                if not self.fingers and not self.ink:
                    self.keeper = None
                    return
                if self.fingers:
                    self._inject()
                if self.ink and self.stylus:
                    self._ink(self.ink, self.ink)

    def key(self, name, down):
        extended = name in _EXTENDED
        scan = _EXTENDED[name][1] if extended else KEYCODES[name]
        self._key(scan, 0x0008 | (0x0001 if extended else 0) | (0 if down else 0x0002))  # scancode
        if name.startswith(("Control", "Alt", "Meta")):
            (self.modifiers.add if down else self.modifiers.discard)(name)

    def text(self, text):
        user32 = ctypes.windll.user32
        units = text.replace("\n", "\r").encode("utf-16-le")
        for (unit,) in struct.iter_unpack("<H", units):
            # Shortcuts such as Ctrl+C need the real key: programs ignore a modifier held over a unicode event.
            key = user32.VkKeyScanW(unit) & 0xFFFF if self.modifiers else 0xFFFF
            if key < 0x200:  # no modifier (0) or Shift (1) in the high byte; -1 if the layout lacks it
                scans = [*([0x2A] if key & 0x100 else []), user32.MapVirtualKeyW(key & 0xFF, 0)]
                for scan in scans:
                    self._key(scan, 0x0008)
                for scan in reversed(scans):
                    self._key(scan, 0x000A)
                continue
            self._key(unit, 0x0004)  # unicode
            self._key(unit, 0x0006)


def open_input():
    """Return (backend or None, message for the host app)."""
    try:
        if sys.platform == "win32":
            return WinInput(), "Remote control: on"
        if sys.platform == "linux":
            return UInput(), "Remote control: on"
        return None, "View only: remote control is not supported on this OS"
    except OSError as error:
        return None, f"View only: cannot open /dev/uinput ({error.strerror}). See README."


# Whoever sits at this computer may create input devices, from now on. 60 comes before the system's own rule 73,
# which gives out the access; static_node keeps the device there after a restart, before the driver is loaded.
RULE = 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"'
RULE_FILE = "/etc/udev/rules.d/60-commander-uinput.rules"


def allow_input():
    """Linux: ask for the administrator's password once and set that rule. Returns the backend, or None."""
    script = (f"echo '{RULE}' > {RULE_FILE} && udevadm control --reload; modprobe uinput; "
              "udevadm trigger --settle --sysname-match=uinput")
    try:
        subprocess.run(["pkexec", "sh", "-c", script], stdout=subprocess.DEVNULL, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for _ in range(10):  # the access arrives a moment later
        backend, _status = open_input()
        if backend:
            return backend
        time.sleep(0.3)
    return None


def apply_input(backend, event, keyboard, held):
    """Check one event from a guest, then inject it. Keys are accepted only if `keyboard` is true.
    `held` collects what is down, as (method, name), for the caller to release."""
    def press(method, name, down):
        method(name, down)
        (held.add if down else held.discard)((method, name))

    kind = event["t"]
    if event.get("screen"):  # the touchscreen of a guest's own monitor
        backend = backend.screens[event["screen"]]
    if kind == "scroll":
        backend.scroll(*(max(-20, min(20, int(event[k]))) for k in ("dx", "dy")))
    elif kind == "key":
        if keyboard and event["code"] in KEYCODES:
            press(backend.key, event["code"], bool(event["down"]))
    elif kind == "text":
        if keyboard:
            backend.text(str(event["text"])[:1000])
    elif kind in ("touch", "slide"):
        slot = int(event["i"])
        if 0 <= slot < 10:
            backend.touch(slot, *(max(0.0, min(1.0, float(event[k]))) for k in ("x", "y")),
                          bool(event["down"]) if kind == "touch" else None)
    elif kind in ("pen", "stroke"):
        x, y, pressure = (max(0.0, min(1.0, float(event[k]))) for k in ("x", "y", "p"))
        tilt = (max(-90, min(90, int(event[k]))) for k in ("tx", "ty"))
        backend.pen(x, y, pressure, *tilt, bool(event["down"]) if kind == "pen" else None, bool(event["side"]))
    elif kind == "penaway":
        backend.pen_away()
    else:
        backend.move(*(max(0.0, min(1.0, float(event[k]))) for k in ("x", "y")))
        if kind in ("down", "up"):
            button = int(event["b"])
            if button in (0, 1, 2):
                press(backend.button, button, kind == "down")
