"""Linux (Wayland): asks the desktop for a screen to film, and on KDE for a new monitor of a guest's size.
A part of sender.py that needs only PyGObject, so monitors work without GStreamer too."""
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

PORTAL = "org.freedesktop.portal."
printing = threading.Lock()


def tell(**message):
    with printing:
        print(json.dumps(message), flush=True)


class Portal:
    """Asks the desktop for a screen. The user picks it in the desktop's own dialog."""

    def __init__(self, done, kinds=7, bus=None, film=True, **options):
        """`film`: False if somebody else does that, so only the monitor is wanted."""
        self.bus, self.done = bus or Gio.bus_get_sync(Gio.BusType.SESSION), done
        self.session, self.film = None, film
        self.options = {"types": GLib.Variant("u", kinds), "cursor_mode": GLib.Variant("u", 2), **options}  # the pointer is in the picture
        self.request("CreateSession", "(a{sv})", (), self.created,
                     session_handle_token=GLib.Variant("s", f"commander{time.monotonic_ns()}"))

    def call(self, method, kind, arguments):
        return self.bus.call_sync(PORTAL + "Desktop", "/org/freedesktop/portal/desktop", PORTAL + "ScreenCast", method,
                                  GLib.Variant(kind, arguments), None, Gio.DBusCallFlags.NONE, 5000, None).unpack()

    def request(self, method, kind, arguments, then, **options):
        """The answer comes as a signal, on a path that we can know before asking."""
        token = f"commander{time.monotonic_ns()}"
        path = f"/org/freedesktop/portal/desktop/request/{self.bus.get_unique_name()[1:].replace('.', '_')}/{token}"

        def answered(_bus, _sender, _path, _interface, _signal, answer):
            self.bus.signal_unsubscribe(number)
            code, results = answer.unpack()
            if code:
                return self.done(None, "cancelled")
            try:
                then(results)
            except Exception as error:  # the page waits for an answer, whatever it is
                self.done(None, getattr(error, "message", None) or str(error))
        number = self.bus.signal_subscribe(PORTAL + "Desktop", PORTAL + "Request", "Response", path, None,
                                           Gio.DBusSignalFlags.NONE, answered)
        self.call(method, kind, (*arguments, {"handle_token": GLib.Variant("s", token), **options}))

    def created(self, results):
        self.session = results["session_handle"]
        self.bus.signal_subscribe(PORTAL + "Desktop", PORTAL + "Session", "Closed", self.session, None,
                                  Gio.DBusSignalFlags.NONE, lambda *_: self.done(None, "ended"))
        self.request("SelectSources", "(oa{sv})", (self.session,), self.selected, **self.options)

    def selected(self, _results):
        self.request("Start", "(osa{sv})", (self.session, ""), self.started)

    def started(self, results):
        if not self.film:
            return self.done("", None)
        node = results["streams"][0][0]
        answer, fds = self.bus.call_with_unix_fd_list_sync(
            PORTAL + "Desktop", "/org/freedesktop/portal/desktop", PORTAL + "ScreenCast", "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (self.session, {})), None, Gio.DBusCallFlags.NONE, 5000, None, None)
        self.done(f"pipewiresrc fd={fds.get(answer.unpack()[0])} path={node} do-timestamp=true min-buffers=4", None)

    def close(self):
        if self.session:
            try:
                self.bus.call_sync(PORTAL + "Desktop", self.session, PORTAL + "Session", "Close", None, None,
                                   Gio.DBusCallFlags.NONE, 1000, None)
            except GLib.Error:
                pass  # closed already


def outputs():
    """KDE's monitors: number -> what it says about each."""
    found = subprocess.run(["kscreen-doctor", "-j"], capture_output=True, timeout=5, check=True).stdout
    return {output["id"]: output for output in json.loads(found)["outputs"]}


def places():
    """KDE's monitors that are on: their names, the size of their picture, and where on the desktop they are."""
    found = []
    try:
        for output in filter(lambda output: output["enabled"], outputs().values()):
            size = output["size"]["width"], output["size"]["height"]
            if output["rotation"] in (2, 8, 32, 128):  # on its side
                size = size[::-1]
            found.append({"name": output["name"], "picture": size, "left": output["pos"]["x"], "top": output["pos"]["y"],
                          "width": size[0] / output["scale"], "height": size[1] / output["scale"]})
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:  # the page waits for an answer
        print(f"Could not list the monitors: {error}", file=sys.stderr)
        return []
    return found


class Monitor(Portal):
    """KDE: a new monitor that exists until close(). Once the user has allowed it, `token` brings it back without asking."""

    def __init__(self, done, guest, name, token=None, film=True, **size):
        self.size, self.token, self.name, self.number = size, token, None, None
        self.before = outputs().keys()
        # KDE names a monitor after the program that asks, and keeps its place and scale under that name. So each guest
        # is a program of its own here, with its own connection. The portal only knows programs that have such a file.
        program = f"dev.commander.monitor.g{hashlib.sha256(guest.encode()).hexdigest()[:12]}"
        bus = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION),
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION)
        self.entry = Path(GLib.get_user_data_dir(), "applications", program + ".desktop")
        self.entry.parent.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^\w .-]", "", name)[:40]  # it comes from the other device
        self.entry.write_text(f"[Desktop Entry]\nType=Application\nName=Commander ({name})\nExec=true\nNoDisplay=true\n", encoding="utf-8")
        for _ in range(10):
            try:
                bus.call_sync(PORTAL + "Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.host.portal.Registry",
                              "Register", GLib.Variant("(sa{sv})", (program, {})), None, Gio.DBusCallFlags.NONE, 5000, None)
                break
            except GLib.Error:  # the file is not noticed yet, or an old portal: then a second monitor gets the same name
                time.sleep(.05)
        options = {"restore_token": GLib.Variant("s", token)} if token else {}
        try:
            super().__init__(done, 4, bus, film, persist_mode=GLib.Variant("u", 2), **options)  # 4: a new monitor
        except Exception:  # nobody could close() this
            self.entry.unlink(missing_ok=True)
            bus.close_sync()
            raise

    def started(self, results):
        self.entry.unlink(missing_ok=True)
        new = {number: output["name"] for number, output in outputs().items() if number not in self.before}
        self.number = next((n for n in new if new[n].endswith(self.entry.stem)), max(new))
        self.name = new[self.number]
        self.resize(**self.size, first=not self.token)
        self.token = results.get("restore_token")
        super().started(results)

    def resize(self, width, height, fps=60, zoom=1, first=False):
        """The desktop's own size, 1920x1080, stays if it is too old for others. The zoom is only for the first time:
        from then on KDE has the one that the user chose."""
        def change(number, *changes):
            subprocess.run(["kscreen-doctor", *(f"output.{number}.{one}" for one in changes)], timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def across(output):
            return round(output["size"]["width"] / output["scale"])
        before = outputs()
        old = before[self.number]
        change(self.number, f"addCustomMode.{width}.{height}.{fps * 1000}.full")
        change(self.number, f"mode.{width}x{height}@{fps}", *([f"scale.{zoom}"] if first else []))
        now = outputs()
        right = old["pos"]["x"] + across(old)
        wider = across(now[self.number]) - across(old)
        for number, other in before.items():  # those on its right move along, or they would show a part of it
            if number != self.number and other["enabled"] and other["pos"]["x"] >= right and number in now:
                x, y = other["pos"]["x"] + wider, other["pos"]["y"]
                if now[number]["pos"] != {"x": x, "y": y}:
                    change(number, f"position.{x},{y}")

    def close(self):
        self.entry.unlink(missing_ok=True)
        super().close()
        self.bus.close_sync()


def monitors_only(lines):
    """What sender.py does without GStreamer: it makes the monitors, and the browser films them."""
    made, loop = {}, GLib.MainLoop()

    def handle(message):
        number = message.get("media")

        def done(_source, error):
            if error:
                tell(media=number, ended=error)
                if number in made:
                    made.pop(number).close()
            else:
                tell(media=number, monitor=made[number].name, token=made[number].token)
        if message["do"] == "share":
            try:
                made[number] = Monitor(done, film=False, **message["monitor"])
            except Exception as error:  # the page waits for an answer, whatever it is
                tell(media=number, ended=str(error))
        elif message["do"] == "size" and number in made:
            made[number].resize(**message["size"])
        elif message["do"] == "stop" and number in made:
            made.pop(number).close()

    def read():
        for line in lines:
            message = json.loads(line)
            if message["do"] == "places":
                tell(places=places())
            else:
                GLib.idle_add(lambda message=message: handle(message) and False)
        GLib.idle_add(loop.quit)  # its connections close with it, and with them the monitors
    threading.Thread(target=read, daemon=True).start()
    loop.run()
