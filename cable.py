"""Android phones on a USB cable. adb makes a port of the phone lead here, then opens the guest app on it."""
import os
import shutil
import subprocess
import threading
from pathlib import Path

APPS = ("dev.commander.guest", "dev.commander.guest.modern")


def find_adb():
    name = "adb.exe" if os.name == "nt" else "adb"
    places = (Path.home() / "Android/Sdk", Path.home() / "Library/Android/sdk",
              Path(os.environ.get("LOCALAPPDATA", "/nonexistent")) / "Android/Sdk")
    return shutil.which("adb") or next((str(p) for p in (place / "platform-tools" / name for place in places)
                                        if p.exists()), None)


def phones(listing):
    """{serial: state} from `adb devices`, without phones connected over Wi-Fi."""
    rows = (line.split("\t") for line in listing.splitlines()[1:] if "\t" in line)
    return {serial: state for serial, state in rows if ":" not in serial and "._adb" not in serial}


class Cable:
    """Watches for phones while it is on. `state` is a message for the host app, `changed` is called with each new one."""

    def __init__(self, port, phone_port, scheme, changed):
        self.port, self.phone_port, self.scheme, self.changed = port, phone_port, scheme, changed
        self.state, self.off, self.adb = "", None, None

    def turn(self, on):
        if on and not self.off:
            self.off = threading.Event()
            threading.Thread(target=self.watch, args=(self.off,), daemon=True).start()
        elif not on and self.off:
            self.off.set()
            self.off = None
            self.say("")

    def say(self, state):
        if state != self.state:
            self.state = state
            self.changed()

    def run(self, *arguments):
        # No console window on Windows. Output goes nowhere for start-server, which leaves a program running.
        return subprocess.run([self.adb, *arguments], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                              timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def watch(self, off):
        ready = set()
        while not off.is_set():
            try:
                self.adb = self.adb or find_adb()
                if self.adb:
                    if not ready:
                        subprocess.run([self.adb, "start-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    found = phones(self.run("devices").stdout)
                    ready &= {serial for serial, state in found.items() if state == "device"}
                    for serial, state in found.items():
                        if state == "device" and serial not in ready and self.connect(serial):
                            ready.add(serial)
                    if not off.is_set():
                        self.say("usb.on" if ready else "usb.allow" if "unauthorized" in found.values() else "usb.wait")
                else:
                    self.say("usb.noAdb")
            except (OSError, subprocess.SubprocessError):
                pass  # adb is busy or was just stopped: ask again
            off.wait(2)
        for serial in ready:
            try:
                self.run("-s", serial, "reverse", "--remove", f"tcp:{self.phone_port}")
            except (OSError, subprocess.SubprocessError):
                pass

    def connect(self, serial):
        adb = lambda *arguments: self.run("-s", serial, *arguments)
        if adb("reverse", f"tcp:{self.phone_port}", f"tcp:{self.port}").returncode:
            return False
        address = f"127.0.0.1:{self.phone_port}"
        for app in APPS:
            if adb("shell", "pm", "path", app).stdout.strip():
                adb("shell", "am", "start", "-n", f"{app}/dev.commander.guest.MainActivity", "--es", "cable", address)
                return True
        adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"{self.scheme}://{address}/")
        return True
