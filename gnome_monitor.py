"""GNOME (Wayland): keeps one virtual monitor for as long as this runs. Started by monitors.py with the system's
Python, because it needs PyGObject and GStreamer, which the standalone app does not contain."""
import signal
import sys

import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

NAME = "org.gnome.Mutter.ScreenCast"
width, height = sys.argv[1].split("x")
Gst.init(None)
loop, bus = GLib.MainLoop(), Gio.bus_get_sync(Gio.BusType.SESSION)


def call(path, interface, method, arguments=None):
    return bus.call_sync(NAME, path, interface, method, arguments, None, Gio.DBusCallFlags.NONE, 5000, None).unpack()


def show(_bus, _sender, _path, _interface, _signal, node):
    """The monitor gets its size from whoever reads its picture. Nobody looks at this one: the browser reads its own."""
    global picture
    picture = Gst.parse_launch(f"pipewiresrc path={node.unpack()[0]} ! video/x-raw,width={width},height={height},"
                               "max-framerate=60/1 ! fakesink sync=false")
    picture.set_state(Gst.State.PLAYING)


session, = call("/org/gnome/Mutter/ScreenCast", NAME, "CreateSession", GLib.Variant("(a{sv})", ({},)))
stream, = call(session, NAME + ".Session", "RecordVirtual",
               GLib.Variant("(a{sv})", ({"is-platform": GLib.Variant("b", True)},)))
bus.signal_subscribe(NAME, NAME + ".Stream", "PipeWireStreamAdded", stream, None, Gio.DBusSignalFlags.NONE, show)
bus.signal_subscribe(NAME, NAME + ".Session", "Closed", session, None, Gio.DBusSignalFlags.NONE,
                     lambda *_: loop.quit())
call(session, NAME + ".Session", "Start")
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
loop.run()
