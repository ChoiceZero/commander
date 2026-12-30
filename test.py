#!/usr/bin/env python3
"""Self-check for pairing, connection controls, signalling and input: python3 test.py"""
import ctypes
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
import xml.dom.minidom
from pathlib import Path

import bundle
import cable
import guest as guest_app
import inputs
import monitors
import prefs
import qr
import relay
import server as commander
import ui


class FakeInput:
    def __init__(self):
        self.events = []

    def move(self, x, y):
        self.events.append(("move", x, y))

    def button(self, button, down):
        self.events.append(("button", button, down))

    def scroll(self, dx, dy):
        self.events.append(("scroll", dx, dy))

    def key(self, name, down):
        self.events.append(("key", name, down))

    def text(self, text):
        self.events.append(("text", text))

    def touch(self, slot, x, y, down):
        self.events.append(("touch", slot, x, y, down))

    def lift(self):
        self.events.append(("lift",))


def start(store, tls=None):
    srv = commander.Server(("127.0.0.1", 0), FakeInput(), "test", "192.0.2.1", store, tls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def call(path, data=None, key=None, headers=None):
    headers = {**({"X-Key": key} if key else {}), **(headers or {})}
    body = None if data is None else json.dumps(data).encode()
    url = f"http://127.0.0.1:{srv.server_address[1]}{path}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers), timeout=5) as r:
            raw = r.read()
            return r.status, json.loads(raw) if r.headers["Content-Type"] == "application/json" and raw else raw
    except urllib.error.HTTPError as error:
        return error.code, None


def inject(*events, key=None, host=None, end=True):
    """Send events over the input socket, as the host app does. Returns the HTTP status."""
    port = srv.server_address[1]
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(f"GET /input?key={srv.host_key if key is None else key} HTTP/1.1\r\n"
                     f"Host: {host or f'localhost:{port}'}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n".encode())
        reply = sock.recv(1000)
        status = int(reply.split()[1])
        if status != 101:
            return status
        assert b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in reply  # the example key and answer from RFC 6455
        for event in events:
            data, mask = json.dumps(event).encode(), b"\x01\x02\x03\x04"
            size = bytes([0x80 | len(data)]) if len(data) < 126 else b"\xfe" + len(data).to_bytes(2, "big")
            sock.sendall(b"\x81" + size + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(data)))
        if not end:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if os.name == "nt" else "ii", 1, 0))
            return status  # leaving resets the connection
        sock.sendall(b"\x88\x80" + bytes(4))  # close
        assert sock.recv(100) == b""  # the server has handled everything before it hangs up
    return status


def devices():
    return call("/devices?since=-1", key=srv.host_key)[1]["devices"]


def control(action, device_id):
    return call("/control", {"action": action, "id": device_id}, srv.host_key)[0]


def guest(action, key):
    return call("/guest", {"action": action}, key)[0]


def event(key):
    return call("/poll", key=key)[1]


store = Path(tempfile.mkdtemp()) / "devices.json"
srv = start(store)

# host page and host endpoints are closed to rebound names and to keyless requests
page = f"/host?key={srv.host_key}"
assert call(page)[0] == 200
assert call("/host")[0] == 404
assert call(page, headers={"Host": "evil.example"})[0] == 404
click = {"t": "down", "b": 0, "x": 2, "y": -1}
assert inject(click, key="") == 404
assert inject(click, host="evil.example") == 404
assert srv.backend.events == []

assert call("/icon.svg")[1].startswith(b"<svg ")

# the pairing QR code: for the host app only, and only for this computer's own addresses
address = srv.addresses()[0]
assert call(f"/qr.svg?key={srv.host_key}&address={address}")[1].startswith(b"<svg ")
assert call(f"/qr.svg?key=x&address={address}")[0] == 404
real_lookup, socket.gethostbyname = socket.gethostbyname, lambda name: "192.168.1.5"
srv.find_name()
name = srv.local_name
assert name.endswith(".local") and srv.addresses()[-1] == name
assert call(f"/qr.svg?key={srv.host_key}&address={name}")[1].startswith(b"<svg ")
srv.local_name, socket.gethostbyname = None, lambda name: "127.0.1.1"
srv.find_name()  # a name only this computer knows helps nobody
assert not srv.local_name
socket.gethostbyname = real_lookup
assert call(f"/qr.svg?key={srv.host_key}&address=evil.example")[0] == 404
assert call(f"/qr.svg?key={srv.host_key}&address={address}", headers={"Host": "evil.example"})[0] == 404
assert srv.pairing_link("192.0.2.1") == f"http://192.0.2.1:{srv.server_address[1]}/#pin={srv.pin}"
# This drawing was read back with a real QR reader (zxing-cpp); the hash keeps it that way.
drawn = qr.matrix("https://192.168.1.40:8080/#pin=012345&fp=" + "AB" * 32)
drawn = "".join("1" if dark else "0" for row in drawn for dark in row)
assert hashlib.sha256(drawn.encode()).hexdigest() == "bcdd1ced9ab1a79c0ee60cf3410604a6a52cff25b53e5ee294dcdbbba6931af4"

assert call("/devices?since=-1", key=srv.host_key)[1]["addresses"] == srv.addresses()

# a new device waits for Accept and can do nothing for itself
status, joined = call("/join", {"pin": srv.pin, "name": "Phone"})
assert status == 200
key = joined["key"]
assert event(key) == {"state": "pending"}
assert guest("connect", key) == 409
assert inject(click, key=key) == 404
assert call("/devices", key=key)[0] == 404
assert call("/control", {"action": "accept", "id": "x"}, key)[0] == 403
[device] = devices()
assert device["name"] == "Phone" and device["state"] == "pending" and not device["paired"]

# accept pairs it
assert control("accept", device["id"]) == 200
accepted = event(key)
assert accepted["state"] == "connected"
token = accepted["token"]
assert token not in store.read_text() and devices()[0]["paired"]

# signalling round trip, with *.local addresses replaced
sdp = "a=candidate:1 1 udp 2113937151 1234-abcd.local 5000 typ host\r\n"
assert call("/offer", {"to": device["id"], "offer": "o1", "sdp": sdp}, srv.host_key)[0] == 200
offer = event(key)
assert " 192.0.2.1 5000 " in offer["sdp"] and offer["offer"] == "o1"
assert call("/answer", {"offer": "o1", "sdp": sdp}, key)[0] == 200
answer = devices()[0]["answer"]
assert answer["offer"] == "o1" and ".local" not in answer["sdp"]

# input is clamped
assert inject({"t": "scroll"}, {"t": "scroll", "dx": 0, "dy": 99, "pad": "x" * 200}, click) == 101
# the bad one is skipped, and the button comes up with the host app gone
assert srv.backend.events == [("scroll", 0, 20), ("move", 1.0, 0.0), ("button", 0, True), ("button", 0, False), ("lift",)]

# multi-touch: ten fingers, clamped, and nothing stays down once the host app is gone
srv.backend.events.clear()
finger = {"t": "touch", "i": 1, "x": 2, "y": 0.5, "down": True}
assert inject(finger, {**finger, "t": "slide", "i": 9}, {**finger, "i": 10}, {**finger, "i": -1}) == 101
assert srv.backend.events == [("touch", 1, 1.0, 0.5, True), ("touch", 9, 1.0, 0.5, None), ("lift",)]


class Frames(inputs.Touches):
    def __init__(self):
        super().__init__()
        self.seen = []

    def _frame(self, slot, phase):
        self.seen.append((slot, phase, len(self.fingers)))


screen = Frames()
screen.touch(0, 0, 0, None)  # a slide without a press is dropped, as is a lift
screen.touch(0, 0, 0, False)
screen.touch(0, 0, 0, True)
screen.touch(1, 0, 0, True)
screen.touch(0, 1, 1, None)
screen.touch(0, 1, 1, False)
screen.touch(0, 1, 1, None)  # late
screen.lift()
assert screen.seen == [(0, "down", 1), (1, "down", 2), (0, "move", 2), (0, "up", 2), (1, "up", 1)]
assert not screen.fingers
if ctypes.sizeof(ctypes.c_void_p) == 8:
    assert ctypes.sizeof(inputs.TouchInfo) == 144 and inputs.TouchInfo.touch_flags.offset == 96


# the same when the socket breaks off instead of closing
srv.backend.events.clear()
inject(click, end=False)
deadline = time.monotonic() + 5
while ("lift",) not in srv.backend.events and time.monotonic() < deadline:
    time.sleep(0.01)
assert srv.backend.events[-2:] == [("button", 0, False), ("lift",)]

# disconnect and connect, from both sides; each connect gets a new epoch
epoch = devices()[0]["epoch"]
assert control("disconnect", device["id"]) == 200
assert event(key) == {"state": "disconnected"}
assert call("/offer", {"to": device["id"], "offer": "o2", "sdp": sdp}, srv.host_key)[0] == 200
assert control("connect", device["id"]) == 200
assert event(key) == {"state": "connected"}  # the offer made while disconnected was not delivered
assert devices()[0]["epoch"] > epoch
assert guest("disconnect", key) == 200 and devices()[0]["state"] == "disconnected"
assert guest("connect", key) == 200 and devices()[0]["state"] == "connected"
assert guest("leave", key) == 200 and devices()[0]["state"] == "offline"

# the pairing survives a server restart, with no PIN and no Accept
srv.shutdown()
srv = start(store)
assert devices()[0]["state"] == "offline"
assert call("/join", {"token": "nope"})[0] == 401
key = call("/join", {"token": token, "standby": True})[1]["key"]
assert devices()[0]["state"] == "disconnected"
again = call("/join", {"token": token})[1]["key"]
assert len(devices()) == 1 and devices()[0]["state"] == "connected"
assert call("/poll", key=key)[0] == 403  # replaced by the newer session

# forget ends the pairing
assert control("forget", devices()[0]["id"]) == 200
event(again)
assert event(again) == {"state": "forgotten"}
assert devices() == [] and call("/join", {"token": token})[0] == 401

# reject, and cancelling a request
key = call("/join", {"pin": srv.pin})[1]["key"]
assert control("reject", devices()[0]["id"]) == 200
event(key)
assert event(key) == {"state": "rejected"} and devices() == []
key = call("/join", {"pin": srv.pin})[1]["key"]
assert guest("disconnect", key) == 200 and devices() == []

# allowed once: not saved, may come back while its session lives, and has to ask again after that
def once():
    key = call("/join", {"pin": srv.pin})[1]["key"]
    device_id = devices()[0]["id"]
    assert control("once", device_id) == 200
    event(key)
    accepted = event(key)
    assert accepted["state"] == "connected" and accepted["once"] and devices()[0]["once"]
    assert json.loads(store.read_text()) == {}
    return key, device_id, accepted["token"]


key, device_id, token = once()
assert guest("connect", key) == 200  # a new quality setting
key = call("/join", {"token": token})[1]["key"]  # the network was gone for a moment
assert control("disconnect", device_id) == 200
event(key)
assert event(key) == {"state": "forgotten"} and devices() == [] and call("/join", {"token": token})[0] == 401
key, device_id, token = once()
assert guest("leave", key) == 200 and devices() == [] and call("/join", {"token": token})[0] == 401
key, device_id, token = once()
srv.sessions[key]["seen"] -= srv.close_delay + 1
assert devices() == [] and call("/join", {"token": token})[0] == 401

# wrong PINs lock the address out, even for the right PIN afterwards
wrong = "000000" if srv.pin != "000000" else "111111"
assert [call("/join", {"pin": wrong})[0] for _ in range(5)] == [403] * 5
assert call("/join", {"pin": srv.pin})[0] == 429
srv.shutdown()

# a damaged list of devices is set aside, and the server starts
for damaged in ("{", "[]", '{"a": {"name": "x"}}', '{"a": 1}'):
    store.write_text(damaged)
    assert commander.read_devices(store) == {} and not store.exists()
    assert store.with_name("devices.json.damaged").read_text() == damaged

# addresses typed into the guest app
assert guest_app.parse(" 192.168.1.5 ") == ("192.168.1.5", 8080, False)
assert guest_app.parse("https://PC.local:09000/") == ("pc.local", 9000, True)
assert not any(map(guest_app.parse, ("a b", "--flag", "", "pc:0", "pc:70000", "a" * 300)))

# new PIN unlocks, quit stops; only the host may do either
srv = start(store)
assert call("/admin", {"action": "newpin"})[0] == 403
srv.failures["127.0.0.1"] = 9
old = srv.pin
assert call("/admin", {"action": "newpin"}, srv.host_key)[0] == 200 and not srv.failures
assert call("/admin", {"action": "monitor", "size": "1x1; rm"}, srv.host_key)[0] == 409

# closed to new connections: neither the PIN nor a pairing lets a device in, but one that is here may come back
key = call("/join", {"pin": srv.pin})[1]["key"]
assert control("accept", devices()[0]["id"]) == 200
event(key)
token = event(key)["token"]
assert call("/admin", {"action": "open", "on": False}, srv.host_key)[0] == 200
assert call("/devices?since=-1", key=srv.host_key)[1]["open"] is False
assert call("/join", {"pin": srv.pin})[0] == call("/join", {"pin": wrong})[0] == 503 and not srv.failures
status, back = call("/join", {"token": token})
assert status == 200 and guest("leave", back["key"]) == 200
assert call("/join", {"token": token})[0] == 503 and call("/join", {"token": "nope"})[0] == 401
assert call("/admin", {"action": "open", "on": True}, srv.host_key)[0] == 200
assert call("/join", {"token": token})[0] == 200
assert call("/admin", {"action": "arrange", "mode": "extend; rm"}, srv.host_key)[0] == 409

# without encryption no key or text is accepted, the mouse still is
typing = [{"t": "key", "code": "KeyA", "down": True}, {"t": "text", "text": "hi"}]
assert inject(*typing) == 101 and srv.backend.events == [("lift",)]
assert call("/admin", {"action": "quit"}, srv.host_key)[0] == 200

# discovery
listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", commander.DISCOVERY_PORT))
threading.Thread(target=commander.answer_discovery, args=(1234, False, listener), daemon=True).start()
assert "127.0.0.1:1234" in guest_app.discover(["127.0.0.1"], wait=0.5)

# keyboard layouts: every key has a code, and text is typed with the host's layout
assert inputs.KEYCODES["KeyA"] == 30 and inputs.KEYCODES["ArrowUp"] == 103
try:
    spanish = inputs.key_table("es")
except OSError:
    print("skipped layout check: no libxkbcommon")
else:
    assert spanish["ñ"] == (39, ()) and spanish["@"] == (3, (100,))
    assert len(list(inputs.keystrokes(spanish, "á"))) == 2  # dead key, then a
    assert list(inputs.keystrokes(spanish, "\U0001F600")) == []

# the pen: pressure and tilt, a floor under the pressure so that a light touch counts, and nothing left behind
class Paper(inputs.UInput):
    def __init__(self):
        inputs.Touches.__init__(self)
        self.stylus, self.seen = "pen", []

    def _emit(self, fd, *events):
        self.seen.append({(kind, code): value for kind, code, value in events})


paper, held = Paper(), set()
stroke = {"t": "stroke", "x": 0.5, "y": 2, "p": 0, "tx": -200, "ty": 30, "side": False}
inputs.apply_input(paper, stroke, False, held)
inputs.apply_input(paper, {**stroke, "t": "pen", "p": 0.01, "down": True}, False, held)
inputs.apply_input(paper, {**stroke, "p": 1}, False, held)
paper.lift()
paper.lift()
near, tip, force = (1, 0x140), (1, 0x14A), (3, 0x18)
assert [(e[near], e[tip], e[force]) for e in paper.seen] == [(1, 0, 0), (1, 1, 3932), (1, 1, 65535), (0, 0, 0)]
assert paper.seen[0][3, 1] == 65535 and paper.seen[0][3, 0x1A] == -90 and paper.seen[0][3, 0x1B] == 30
if ctypes.sizeof(ctypes.c_void_p) == 8:
    assert ctypes.sizeof(inputs.PenInfo) == 152 and inputs.PenInfo.pen_flags.offset == 104


# Windows: text is sent as characters, but as keys while Ctrl is held, or programs would not see a shortcut
class User32:
    sent = []

    def SendInput(self, count, event, size):
        key = event._obj.union.key
        self.sent.append((key.scan, key.flags))

    def VkKeyScanW(self, unit):
        return {ord("c"): 0x43, ord("?"): 0x1BF}.get(unit, -1)

    def MapVirtualKeyW(self, key, kind):
        return {0x43: 0x2E, 0xBF: 0x35}[key]

    def SetProcessDPIAware(self): pass

    def InitializeTouchInjection(self, count, feedback): pass

    def GetSystemMetrics(self, index):
        return {76: -100, 77: 0, 78: 1001, 79: 501}[index]

    class CreateSyntheticPointerDevice:
        def __new__(cls, *_): return 7

    def InjectSyntheticPointerInput(self, device, info, count):
        pen = info._obj
        self.pens.append((pen.flags, pen.x, pen.y, pen.pressure, pen.tilt_x))
    pens = []


if os.name != "nt":
    ctypes.windll = types.SimpleNamespace(user32=User32())
    windows = inputs.WinInput()
    windows.text("c")
    assert User32.sent == [(ord("c"), 4), (ord("c"), 6)]
    windows.key("ControlLeft", True)
    User32.sent.clear()
    windows.text("c?ñ")
    assert User32.sent == [(0x2E, 8), (0x2E, 10), (0x2A, 8), (0x35, 8), (0x35, 10), (0x2A, 10), (ord("ñ"), 4), (ord("ñ"), 6)]
    windows.key("ControlLeft", False)
    assert not windows.modifiers
    windows._repeat = lambda: None  # no thread that repeats it here
    for down in (None, True, None, False):
        windows.pen(0.5, 1, 0.5, 9, 0, down, False)
    windows.pen_away()
    assert User32.pens == [(0x20002, 400, 500, 0, 9), (0x10006, 400, 500, 512, 9), (0x20006, 400, 500, 512, 9),
                           (0x40002, 400, 500, 0, 9), (0x20000, 400, 500, 0, 9)]
    del ctypes.windll

# the built app: its role is not passed on to the server, which would refuse it
import commander as built  # noqa: E402
seen, arguments = [], sys.argv
for sys.argv in (["commander", "host", "--port", "9000"], ["commander", "--port", "9000"]):
    sys.modules["host"] = types.SimpleNamespace(main=lambda: seen.append(sys.argv[1:]))
    built.main()
sys.argv = arguments
del sys.modules["host"]
assert seen == [["--port", "9000"]] * 2

# autostart entries
if sys.platform == "linux":
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
    entry = commander.autostart("commander-test", ["/a b/server.py"], True)
    assert '"/a b/server.py"' in entry.read_text()
    # what the desktop reads back: first the file's own escapes, then Exec's
    commander.autostart("commander-test", ['/a%f $x`"\\'], True)
    line = entry.read_text().split("Exec=")[1].strip().replace("\\\\", "\\").replace("%%", "%")
    read = subprocess.run(["sh", "-c", f"printf '%s\\n' {line}"], capture_output=True, text=True, check=True).stdout
    assert read.splitlines()[1] == '/a%f $x`"\\'
    assert not commander.autostart("commander-test", [], False).exists()

# encryption: one port, guests are sent to HTTPS, and typing works
if not shutil.which("openssl"):
    print("skipped encryption check: no openssl")
else:
    folder = Path(tempfile.mkdtemp())
    tls = commander.load_tls(folder)
    assert (folder / "tls.key").stat().st_mode & 0o077 == 0 or os.name == "nt"
    srv = start(folder / "devices.json", tls)
    port = srv.server_address[1]
    assert srv.pairing_link("192.0.2.1") == f"https://192.0.2.1:{port}/#pin={srv.pin}&fp={tls[1]}"
    assert call("/join", {"pin": srv.pin}, headers={"Host": "192.0.2.1"})[0] == 403  # plain HTTP guest
    with socket.create_connection(("127.0.0.1", port), timeout=5) as plain:
        plain.sendall(b"GET /?name=x HTTP/1.1\r\nHost: 192.0.2.1:8080\r\nConnection: close\r\n\r\n")
        assert b"Location: https://192.0.2.1:8080/?name=x" in plain.recv(500)
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with urllib.request.urlopen(f"https://127.0.0.1:{port}/", context=context, timeout=5) as page_:
        assert b"<title>Commander</title>" in page_.read()
    assert inject(*typing) == 101  # the host app itself stays on localhost
    assert srv.backend.events == [("key", "KeyA", True), ("text", "hi"), ("key", "KeyA", False), ("lift",)]
    # the guest app sees the same certificate and computes the same key hash as openssl
    der = guest_app.certificate("127.0.0.1", port)
    assert hashlib.sha256(der).hexdigest().upper() == tls[1]
    public = subprocess.run(["openssl", "x509", "-in", folder / "tls.crt", "-pubkey", "-noout"],
                            capture_output=True, check=True).stdout
    spki = subprocess.run(["openssl", "pkey", "-pubin", "-outform", "DER"], input=public,
                          capture_output=True, check=True).stdout
    assert guest_app.spki_hash(der) == base64.b64encode(hashlib.sha256(spki).digest()).decode()
    srv.shutdown()
# an AppImage starts again through its own file, not the mount that goes away; another's variables are ignored
os.environ.update(APPIMAGE="/apps/Commander-Guest.AppImage", APPDIR=str(Path(sys.executable).parent))
assert commander.program() == sys.executable  # from source
sys.frozen = True
assert commander.command("guest") == ["/apps/Commander-Guest.AppImage", "guest"]
os.environ["APPDIR"] = "/tmp/.mount_someone-else"
assert commander.program() == sys.executable
del sys.frozen, os.environ["APPIMAGE"], os.environ["APPDIR"]

# languages: every one has every key, with the same placeholders
tables = bundle.strings()
assert set(tables) == {"en", "es", "ca", "fr", "de"}
placeholders = lambda text: sorted(re.findall(r"\{\w+\}|%[ds]", text))
for lang, table in tables.items():
    assert set(table) == set(tables["en"]), (lang, set(table) ^ set(tables["en"]))
    for key, text in table.items():
        assert text and placeholders(text) == placeholders(tables["en"][key]), (lang, key)
# every key the code asks for exists
for source in ("common.js", "view.html", "host.html", "pages.html", "host.py", "guest.py", "ui.py", "server.py"):
    text = Path(__file__).with_name(source).read_text(encoding="utf-8")
    for key in re.findall(r"""(?:\bt\(|data-i18n(?:-[a-z-]+)?=|"code": |button\()['"]([a-z]+(?:\.[a-zA-Z_]+)+)['"]""", text):
        assert key in tables["en"], (source, key)

# the pages: served whole, offline, with the license and no marker left
srv = start(Path(tempfile.mkdtemp()) / "devices.json")
pages = call("/pages")[1].decode()
assert "GNU GENERAL PUBLIC LICENSE" in pages and not re.search(r"__[A-Z]+__", pages)
assert call("/common.js")[1].decode().startswith("const APP = {")
srv.shutdown()

# the Android builds' strings
folder = Path(tempfile.mkdtemp())
bundle.android_strings(folder)
assert sorted(path.name for path in folder.iterdir()) == ["values", "values-ca", "values-de", "values-es", "values-fr"]
assert '<string name="hosts">%d hosts found</string>' in (folder / "values" / "strings.xml").read_text(encoding="utf-8")
for path in folder.glob("*/strings.xml"):
    xml.dom.minidom.parse(str(path))

# desktop settings: only known keys of the right type come in, and pins never go out
os.environ.pop("XDG_CONFIG_HOME", None)
prefs.DATA = Path(tempfile.mkdtemp())
prefs.autostart = lambda *a: None
prefs.save("guest", address="pc.local", pins={"pc.local:8080": "AA"})
prefs.save("settings", lang="fr", theme="light")
assert prefs.language() == "fr" and prefs.t("connect") == tables["fr"]["connect"] and prefs.dark() is False
exported = prefs.export_text()
assert "pc.local" in exported and "pins" not in exported and '"AA"' not in exported
wanted = prefs.parse_import(exported)
assert wanted["guest"] == {"address": "pc.local"}
for bad in ("", "[]", "{}", '{"app":"commander","formatVersion":1}',
            '{"app":"commander","formatVersion":1,"desktop":{"guest":{"pins":{}}}}',
            '{"app":"commander","formatVersion":1,"desktop":{"guest":{"boot":"yes"}}}',
            '{"app":"commander","formatVersion":1,"desktop":{"other":{}}}', "x" * 100_001):
    assert prefs.parse_import(bad) == "data.invalid", bad[:60]
assert prefs.parse_import('{"app":"commander","formatVersion":2}') == "data.newer"
prefs.apply_import({"guest": {"auto": True}}, replace=True)
assert prefs.read("guest") == {"pins": {"pc.local:8080": "AA"}, "auto": True} and prefs.read("settings") == {}
entries = {}
prefs.autostart = lambda name, arguments, on: entries.__setitem__(name, on)
prefs.apply_import({"host": {"boot": True}}, replace=False)
assert entries["commander-host"] is True
prefs.apply_import({}, replace=True)
assert entries.pop("commander-host") is False
prefs.apply_import({}, replace=False)
assert "commander-host" not in entries  # never ticked here: the command line's entry stays
prefs.save("host", boot=True)
prefs.apply_import({"settings": {"lang": "fr"}}, replace=False)
assert "commander-host" not in entries  # unchanged: the entry keeps the options it was made with


def refuse(*_):
    raise PermissionError


prefs.autostart = refuse
try:
    prefs.apply_import({}, replace=True)
except PermissionError:
    pass
assert prefs.read("host") == {"boot": True}  # still starts at login, and still says so
prefs.autostart = lambda name, arguments, on: entries.__setitem__(name, on)
prefs.apply_import({}, replace=True)
sys.guest_only = True
prefs.apply_import({"host": {"boot": True}, "guest": {"auto": True}}, replace=False)
del sys.guest_only
assert prefs.read("host") == {} and prefs.read("guest")["auto"] and entries.pop("commander-host") is False
(prefs.DATA / "guest-profile").mkdir()
assert prefs.clear() and not any(prefs.DATA.iterdir())

# every page's script runs after common.js in one scope: a name declared in both stops the whole page
if shutil.which("node"):
    for source in ("view.html", "host.html", "pages.html"):
        text = Path(__file__).with_name(source).read_text(encoding="utf-8")
        own = "\n".join(re.findall(r"<script>\n(.*?)</script>", text, re.S))
        own = re.sub(r"__[A-Z]+__", "null", own.replace("__SCRIPT__", ""))
        assert own.strip()
        subprocess.run(["node", "--check", "-"], input=bundle.script() + own, text=True, encoding="utf-8", check=True)

# update check: nightly sorts below its release, and 0.0.10 above 0.0.9
if shutil.which("node"):
    script = Path(__file__).with_name("common.js").read_text(encoding="utf-8")
    functions = (script[script.index("function rank("):script.index("async function releases(")]
                 + script[script.index("const flavour ="):script.index("// Off unless the user")])
    subprocess.run(["node", "-e", functions + """
const assert = require('assert');
assert(newer('0.0.10', '0.0.9') && newer('0.0.2', '0.0.2-nightly.3') && newer('0.0.2-nightly.10', '0.0.2-nightly.9'));
assert(!newer('0.0.1', '0.0.1') && !newer('0.0.2-nightly.1', '0.0.2') && !newer('junk', '0.0.1'));
const list = ['0.0.2-nightly.9', '0.0.2-beta.3', '0.0.1'].map(tag => ({ tag, pre: tag.includes('-') }));
const APP = {}, offered = version => (APP.version = version, newest(list)?.tag);
assert.deepEqual(['0.0.0', '0.0.1', '0.0.2-beta.1', '0.0.2-nightly.1'].map(offered),
  ['0.0.1', undefined, '0.0.2-beta.3', '0.0.2-nightly.9']);"""], check=True)
    # settings files: every field is checked
    script = Path(__file__).with_name("pages.html").read_text(encoding="utf-8")
    functions = script[script.index("const KEYS ="):script.index("function apply(")]
    subprocess.run(["node", "-e", "const STRINGS = {en: {}, es: {}}, native = null;" + functions + """
const assert = require('assert');
const file = (settings, native) => JSON.stringify({ app: 'commander', formatVersion: 1, settings, native });
const device = values => ({ 'device:0123456789abcdef': JSON.stringify(values) });
for (const good of [file({ prefs: '{"fps":"120","keys":false,"pen":true,"exit":"off"}', lang: 'es', theme: '' }), file(device({ control: false, left: 50, screen: '1', rotate: 12.5, wall: 2, fps: 30, mbps: 5 })),
  file({}, { auto: true, address: 'pc.local', lang: '' })]) assert.equal(typeof parseImport(good), 'object', good);
for (const bad of ['', '[]', file({ prefs: '{"fps":"1e9"}' }), file({ prefs: '{"other":1}' }), file({ prefs: '[]' }), file({ lang: 'constructor' }),
  file(device({ width: 0 })), file(device({ left: '50' })), file(device({ rotate: 360 })), file(device({ wall: 5 })), file(device({ fps: 1 })), file(device({ constructor: 1 })), file({ token: 'x' }),
  file({}, { auto: 'yes' }), file({}, { lang: 'xx' }), file({}, { address: 'a'.repeat(301) })]) assert.equal(parseImport(bad), 'data.invalid', bad);"""], check=True)

# release versions
sys.path.insert(0, str(Path(__file__).with_name(".github") / "scripts"))
assert [ui.positions(n) for n in (0, 1, 2, 3)] == [[], ["Card"], ["First", "Last"], ["First", "Middle", "Last"]]
assert guest_app.grid("00112233445566778899").splitlines() == ["00 11 22 33   44 55 66 77", "88 99   "]

import release  # noqa: E402
assert release.plan([], [], "stable")["version"] == "0.0.1"
assert release.plan(["0.0.1"], [], "nightly")["version"] == "0.0.2-nightly.1"
assert release.plan(["0.0.1", "0.0.2-nightly.1"], [], "stable")["version"] == "0.0.2"

# the relay that carries video through a USB cable
passes = relay.Passes()
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as page, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other, \
        socket.create_server(("127.0.0.1", 0)) as listener:
    for sock in (page, other):
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.5)
    user, password = passes.add(f"a=candidate:1 1 udp 1 127.0.0.1 {page.getsockname()[1]} typ host\r\n")
    phone = socket.create_connection(listener.getsockname(), timeout=5)
    threading.Thread(target=relay.serve, args=(listener.accept()[0], passes, "127.0.0.1"), daemon=True).start()
    answers = phone.makefile("rb")

    def ask(kind, *more, key=hashlib.md5(f"{user}:commander:{password}".encode()).digest()):
        phone.sendall(relay.message(kind, b"t" * 12, relay.attribute(6, user.encode()), *more, key=key))
        kind, size = struct.unpack("!HH", answers.read(4))
        answers.read(16)
        return kind, relay.attributes(answers.read(size))[0]

    address = lambda sock: relay.attribute(0x12, relay.packed(sock.getsockname()))
    number = lambda n: relay.attribute(0x0C, struct.pack("!HH", n, 0))
    assert ask(relay.ALLOCATE, key=b"wrong")[0] == 0x113 and ask(relay.ALLOCATE, key=None)[0] == 0x113
    kind, found = ask(relay.ALLOCATE)
    assert kind == 0x103
    entrance = relay.unpacked(found[0x16])
    assert ask(relay.CHANNEL, number(0x4001), address(other))[0] == 0x119  # only to the host page
    assert ask(relay.CHANNEL, number(0x4000), address(page))[0] == 0x109
    phone.sendall(b"\x40\x00\x00\x03abc\x00" + b"\x40\x01\x00\x03bad\x00")
    phone.sendall(relay.message(relay.SEND, b"t" * 12, address(other), relay.attribute(0x13, b"bad")))
    assert page.recv(99) == b"abc"
    other.sendto(b"bad", entrance)  # another program on this computer
    page.sendto(b"hello", entrance)
    assert answers.read(12) == b"\x40\x00\x00\x05hello\x00\x00\x00"
    for sock in (page, other):
        try:
            raise AssertionError(sock.recv(99))
        except TimeoutError:
            pass
    phone.close()

# the strings of the iPhone app: every one it uses exists, in the form Apple's tools read
with tempfile.TemporaryDirectory() as folder:
    bundle.ios_strings(Path(folder))
    known = set(re.findall(r'^"(\w+)" = ".*";$', Path(folder, "de.lproj", "Localizable.strings").read_text(encoding="utf-8"), re.M))
swift = Path(__file__).with_name("ios").joinpath("App.swift").read_text(encoding="utf-8")
assert {word for word in re.findall(r'"([a-z_]+)"', swift) if "_" in word} | {"address", "connect", "cancel", "trust"} <= known

# phones on a cable
assert cable.phones("List of devices attached\nA1\tdevice\nB2\tunauthorized\n192.168.1.9:5555\tdevice\nadb-C._adb-tls-connect._tcp\tdevice\n\n") \
    == {"A1": "device", "B2": "unauthorized"}
srv = start(Path(tempfile.mkdtemp()) / "devices.json")
srv.cable.off = threading.Event()  # on, without looking for phones
through = {"Host": f"127.0.0.1:{srv.cable.phone_port}"}
with socket.create_connection(srv.server_address) as raw:  # the same port answers the relay's protocol
    raw.sendall(relay.message(relay.ALLOCATE, b"t" * 12))
    assert raw.recv(2) == b"\x01\x13"
for headers, expected in ((through, True), ({}, False)):
    guest_key = call("/join", {"pin": srv.pin, "name": "cable"}, headers=headers)[1]["key"]
    guest_id = srv.sessions[guest_key]["id"]
    call("/control", {"action": "once", "id": guest_id}, srv.host_key)
    call("/offer", {"to": guest_id, "offer": "o", "sdp": "a=candidate:1 1 udp 1 1234.local 5000 typ host\r\n"}, srv.host_key)
    messages = []
    while not srv.sessions[guest_key]["queue"].empty():
        messages.append(srv.sessions[guest_key]["queue"].get())
    assert ("relay" in messages[-1]) is expected, messages
    call("/guest", {"action": "leave"}, guest_key)
    assert not srv.passes.users
srv.shutdown()

# virtual monitors
settings = "<resolutions>\n    <resolution><width>1920</width>\n<height>1080</height></resolution>\n    </resolutions>"
assert monitors.with_size(settings, "1920x1080") == settings
assert monitors.with_size(settings, "1280x800").count("<resolution>") == 2
assert monitors.start("1x1; rm", 1) is None
with tempfile.TemporaryDirectory() as folder:
    source = Path(folder, "setup.exe")
    source.write_bytes(b"program")
    digest = hashlib.sha256(b"program").hexdigest()
    assert monitors.fetch(source.as_uri(), digest, Path(folder, "good")).read_bytes() == b"program"
    try:
        monitors.fetch(source.as_uri(), "0" * 64, Path(folder, "bad"))
        raise AssertionError("a changed download was accepted")
    except ValueError:
        assert not Path(folder, "bad").exists()

# the permission for remote control on Linux
if sys.platform == "linux":
    asked, real_run, real_open = [], inputs.subprocess.run, inputs.open_input
    inputs.subprocess.run, inputs.open_input = lambda command, **_: asked.append(command), lambda: ("backend", "")
    assert inputs.allow_input() == "backend" and asked[0][:3] == ["pkexec", "sh", "-c"] and inputs.RULE in asked[0][3]
    inputs.subprocess.run, inputs.open_input = real_run, real_open
    subprocess.run(["sh", "-n", "-c", asked[0][3]], check=True)

# the control window's server: runs until its pipe closes
with socket.socket() as free:
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
home = tempfile.mkdtemp()
managed = subprocess.Popen([sys.executable, "-u", commander.__file__, "--managed", "--no-app", "--port", str(port)],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                           env={**os.environ, "HOME": home, "USERPROFILE": home})
link = next(line for line in managed.stdout if line.startswith("Host app URL")).split()[-1]
key = link.split("key=")[1]
waiting = []
poll = threading.Thread(target=lambda: waiting.append(json.loads(urllib.request.urlopen(urllib.request.Request(
    f"http://127.0.0.1:{port}/devices?since=0", headers={"X-Key": key}), timeout=15).read())))
poll.start()
time.sleep(0.5)
managed.stdin.close()
assert managed.wait(10) == 0
poll.join(5)
assert waiting[0]["stopping"] is True
with socket.socket() as closed:
    assert closed.connect_ex(("127.0.0.1", port)) != 0
print("ok")
