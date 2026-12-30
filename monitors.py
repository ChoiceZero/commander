"""Extra monitors that exist only in software, to extend the desktop onto a guest. Standard library only."""
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIPE = "MTTVirtualDisplayPipe"  # https://github.com/VirtualDrivers/Virtual-Display-Driver (MIT)
SETTINGS = Path("C:/VirtualDisplayDriver/vdd_settings.xml")
# The driver project's own signed setup program, always this exact file.
SETUP = ("https://github.com/VirtualDrivers/Virtual-Display-Driver/releases/download/26.12.3/"
         "VirtualDriverControl-2.0.1-x64.exe", "875b905fdc1b4b589f99bf96cdfa31cb3b813e7755738645326cee80e275f1cc")


class Undo:
    """A monitor made by a command. terminate() runs the one that removes it, like ending a process would."""

    def __init__(self, action, *arguments):
        self.terminate = lambda: action(*arguments)


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, timeout=5, check=True).stdout


def kind():
    """Which way of adding a monitor this desktop has. "" if none, "krfb" or "driver" if one can be installed."""
    if sys.platform == "win32":
        return "windows" if PIPE in os.listdir("//./pipe/") else "driver"
    if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
        return "sway"
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        return "hyprland"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    if not os.environ.get("WAYLAND_DISPLAY"):
        return ""
    if "KDE" in desktop:
        return "kde" if shutil.which("krfb-virtualmonitor") else "krfb"
    return "gnome" if "GNOME" in desktop and Path("/usr/bin/python3").exists() else ""


def start(size, number):
    """Add a monitor of "WIDTHxHEIGHT". Returns something with terminate(), or None if that did not work."""
    if not re.fullmatch(r"\d{3,5}x\d{3,5}", size):
        return None
    way = {"kde": kde, "gnome": gnome, "sway": sway, "hyprland": hyprland, "windows": windows}.get(kind())
    try:
        return way and way(size, number)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Could not add a monitor: {error}")
        return None


def lasting(command):
    """A monitor that exists while a program runs. None if the program gives up at once."""
    process = subprocess.Popen(command)
    try:
        process.wait(1.5)
        return None
    except subprocess.TimeoutExpired:
        return process


def kde(size, number):
    with socket.socket() as sock:
        sock.bind(("", 0))
        port = sock.getsockname()[1]
    # It also serves VNC, which we do not use: a random password keeps others out.
    return lasting(["krfb-virtualmonitor", "--name", f"commander{number}", "--resolution", size,
                    "--password", secrets.token_urlsafe(12), "--port", str(port)])


def gnome(size, number):
    return lasting(["/usr/bin/python3", str(ROOT / "gnome_monitor.py"), size])


def sized(monitor, *command):
    try:
        run(*command)
    except subprocess.SubprocessError:
        monitor.terminate()  # no monitor rather than one of the wrong size
        raise
    return monitor


def sway(size, number):
    def outputs():
        return {output["name"] for output in json.loads(run("swaymsg", "-r", "-t", "get_outputs"))}
    before = outputs()
    run("swaymsg", "create_output")
    name, = outputs() - before
    monitor = Undo(run, "swaymsg", "output", name, "unplug")
    return sized(monitor, "swaymsg", "--", "output", name, "mode", "--custom", size + "@60Hz")


def hyprland(size, number):
    name = f"commander{number}"
    run("hyprctl", "output", "create", "headless", name)
    monitor = Undo(run, "hyprctl", "output", "remove", name)
    return sized(monitor, "hyprctl", "keyword", "monitor", f"{name},{size}@60,auto,1")


def with_size(text, size):
    """The driver's settings with this size among the ones its monitors offer."""
    width, height = size.split("x")
    if re.search(rf"<width>{width}</width>\s*<height>{height}</height>", text):
        return text
    entry = f"<resolution><width>{width}</width><height>{height}</height><refresh_rate>60</refresh_rate></resolution>"
    return text.replace("</resolutions>", f"    {entry}\n    </resolutions>", 1)


def windows(size, number):
    text = SETTINGS.read_text(encoding="utf-8")
    if with_size(text, size) != text:
        try:
            SETTINGS.write_text(with_size(text, size), encoding="utf-8")
        except PermissionError:
            pass  # the monitor still comes, in one of the sizes the driver has
    count(1)
    monitor = Undo(count, -1)
    monitor.newest = True  # this removes the newest one, whichever that is. See Server.remove_monitors.
    return monitor


def count(change):
    """The driver keeps in its settings how many monitors it has."""
    now = int(re.search(r"<count>\s*(\d+)", SETTINGS.read_text(encoding="utf-8"))[1])
    tell(f"SETDISPLAYCOUNT {max(0, now + change)}")


def tell(command):
    with open(rf"\\.\pipe\{PIPE}", "r+b", buffering=0) as pipe:
        pipe.write(command.encode("utf-16-le"))
    time.sleep(1)  # it takes one command at a time, and restarts its monitors after each


def fetch(url, digest, path):
    """Download a file, and keep it only if it is exactly the expected one."""
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{url} is not the expected file")
        path.write_bytes(data)
    return path


def install_driver(folder):
    """Windows: open the driver's setup program, which asks for permission itself."""
    if platform.machine() != "AMD64":  # that program is for x64 only
        os.startfile("https://github.com/VirtualDrivers/Virtual-Display-Driver/releases/latest")
        return
    os.startfile(fetch(*SETUP, folder / "VirtualDriverControl.exe"))
