#!/usr/bin/env python3
"""Commander: use any device with a browser as a second screen. Standard library only.

This starts the server written in Rust (rust/) in its place. Where that is missing or does not run, or with --python,
this file is the server. Both do the same: a change to one belongs in the other, and test.py runs the same checks on both."""
import argparse
import base64
import collections
import hashlib
import json
import os
import plistlib
import queue
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from inputs import allow_input, apply_input, open_input
import bundle
import cable
import monitors
import qr
import relay

ROOT = Path(__file__).resolve().parent
DATA = Path.home() / ".commander"
MAX_BODY = 256 * 1024
CLOSE_DELAY = 35  # seconds a silent guest is kept; guests poll at least every 20
DISCOVERY_PORT = 47811
# Films and compresses the screen in place of the browser. Only the Wayland desktops have a dialog to pick a screen.
SENDER = ["/usr/bin/python3", str(ROOT / "sender.py")] if os.environ.get("WAYLAND_DISPLAY") and sys.platform == "linux" else []
MDNS = re.compile(r"(a=candidate:\S+ \d+ \S+ \d+ )[\w-]+\.local\b")


# ---------- paired devices ----------

def private_write(path, text):
    """Write a file only this user can read, without ever leaving it half written."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")  # the control window may write the same file now
    opened = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(opened, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_devices(store):
    """id -> {"name", "token"}. A damaged file is set aside: its devices pair again, and the server still starts."""
    try:
        devices = json.loads(store.read_text(encoding="utf-8"))
        if all(isinstance(d["name"], str) and isinstance(d["token"], str) for d in devices.values()):
            return devices
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    aside = store.with_name(store.name + ".damaged")
    os.replace(store, aside)
    print(f"The list of paired devices was damaged and is now {aside}. Devices must pair again.")
    return {}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ---------- web server ----------
# A session is one open guest page. Its state is one of:
#   pending       typed the right PIN, waits for Accept or Reject on the host
#   connected     the host page streams to it
#   disconnected  paired and online, but not streaming
#   rejected / forgotten   final; the guest has been told

class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, backend, input_status, lan_ip, store, tls=None, close_delay=CLOSE_DELAY):
        super().__init__(address, Handler)
        self.close_delay = close_delay
        self.monitors, self.audio_module = [], None
        self.backend, self.input_status, self.lan_ip = backend, input_status, lan_ip
        self.passes = relay.Passes()
        self.new_pin()
        self.host_key = secrets.token_urlsafe(24)
        self.changed = threading.Condition()  # guards everything below
        self.stopping = False
        self.on = True  # False: stopped from the host app, which is then the only one that gets an answer
        self.extend = []  # sizes of the virtual monitors to have from the start
        self.power = threading.Lock()  # one start or stop at a time, so that monitors are not added twice
        self.output = collections.deque(maxlen=200)  # what was printed, for the host app
        self.login = None  # the command that starts this at login
        self.show_window = None  # brings the control window to the front, if that is what started this
        self.secure(tls)
        self.open = True  # False: only devices that are here already may (re)connect
        self.version = 0
        self.epoch = 0  # a new value makes the host page start a fresh video connection
        self.sessions = {}  # session key -> session
        self.replaced = {}  # device id -> the key of its session that a newer one replaced
        self.store = store
        self.devices = read_devices(store)  # "once" marks one that is not saved and ends with its session

    def secure(self, tls):
        """With `tls` from load_tls(), or without encryption if None."""
        self.tls, self.fingerprint = tls or (None, "")
        # A phone keeps its pairing per address, so each computer gets a port of its own on the phone.
        phone_port = 20000 + zlib.crc32((self.fingerprint or socket.gethostname()).encode()) % 40000
        self.cable = cable.Cable(self.server_address[1], phone_port, "https" if tls else "http", self.cable_changed)
        self.local_name = None
        # Only with encryption: elsewhere another computer may use this name, and the certificate gives it away.
        if tls:
            threading.Thread(target=self.find_name, daemon=True).start()

    def turn_off(self):
        """Stop from the host app: for everybody else the server is gone, but the host app can start it again."""
        with self.changed:
            self.on = False
            for key in list(self.sessions):
                self.sessions[key]["queue"].put({})  # ends its long poll, so the guest notices
                self.end(key)
            self.bump()
        self.clean_up()

    def turn_on(self, tls):
        self.output.clear()
        self.add_extended()
        self.secure(tls)
        with self.changed:
            self.new_pin()
            self.on = True
            self.announce()
            self.bump()

    def announce(self):
        addresses = ", ".join(f"{ip}:{self.server_address[1]}" for ip in lan_addresses() or [self.lan_ip])
        print(f"Guest address         {addresses}\nPIN                   {self.pin}\n{self.input_status}")
        print(f"Encrypted. Certificate fingerprint {self.fingerprint}" if self.tls else
              "Not encrypted, and guests cannot type. Use --encrypt for both.", flush=True)

    def add_extended(self):
        for size in self.extend:
            if not self.add_monitor(size):
                self.clean_up()
                raise OSError("--extend could not add a monitor of that size. On KDE it needs krfb, on Windows a driver. See README.")

    def add_monitor(self, size, owner=None):
        """`owner`: the device it is for, if any."""
        if self.stopping:  # nobody would remove it
            return False
        number = max((number for number, _, _ in self.monitors), default=0) + 1
        monitor = monitors.start(size, number)
        if monitor:
            self.monitors.append((number, owner, monitor))
        return bool(monitor)

    def remove_monitors(self, which=lambda owner: True):
        # Windows can only remove the newest. One that others came after stays without an owner until they are gone.
        # shortcut: it stays visible until then. Tell them apart once the driver can.
        self.monitors[:] = [(number, "" if which(owner) else owner, monitor) for number, owner, monitor in self.monitors]
        for entry in reversed([entry for entry in self.monitors if entry[1] == ""]):
            if getattr(entry[2], "newest", False) and entry is not self.monitors[-1]:
                continue
            self.monitors.remove(entry)
            try:
                entry[2].terminate()
            except (OSError, ValueError, subprocess.SubprocessError):
                pass  # the desktop is gone already

    def clean_up(self):
        """Give back what this added to the system."""
        self.cable.turn(False)
        self.remove_monitors()
        if self.audio_module:
            subprocess.run(["pactl", "unload-module", self.audio_module], check=False)
            self.audio_module = None

    def new_pin(self):
        self.pin = f"{secrets.randbelow(10**6):06}"
        self.failures = {}

    def finish_request(self, request, client_address):
        """Runs in the request's thread. One port serves TLS, plain HTTP and the video of phones on a cable."""
        if not self.on and client_address[0] != "127.0.0.1":
            return
        secure = None
        request.settimeout(60)
        try:
            first = request.recv(1, socket.MSG_PEEK)
            if first == b"\x16" and self.tls:  # a TLS handshake
                request = secure = self.tls.wrap_socket(request, server_side=True)
        except OSError:
            return
        if first == b"\x00":  # neither starts like this, the relay's protocol does
            if self.cable.off and client_address[0] == "127.0.0.1":
                relay.serve(request, self.passes, lan_address())
            return
        try:
            super().finish_request(request, client_address)
        finally:
            if secure:
                secure.close()

    def handle_error(self, request, client_address):
        # A guest that closes during a long poll is normal, not worth a traceback.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)

    def cable_changed(self):
        with self.changed:
            self.bump()

    def bump(self):
        self.version += 1
        self.changed.notify_all()

    def save(self):
        private_write(self.store, json.dumps({i: d for i, d in self.devices.items() if not d.get("once")}))

    def find(self, device_id):
        return next((s for s in self.sessions.values() if s["id"] == device_id), None)

    def set_state(self, session, state, **extra):
        if state == "connected":
            self.epoch += 1
            session["epoch"] = self.epoch
        session["state"] = state
        session["queue"].put({"state": state, **extra})
        self.bump()

    def end(self, key):
        """The guest is gone. One that was allowed once has to ask again."""
        session = self.sessions.pop(key)
        self.passes.users.pop(session.get("pass"), None)
        device_id = session["id"]
        if self.devices.get(device_id, {}).get("once"):
            del self.devices[device_id]

    def disconnect(self, session):
        if self.devices[session["id"]].get("once"):
            self.forget(session["id"])
        else:
            self.set_state(session, "disconnected")

    def forget(self, device_id):
        if self.devices.pop(device_id, None):
            self.save()
        session = self.find(device_id)
        if session:
            self.set_state(session, "forgotten")
        self.bump()

    def find_name(self):
        """A name like pc.local stays the same on every network, so a guest that used it stays paired on all.
        Not every system announces one, and asking can take seconds."""
        name = socket.gethostname().split(".")[0].lower() + ".local"
        try:
            if not socket.gethostbyname(name).startswith("127."):
                self.local_name = name
        except (OSError, UnicodeError):
            pass

    def addresses(self):
        """Where guests can reach this computer, the usual network first."""
        current = lan_address()  # not the one from start-up: the network may have changed
        found = sorted(lan_addresses() or [current], key=lambda ip: ip != current)
        return found + [self.local_name] if self.local_name else found

    def pairing_link(self, ip):
        """What the QR code holds. After "#", so the PIN is never sent as part of a request."""
        scheme, proof = ("https", f"&fp={self.fingerprint}") if self.tls else ("http", "")
        return f"{scheme}://{ip}:{self.server_address[1]}/#pin={self.pin}{proof}"

    def listing(self):
        """What the host app shows: every live guest, then paired devices that are offline."""
        oldest = time.monotonic() - self.close_delay
        for key in [k for k, s in self.sessions.items() if s["seen"] < oldest]:
            self.end(key)
        live = [{"id": s["id"], "name": s["name"], "ip": s["client_ip"], "state": s["state"],
                 "epoch": s["epoch"], "answer": s["answer"], "paired": s["id"] in self.devices,
                 "screen": s["screen"], "once": self.devices.get(s["id"], {}).get("once", False)}
                for s in self.sessions.values() if s["state"] not in ("rejected", "forgotten")]
        online = {d["id"] for d in live}
        return live + [{"id": i, "name": d["name"], "state": "offline", "paired": True}
                       for i, d in self.devices.items() if i not in online]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    disable_nagle_algorithm = True  # replies are small and latency matters more than packet count

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", content_type="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """True for this machine's own browser. The Host check stops DNS rebinding."""
        port = self.server.server_address[1]
        return (self.client_address[0] == "127.0.0.1"
                and self.headers.get("Host") in (f"localhost:{port}", f"127.0.0.1:{port}"))

    def is_host(self):
        key = self.headers.get("X-Key", "")
        return self.local() and secrets.compare_digest(key.encode(), self.server.host_key.encode())

    def session(self):
        session = self.server.sessions.get(self.headers.get("X-Key", ""))
        if session:
            session["seen"] = time.monotonic()
        return session

    def body(self):
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= MAX_BODY:
            raise ValueError("bad length")
        return json.loads(self.rfile.read(length))

    def insecure(self):
        """Encryption is on and this request from another device came without it."""
        return self.server.tls and not isinstance(self.connection, ssl.SSLSocket) and not self.local()

    def do_GET(self):
        server, url = self.server, urlsplit(self.path)
        if self.insecure():
            self.send_response(301)
            self.send_header("Location", f"https://{self.headers.get('Host', '')}{self.path}")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif url.path == "/":
            self.reply(200, (ROOT / "view.html").read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/icon.svg":
            self.reply(200, (ROOT / "assets" / "icon.svg").read_bytes(), "image/svg+xml")
        elif url.path == "/icon.png":  # iOS takes no SVG
            self.reply(200, (ROOT / "assets" / "icon-512.png").read_bytes(), "image/png")
        elif url.path == "/common.js":
            self.reply(200, bundle.script().encode(), "text/javascript; charset=utf-8")
        elif url.path == "/pages":  # help, about, settings and the other pages
            self.reply(200, bundle.page().encode(), "text/html; charset=utf-8")
        elif url.path == "/theme.css":
            self.reply(200, (ROOT / "theme.css").read_bytes(), "text/css; charset=utf-8")
        # The key in the link keeps other user accounts on this computer out.
        elif self.path == f"/host?key={server.host_key}" and self.local():
            page = (ROOT / "host.html").read_text(encoding="utf-8")
            no_input = "input.uinput" if sys.platform == "linux" else "input.unsupported"
            config = {"key": server.host_key, "input": "input.on" if server.backend else no_input,
                      "fingerprint": server.fingerprint, "paired": bool(server.devices), "window": bool(server.show_window),
                      "addresses": server.addresses(), "port": server.server_address[1],
                      "linux": sys.platform == "linux", "windows": sys.platform == "win32", "sender": bool(SENDER),
                      "allow": can_allow_input() and not server.backend}
            self.reply(200, page.replace("__CONFIG__", json.dumps(config)).encode(), "text/html; charset=utf-8")
        # The pairing QR code holds the PIN, so it is for the host app only. An <img> sends no headers.
        elif url.path == "/qr.svg" and self.local():
            query = parse_qs(url.query)
            key, ip = query.get("key", [""])[0], query.get("address", [""])[0]
            if not secrets.compare_digest(key.encode(), server.host_key.encode()) or ip not in server.addresses():
                return self.reply(404)
            self.reply(200, qr.svg(server.pairing_link(ip)).encode(), "image/svg+xml")
        # Browsers cannot set headers on a WebSocket, so the host key comes in the query.
        elif self.path == f"/input?key={server.host_key}" and self.local():
            self.input_socket()
        elif self.path == f"/sender?key={server.host_key}" and self.local() and SENDER:
            self.sender_socket()
        elif url.path == "/devices" and self.is_host():
            since = parse_qs(url.query).get("since", [""])[0]
            with server.changed:
                server.changed.wait_for(lambda: str(server.version) != since, timeout=10)
                result = {"version": server.version, "pin": server.pin, "stopping": server.stopping,
                          "open": server.open, "cable": server.cable.state,
                          "devices": server.listing(), "running": server.on, "output": "".join(server.output)}
            saved = prefs().read("host")  # the control window may have changed it
            result["encrypt"], result["boot"] = saved.get("encrypt", bool(server.tls)), saved.get("boot", False)
            result["addresses"] = server.addresses()  # networks come and go: Wi-Fi, USB tethering
            result["virtual"] = monitors.kind()  # so may the driver for it
            self.reply(200, result)
        elif url.path == "/poll":
            session = self.session()
            if not session:  # replaced between two polls: it has to know, or it would come back
                return self.reply(200, {"state": "replaced"}) if self.headers.get("X-Key") in server.replaced.values() else self.reply(403)
            try:
                self.reply(200, session["queue"].get(timeout=20))
            except queue.Empty:
                self.reply(200, {})
        else:
            self.reply(404)

    def open_socket(self):
        """Turn this request into a WebSocket."""
        magic = self.headers.get("Sec-WebSocket-Key", "") + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(magic.encode()).digest()).decode())
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(None)

    def messages(self):
        """The texts that come in over the WebSocket, until it closes."""
        while len(head := self.rfile.read(2)) == 2:
            opcode, length = head[0] & 0x0F, head[1] & 0x7F
            if length == 126:
                length = int.from_bytes(self.rfile.read(2), "big")
            # Stop on close, and on frames a browser never sends here: unmasked or over 64 KiB.
            if opcode == 8 or head[1] & 0x7F == 127 or not head[1] & 0x80:
                break
            mask, data = self.rfile.read(4), self.rfile.read(length)
            if opcode == 1:
                yield bytes(byte ^ mask[i & 3] for i, byte in enumerate(data))

    def input_socket(self):
        """The host app streams input events over one WebSocket: no per-event request."""
        self.open_socket()
        held = set()
        try:
            for message in self.messages():
                backend = self.server.backend  # may come later, once the user allows it
                if not backend:
                    continue
                try:
                    apply_input(backend, json.loads(message), bool(self.server.tls), held)
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass  # one bad event must not cut off the rest
        finally:  # nothing stays down after the host app is gone, however it went
            for press, name in held:
                press(name, False)
            if self.server.backend:
                self.server.backend.lift()

    def sender_socket(self):
        """Connects the host page to sender.py, line by line, for as long as the page is open."""
        self.open_socket()
        sender = subprocess.Popen([*SENDER, str(DATA / "encoders")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

        def back():
            try:
                for line in sender.stdout:
                    line = line.strip()
                    size = (bytes([len(line)]) if len(line) < 126 else b"\x7e" + len(line).to_bytes(2, "big") if len(line) < 65536
                            else b"\x7f" + len(line).to_bytes(8, "big"))
                    self.wfile.write(b"\x81" + size + line)
                self.wfile.write(b"\x88\x00")  # it ended: close
            except (OSError, ValueError):
                pass  # the page is gone
        threading.Thread(target=back, daemon=True).start()
        try:
            for message in self.messages():
                sender.stdin.write(message + b"\n")
                sender.stdin.flush()
        except OSError:
            pass  # one of the two ended
        try:
            sender.stdin.close()  # it says goodbye to the guests and ends
        except OSError:
            pass
        try:
            sender.wait(3)
        except subprocess.TimeoutExpired:
            sender.kill()
            sender.wait()

    def do_POST(self):
        try:
            data = self.body()  # read it even to refuse it, or closing resets the connection and the answer can get lost
            if self.insecure():
                self.close_connection = True
                return self.reply(403)
            if self.path == "/admin" and self.is_host():
                result = self.admin(data)  # outside the lock: it runs other programs
            else:
                with self.server.changed:
                    result = self.post(data)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.close_connection = True
            result = 400, b""
        self.reply(*result)

    def admin(self, data):
        """Host app actions that are not about one connection."""
        server, action = self.server, data["action"]
        if action == "newpin":
            with server.changed:
                server.new_pin()
                server.bump()
        elif action == "open":
            with server.changed:
                server.open = bool(data["on"])
                server.bump()
        elif action == "arrange":  # what Win+P does; other systems have their own dialog
            if sys.platform != "win32" or data["mode"] not in ("extend", "clone"):
                return 409, {"code": "err.settings"}
            subprocess.Popen(["DisplaySwitch.exe", "/" + data["mode"]])
        elif action == "quit":
            threading.Thread(target=server.shutdown).start()
        elif action == "stop":
            with server.power:
                if server.on:
                    server.turn_off()
        elif action == "start":
            with server.power:
                if not server.on:
                    try:
                        encrypt = prefs().read("host").get("encrypt", bool(server.tls))
                        server.turn_on(load_tls(DATA) if encrypt else None)
                    except (OSError, SystemExit, subprocess.SubprocessError) as error:
                        print(f"Could not start: {error}")
                        return 409, {"code": "host.failed"}
        elif action == "encrypt":  # from the next start on
            prefs().save("host", encrypt=bool(data["on"]))
        elif action == "boot":
            try:
                autostart("commander-host", server.login, bool(data["on"]))
            except OSError as error:
                print(f"Could not change what starts at login: {error}")
                return 409, {"code": "host.failed"}
            prefs().save("host", boot=bool(data["on"]))
        elif action == "guest":
            subprocess.Popen(command("guest"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif action == "window" and server.show_window:
            server.show_window()
        elif action in ("settings", "hotspot"):
            if not open_settings(action):
                return 409, {"code": "err.settings"}
        elif action == "encoders":  # Linux: where the user's own go
            (DATA / "encoders").mkdir(parents=True, exist_ok=True)
            if not shutil.which("xdg-open"):
                return 409, {"code": "err.folder"}
            subprocess.Popen(["xdg-open", str(DATA / "encoders")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif action == "cable":
            server.cable.turn(bool(data["on"]) and server.on)
        elif action == "input":  # Linux: asks for the administrator's password
            server.backend = server.backend or allow_input()
            if not server.backend:
                return 409, {"code": "err.input"}
        elif action == "driver":  # Windows
            try:
                monitors.install_driver(DATA)
            except (OSError, ValueError) as error:
                print(f"Could not set up the driver: {error}")
                return 409, {"code": "err.driver"}
        elif action == "monitor":
            if monitors.kind() == "krfb":
                return 409, {"code": "err.krfb"}
            with server.power:
                if not server.on or not server.add_monitor(str(data["size"]), data.get("for")):
                    return 409, {"code": "err.monitor"}
        elif action == "unmonitor":
            with server.power:
                server.remove_monitors(lambda owner: owner == str(data["for"]))
        elif action == "touchscreen":  # KDE: one that only touches this monitor
            try:
                server.backend.own_screen(str(data["screen"]), bool(data["on"]))
            except (AttributeError, OSError):  # none at all, or not here
                return 409, {"code": "err.input"}
        elif action == "audio":
            with server.power:
                if server.on and not server.stopping:  # otherwise nobody would remove it
                    server.audio_module = server.audio_module or start_audio_source()
                if not server.audio_module:
                    return 409, {"code": "err.audio"}
        else:
            return 400, {}
        return 200, {}

    def post(self, data):
        """Return (status, body). Runs with the server lock held."""
        server = self.server
        if self.path == "/join":
            return self.join(data)
        if self.path in ("/guest", "/answer"):
            session = self.session()
            if not session:
                return 403, {}
            if self.path == "/answer":
                sdp = MDNS.sub(rf"\g<1>{session['client_ip']}", data["sdp"])
                session["answer"] = {"sdp": sdp, "offer": data["offer"]}
                server.bump()
                return 200, {}
            action, paired = data["action"], session["id"] in server.devices
            if action == "leave" or (action == "disconnect" and session["state"] == "pending"):
                server.end(self.headers["X-Key"])
                server.bump()
            elif action == "unpair":
                server.forget(session["id"])
            elif action == "connect" and paired:
                server.set_state(session, "connected")
            elif action == "disconnect" and paired:
                server.disconnect(session)
            else:
                return 409, {}
            return 200, {}
        if self.path == "/offer" and self.is_host():
            session = server.find(data["to"])
            if session and session["state"] == "connected":
                sdp = MDNS.sub(rf"\g<1>{session['server_ip']}", data["sdp"])
                message = {"sdp": sdp, "offer": data["offer"]}
                if session["phone_port"]:
                    server.passes.users.pop(session.get("pass"), None)
                    user, password = server.passes.add(sdp)
                    session["pass"] = user.encode()
                    message["relay"] = {"urls": f"turn:127.0.0.1:{session['phone_port']}?transport=tcp",
                                        "username": user, "credential": password}
                session["queue"].put(message)
            return 200, {}
        if self.path == "/control" and self.is_host():
            return self.control(data["action"], data["id"])
        return 403, {}

    def control(self, action, device_id):
        """The host user's buttons."""
        server = self.server
        session = server.find(device_id)
        state = session and session["state"]
        if action == "forget":
            server.forget(device_id)
        elif action in ("accept", "once") and state == "pending":
            token, once = secrets.token_urlsafe(24), action == "once"
            server.devices[device_id] = {"name": session["name"], "token": digest(token), "once": once}
            server.save()
            server.set_state(session, "connected", token=token, once=once)
        elif action == "reject" and state == "pending":
            server.set_state(session, "rejected")
        elif action == "connect" and state == "disconnected":
            server.set_state(session, "connected")
        elif action == "disconnect" and state == "connected":
            server.disconnect(session)
        else:
            return 409, {}
        return 200, {}

    def join(self, data):
        """A paired device shows its token. A new one needs the PIN, then the host's Accept."""
        server, ip = self.server, self.client_address[0]
        if "token" in data:
            hashed = digest(str(data["token"]))
            device_id = next((i for i, d in server.devices.items() if d["token"] == hashed), None)
            if not device_id:
                return 401, {}
            if not (server.open and server.on) and not server.find(device_id):
                return 503, {}
            name = server.devices[device_id]["name"]
            state = "disconnected" if data.get("standby") else "connected"
        else:
            if not (server.open and server.on):
                return 503, {}
            if server.failures.get(ip, 0) >= 5 or sum(server.failures.values()) >= 50:
                return 429, {}
            if not secrets.compare_digest(str(data["pin"]).encode(), server.pin.encode()):
                server.failures[ip] = server.failures.get(ip, 0) + 1
                return 403, {}
            device_id, state = secrets.token_hex(8), "pending"
            name = str(data.get("name", "")).strip()[:40] or "Unnamed device"
        # One session per device: a reloaded guest replaces its old one.
        for key in [k for k, s in server.sessions.items() if s["id"] == device_id]:
            server.replaced[device_id] = key  # first, as a poll looks for the session and then here
            old = server.sessions.pop(key)
            old["queue"].put({"state": "replaced"})  # if that is another window, it must not come back by itself
            server.passes.users.pop(old.get("pass"), None)
        # Browsers hide LAN addresses behind *.local names that often fail to resolve,
        # so remember the real ones and write them back into the SDP.
        client_ip = server.lan_ip if ip.startswith("127.") else ip
        server_ip = self.connection.getsockname()[0]
        server_ip = server.lan_ip if server_ip.startswith("127.") else server_ip
        # Through a cable the phone asks for its own port, not for this server's.
        phone_port = server.cable.phone_port if server.cable.off and ip == "127.0.0.1" and self.headers.get(
            "Host", "").endswith(f":{server.cable.phone_port}") else None
        if phone_port:
            server_ip = lan_address()  # where the relay will be, also if the network changed since the start
        key = secrets.token_urlsafe(24)
        session = {"phone_port": phone_port, "id": device_id, "name": name, "queue": queue.Queue(), "seen": time.monotonic(),
                   "client_ip": client_ip, "server_ip": server_ip, "epoch": 0, "answer": None, "state": state,
                   "screen": str(data.get("screen", ""))[:40]}
        server.sessions[key] = session
        server.set_state(session, state)
        return 200, {"key": key}


def prefs():
    """The module that keeps the switches. Not imported at the top: it needs this one."""
    import prefs
    return prefs


def keep_output(kept):
    """Also give what is printed from now on to `kept`."""
    for stream in filter(None, (sys.stdout, sys.stderr)):  # a windowed Python has neither
        def write(text, real=stream.write):
            kept.append(text)
            return real(text)
        stream.write = write


def program():
    """The file that starts this app again. An AppImage runs from a mount that is gone after it closes."""
    appimage, mount = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    # An AppImage that merely started us (a terminal, an editor) sets these too: only our own counts.
    if getattr(sys, "frozen", False) and appimage and mount and sys.executable.startswith(mount):
        return appimage
    return sys.executable


def command(role):
    """How to run server.py or guest.py again. The built app takes the role as its first argument."""
    if getattr(sys, "frozen", False):
        return [program(), role]
    return [sys.executable, str(ROOT / f"{role}.py")]


def find_browser():
    """A Chromium browser that can open a page as a standalone app window."""
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                 "microsoft-edge", "microsoft-edge-stable", "chrome", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    for name in ("Google Chrome", "Microsoft Edge", "Chromium"):  # macOS keeps them off the PATH
        for base in (Path("/Applications"), Path.home() / "Applications"):
            path = base / f"{name}.app" / "Contents" / "MacOS" / name
            if path.exists():
                return str(path)
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        for tail in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
            path = Path(os.environ.get(base, "/nonexistent")) / tail
            if path.exists():
                return str(path)
    return None


def open_app(url):
    """Open the host app. The URL holds a secret, so pass it through a private file,
    not the command line that other users can read."""
    browser = find_browser()
    if browser:
        redirect = DATA / "open.html"
        private_write(redirect, f'<meta http-equiv="refresh" content="0;url={url}">')
        # The field trial marks the video "show at once" (playout delay 0), so guests do not smooth it: about 10 ms less.
        # A browser that already runs ignores such options, hence a profile of its own.
        subprocess.Popen([browser, f"--app={redirect.as_uri()}", f"--user-data-dir={DATA / 'host-profile'}",
                          "--no-first-run", "--force-fieldtrials=WebRTC-ForceSendPlayoutDelay/min_ms:0,max_ms:0/"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return bool(browser)


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("10.255.255.255", 1))  # sends nothing, only picks the outgoing interface
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def lan_addresses():
    """Every IPv4 address a guest might reach, including USB tethering and Wi-Fi hotspots."""
    try:
        if sys.platform == "darwin":  # no `ip`, and the host name often gives only 127.0.0.1
            output = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=3).stdout
            return [a for a in re.findall(r"inet ([\d.]+) ", output) if not a.startswith(("127.", "169.254."))]
        if shutil.which("ip"):
            output = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"],
                                    capture_output=True, text=True, timeout=3).stdout
            return re.findall(r"inet ([\d.]+)/", output)
        return [a for a in socket.gethostbyname_ex(socket.gethostname())[2] if not a.startswith("127.")]
    except (OSError, subprocess.TimeoutExpired):
        return []


def answer_discovery(server, sock):
    """Guests broadcast "commander?" to find hosts."""
    while True:
        try:
            message, sender = sock.recvfrom(64)
            if message == b"commander?" and server.on:
                sock.sendto(json.dumps({"commander": 1, "name": socket.gethostname(), "port": server.server_address[1],
                                        "tls": bool(server.tls)}).encode(), sender)
        except OSError:
            if sock.fileno() < 0:
                return


def load_tls(folder):
    """(SSL context, certificate fingerprint). The self-signed certificate is made once."""
    certificate, key = folder / "tls.crt", folder / "tls.key"
    if not (certificate.exists() and key.exists()):
        if not shutil.which("openssl"):
            sys.exit("--encrypt needs the openssl program (on Windows it comes with Git: add it to PATH).")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        old = os.umask(0o077)
        try:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650",
                            "-subj", "/CN=Commander", "-keyout", str(key), "-out", str(certificate)],
                           check=True, capture_output=True)
        finally:
            os.umask(old)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    der = ssl.PEM_cert_to_DER_cert(certificate.read_text())
    return context, hashlib.sha256(der).hexdigest().upper()


def start_audio_source():
    """Linux: browsers hide "monitor" devices, so expose what the speakers play as a microphone."""
    try:
        # One left over from a server that was killed is reused, then removed on exit.
        loaded = subprocess.run(["pactl", "list", "short", "modules"], capture_output=True, text=True,
                                check=True, timeout=5).stdout
        for line in loaded.splitlines():
            if "source_name=commander_audio" in line:
                return line.split()[0]
        sink = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True,
                              check=True, timeout=5).stdout.strip()
        return subprocess.run(["pactl", "load-module", "module-remap-source", f"master={sink}.monitor",
                               "source_name=commander_audio",
                               "source_properties=device.description=CommanderAudio"],
                              capture_output=True, text=True, check=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def can_allow_input():
    return sys.platform == "linux" and bool(shutil.which("pkexec"))


def open_settings(action):
    """Extend, duplicate, arrangement, primary display and the Wi-Fi hotspot are the operating system's settings."""
    display = action == "settings"
    if sys.platform == "win32":
        os.startfile("ms-settings:display" if display else "ms-settings:network-mobilehotspot")
        return True
    for command in (["kcmshell6", "kcm_kscreen" if display else "kcm_networkmanagement"],
                    ["gnome-control-center", "display" if display else "wifi"],
                    ["open", "x-apple.systempreferences:com.apple."
                     + ("Displays-Settings" if display else "Sharing-Settings") + ".extension"]):
        if command[0] == "open" and sys.platform != "darwin":  # on Linux, another program
            continue
        if shutil.which(command[0]):
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    return False


def autostart(name, arguments, enabled):
    """Start `python arguments...` when the user logs in, or stop doing so."""
    if sys.platform == "win32":
        folder = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup"
        path, python = folder / f"{name}.bat", Path(sys.executable)
        if not getattr(sys, "frozen", False):
            python = python.with_name("pythonw.exe")  # no console window
        line = subprocess.list2cmdline([str(python), *arguments]).replace("%", "%%")
        content = f'@chcp 65001 >nul\n@start "" {line}\n'  # UTF-8: the path may have letters like "ñ"
    elif sys.platform == "darwin":
        path = Path.home() / "Library/LaunchAgents" / f"{name}.plist"
        content = plistlib.dumps({"Label": name, "ProgramArguments": [sys.executable, *arguments],
                                  "RunAtLoad": True}).decode()
    else:
        path = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / f"{name}.desktop"
        # Quoted for Exec, then escaped once more because every value in the file is.
        command = " ".join('"' + re.sub(r'(["`$\\])', r"\\\1", a).replace("\\", "\\\\").replace("%", "%%") + '"'
                           for a in (program(), *arguments))
        content = f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\n"
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    else:
        path.unlink(missing_ok=True)
    return path


def native():
    """The server written in Rust, if it is here and runs on this computer."""
    path = ROOT / ("commander-server.exe" if sys.platform == "win32" else "commander-server")  # in the built app
    if not path.exists():
        path = ROOT / "rust" / "target" / "release" / path.name
        if not path.exists():
            return None
        if any(source.stat().st_mtime > path.stat().st_mtime for source in (ROOT / "rust" / "src").rglob("*.rs")
               if source.parent.name != "vp8"):  # that is the encoder, a file of its own
            print("rust/ has changed since its server was built, so the Python one runs.")
            return None
    try:
        subprocess.run([str(path), "--check"], check=True, timeout=10, capture_output=True, text=True, env=native_environment())
    except (OSError, subprocess.SubprocessError) as error:
        print(f"The Rust server does not run here, so the Python one does. {error} {getattr(error, 'stderr', None) or ''}")
        return None
    return str(path)


def native_environment():
    """Tells the Rust server where the pages are and how to start this app again."""
    known = {"COMMANDER_ROOT": str(ROOT), "COMMANDER_PYTHON": sys.executable}
    if getattr(sys, "frozen", False):
        known["COMMANDER_APP"] = program()
    return {**{name: value for name, value in os.environ.items() if name != "COMMANDER_APP"}, **known}


def hand_over(path):
    """Become the Rust server. Windows cannot do that, so there this waits for it."""
    arguments = [path, *sys.argv[1:]]
    sys.stdout.flush()
    if sys.platform != "win32":
        os.execve(path, arguments, native_environment())
    import ctypes
    hidden = 0 if ctypes.windll.kernel32.GetConsoleWindow() else subprocess.CREATE_NO_WINDOW
    process = subprocess.Popen(arguments, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr, creationflags=hidden,
                               env=native_environment())
    while True:
        try:
            sys.exit(process.wait())
        except KeyboardInterrupt:
            pass  # it got that too, and cleans up


def main():
    path = None if "--python" in sys.argv else native()
    if path:
        hand_over(path)
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--encrypt", action="store_true",
                        help="HTTPS for guests; also allows them to type on this computer")
    parser.add_argument("--extend", metavar="WxH", action="append", default=[],
                        help="create a virtual monitor, repeat for more")
    parser.add_argument("--close-delay", type=int, default=CLOSE_DELAY, metavar="SECONDS",
                        help="how long to keep a guest that stopped responding (at least 25, or -1 for ever)")
    parser.add_argument("--autostart", choices=("on", "off"), help="start at login with these options, then exit")
    parser.add_argument("--no-app", action="store_true", help="do not open the host app window")
    parser.add_argument("--python", action="store_true", help="use this server, not the one written in Rust")
    parser.add_argument("--managed", action="store_true", help=argparse.SUPPRESS)  # used by host.py
    args = parser.parse_args()
    if args.close_delay == -1:
        args.close_delay = float("inf")
    if args.close_delay < 25:
        parser.error("--close-delay must be at least 25, or -1")

    if args.autostart:
        options = [a for i, a in enumerate(sys.argv[1:], 1)
                   if not a.startswith("--autostart") and sys.argv[i - 1] != "--autostart"]
        path = autostart("commander-host", [*command("server")[1:], *options], args.autostart == "on")
        print(f"Autostart {args.autostart}: {path}")
        return

    backend, status = open_input()
    tls = load_tls(DATA) if args.encrypt else None
    try:
        server = Server(("0.0.0.0", args.port), backend, status, lan_address(), DATA / "devices.json",
                        tls, args.close_delay)
    except OSError as error:
        sys.exit(f"Cannot use port {args.port} ({error.strerror}). Is Commander already running?")
    server.extend = args.extend
    try:
        server.add_extended()
    except OSError as error:
        sys.exit(str(error))
    discovery = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    discovery.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        discovery.bind(("", DISCOVERY_PORT))
        threading.Thread(target=answer_discovery, args=(server, discovery), daemon=True).start()
    except OSError:
        print("Discovery is off: its port is in use.")
    url = f"http://localhost:{args.port}/host?key={server.host_key}"
    server.login = [*command("server")[1:], *sys.argv[1:]]
    if args.managed:  # by host.py, which puts its own options first and reads these lines
        server.login = [*command("host")[1:], *sys.argv[1:sys.argv.index("--managed")]]
        server.show_window = lambda write=sys.stdout.write: (write("Show window\n"), sys.stdout.flush())
        print(f"Host app URL          {url}")
        # host.py stops the server by closing the pipe, which also happens if it crashes.
        threading.Thread(target=lambda: (sys.stdin.read(), server.shutdown()), daemon=True).start()
    keep_output(server.output)
    opened = not args.no_app and open_app(url)
    print(f"Host app              {'opened' if opened else url + '  (open in Chrome or Edge)'}")
    server.announce()
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # logout and `kill` clean up too
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        with server.changed:  # lets the host app close its window
            server.stopping = True
            server.bump()
        time.sleep(0.3)
        with server.power:  # a start may still be adding monitors
            server.clean_up()


if __name__ == "__main__":
    main()
