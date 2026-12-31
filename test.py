#!/usr/bin/env python3
"""Self-check for pairing, connection controls, signalling and input: python3 test.py"""
import ctypes
import base64
import contextlib
import hashlib
import io
import json
import os
import queue
import random
import re
import shutil
import signal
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
import host as host_app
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


def refused_whole():
    """An unencrypted guest is refused only once its request was read: otherwise closing resets the connection, and the answer can get lost."""
    with socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5) as plain:
        plain.sendall(b"POST /join HTTP/1.1\r\nHost: 192.0.2.1\r\nContent-Length: 200000\r\n\r\n" + b'{"pin":"'.ljust(199_998) + b'"}')
        with plain.makefile("rb") as answer:
            assert answer.read().startswith(b"HTTP/1.1 403 ")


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
            deadline = time.monotonic() + 5  # Windows drops what the server has not read yet
            while not srv.backend.events and time.monotonic() < deadline:
                time.sleep(0.01)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if os.name == "nt" else "ii", 1, 0))
            return status  # leaving resets the connection
        sock.sendall(b"\x88\x80" + bytes(4))  # close
        assert sock.recv(100) == b""  # the server has handled everything before it hangs up
    return status


def exactly(sock, size):
    data = b""
    while len(data) < size and (part := sock.recv(size - len(data))):
        data += part
    return data


def talk(sock, text):
    """One message over the host page's socket to sender.py, and the next one from there."""
    data = text.encode()
    sock.sendall(b"\x81\xfe" + len(data).to_bytes(2, "big") + bytes(4) + data)
    head = exactly(sock, 2)
    size = head[1] if head[1] < 126 else int.from_bytes(exactly(sock, 2), "big")
    return head[0], exactly(sock, size).decode()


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

# the host page and sender.py: messages of any size go both ways, nobody else gets in, and it ends with the page
commander.SENDER = [sys.executable, "-c", "import sys\nfor line in sys.stdin: print('y' * 70000 if line == 'long\\n' else line.strip()[::-1], flush=True)\nprint('bye')"]
where = f"Host: localhost:{srv.server_address[1]}\r\nSec-WebSocket-Key: x\r\n\r\n".encode()
for key, status in (("", b"404"), (srv.host_key, b"101")):
    sock = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5)
    sock.sendall(f"GET /sender?key={key} HTTP/1.1\r\n".encode() + where)
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        head += sock.recv(1)
    assert head.split()[1] == status
    if status == b"101":
        assert talk(sock, "abc" * 50) == (0x81, "cba" * 50) and talk(sock, "x" * 127)[1] == "x" * 127
        assert talk(sock, "short") == (0x81, "trohs")
        sock.sendall(b"\x81\x84" + bytes(4) + b"long")
        assert exactly(sock, 10) == b"\x81\x7f" + (70000).to_bytes(8, "big") and exactly(sock, 70000) == b"y" * 70000
        sock.sendall(b"\x88\x80" + bytes(4))
        assert exactly(sock, 7) == b"\x81\x03bye\x88\x00"
    sock.close()
try:
    import sender
except (ImportError, ValueError):
    pass  # only for Linux, with GStreamer
else:  # the added extension comes after the others, and the picture stays whole
    packet = bytes([0x90]) + bytes(11) + b"\xbe\xde\0\1" + b"\x11\1\2\0" + b"picture"
    assert sender.at_once(packet) == packet[:12] + b"\xbe\xde\0\2" + b"\x11\1\2\0" + b"\x22\0\0\0" + b"picture"
    # encoder files: the user's replaces Commander's, and a bad one says why instead of stopping the others
    sender.Gst.init(None)
    said, sender.tell, mine = [], lambda **message: said.append(message["encoders"]), Path(tempfile.mkdtemp())
    for name, text in (("processor-vp8", '{"codec": "VP8"'), ("empty", "[]"), ("other", '{"codec": "GIF"}'),
                       ("unnamed", '{"codec": "VP8", "encoder": "identity"}')):
        (mine / f"{name}.json").write_text(text)
    sender.load([sender.SHIPPED, mine])
    assert [(e["id"], e["own"]) for e in said[0]] == [
        ("chip-av1.json", False), ("chip-vp9.json", False), ("intel-vp8.json", False), ("processor-vp8.json", True), ("vp8-commander.json", False),
        ("empty.json", True), ("other.json", True), ("unnamed.json", True)]
    assert all(e["error"] for e in said[0][3:4] + said[0][5:])
    assert bool(said[0][4]["error"]) != any(path.exists() for path in sender.OWN), said[0][4]["error"]
    before = dict(sender.encoders)
    (mine / "empty.json").unlink()
    sender.load([sender.SHIPPED, mine])
    assert len(said[1]) == 7 and all(before[name] is encoder for name, encoder in sender.encoders.items())  # not tested again
    # chips differ in the name of their encoder, and the first that works counts
    (mine / "either.json").write_text(json.dumps({"codec": "VP8", "encoder": ["nothing name=encoder", "vp8enc name=encoder"],
                                                  "format": "I420", "bitrate": "target-bitrate", "unit": 1}))
    sender.load([mine])
    assert sender.encoders["either.json"].error is None, sender.encoders["either.json"].error
    assert sender.encoders["either.json"].about["encoder"].startswith("vp8enc")
    assert sender.Gst.ElementFactory.make("commanderav1pay")
    # the optional ones are only offered, until one is added to the user's own. One that is there already is not touched.
    offered = {o["id"]: o for o in sender.optional()}
    assert offered and all(o["name"] and o["needs"] and o["hardware"] <= o["there"] for o in offered.values()), offered
    sender.add("../intel-vp8.json", mine), sender.add("nothing.json", mine), sender.add("processor-h264.json", mine / "new")
    assert [path.name for path in (mine / "new").iterdir()] == ["processor-h264.json"] and not (mine / "intel-vp8.json").exists()
    (mine / "nvidia-h264.json").write_text("mine")
    sender.add("nvidia-h264.json", mine)
    assert (mine / "nvidia-h264.json").read_text() == "mine"
    # what the advice in the host app is based on
    for card, vendor in (("card0", "0x10de"), ("card1", "0x8086"), ("card2", "0x1234")):
        (mine / "class/drm" / card / "device").mkdir(parents=True)
        (mine / "class/drm" / card / "device/vendor").write_text(vendor + "\n")
    assert sender.computer(mine)["graphics"] == ["Intel", "NVIDIA"] and sender.computer(mine / "none")["graphics"] == []
    # AV1 packets put together again are the picture, without its first mark, which must not be sent
    def size(n):
        return bytes([n & 127 | 128, n >> 7]) if n > 127 else bytes([n])

    frames = [bytes([kind << 3]) + bytes(50) for kind in (1, 6, 3, 4, 6)]  # none shares a packet with the one before
    packets = sender.av1_packets(b"".join(bytes([one[0] | 2, 50]) + one[1:] for one in frames), 1188)
    assert [len(packet) for packet in packets] == [105, 105, 53], packets
    # a second graphics chip has its name in its encoders
    real, sender.chips = sender.chips, lambda: {"vapostproc": "", "varenderD129postproc": ""}
    assert sender.choices(["vavp8enc a", "x"]) == ["vavp8enc a", "x", "varenderD129vp8enc a"] and sender.choices(None) == [None]
    sender.chips = real
    # KDE: monitors on the right of one that gets wider move along, and keep their distance
    import portal
    made, moved = portal.Monitor.__new__(portal.Monitor), []
    place = lambda x, width: {"pos": {"x": x, "y": 0}, "size": {"width": width}, "scale": 1, "enabled": True}
    real, made.number = (portal.outputs, portal.subprocess), 1
    portal.subprocess = types.SimpleNamespace(DEVNULL=None, run=lambda command, **_: moved.extend(one for one in command if "position" in one))
    for width, expected in ((1000, []), (1300, ["output.2.position.1500,0"])):
        steps = iter([{1: place(0, 1000), 2: place(1200, 800), 3: place(-500, 500)}, {1: place(0, width), 2: place(1200, 800), 3: place(-500, 500)}])
        portal.outputs = lambda: next(steps)
        made.resize(width, 700)
        assert moved == expected, moved
    portal.outputs, portal.subprocess = real
    # where touch goes: the monitors that are on, one of them on its side
    entry = lambda name, **more: {"name": name, "enabled": True, "rotation": 1, "scale": 2, "pos": {"x": 5, "y": 6},
                                  "size": {"width": 800, "height": 600}, **more}
    portal.outputs = lambda: {1: entry("a"), 2: entry("b", enabled=False), 3: entry("c", rotation=2)}
    assert portal.places() == [{"name": "a", "picture": (800, 600), "left": 5, "top": 6, "width": 400, "height": 300},
                               {"name": "c", "picture": (600, 800), "left": 5, "top": 6, "width": 300, "height": 400}]
    portal.outputs = lambda: {1: {"enabled": True}}  # of another version: the page still gets an answer
    assert portal.places() == []
    portal.outputs = real[0]
    for lengths in ((11, 5000), (11, 1186), (1183, 2, 1185), (1, 1200, 9000), (3,)):
        parts = [bytes([(1 if i == 0 else 6) << 3]) + os.urandom(n) for i, n in enumerate(lengths)]
        picture = b"\x12\0" + b"".join(bytes([part[0] | 2]) + size(len(part) - 1) + part[1:] for part in parts)
        packets, again = sender.av1_packets(picture, 1188), []
        for i, packet in enumerate(packets):
            assert len(packet) <= 1188 and bool(packet[0] & 8) == (i == 0) and bool(packet[0] & 128) == (i > 0 and bool(packets[i - 1][0] & 64))
            at, begins = 1, not packet[0] & 128
            while at < len(packet):
                count, at = packet[at] & 127, at + 1
                if packet[at - 1] > 127:
                    count, at = count | packet[at] << 7, at + 1
                again += [b""] if begins else []
                again[-1] += packet[at:at + count]
                at, begins = at + count, True
        assert again == parts and not packets[-1][0] & 64
    # guests that want the same picture share an encoder, except one with a much slower network
    class Feed:
        def __init__(self, media, _kind, wish):
            self.wish, self.peers = wish, set()
            media.feeds[wish] = self

        def drop(self, peer):
            self.peers.discard(peer)

        pace = compress = whole = lambda self: None

    real_feed, sender.Feed = sender.Feed, Feed
    media, kind = types.SimpleNamespace(size=(1920, 1080), peers=set(), feeds={}), type("Kind", (), {"about": {"max_mbps": 50}})
    first, second = both = [sender.Peer.__new__(sender.Peer) for _ in range(2)]
    for number, one in enumerate(both, 1):
        vars(one).update(number=number, media=media, kind=kind, rate=20000, alone=False, closed=False, feed=None, active=True)
        media.peers.add(one)
        one.tune(60, 20000, 1, True)
    assert first.feed is second.feed and first.feed.peers == {first, second}
    for rate, together in ((9000, False), (15000, False), (17000, True)):
        second.rate = rate
        second.separate()
        first.separate()
        assert (first.feed is second.feed) == together and not first.alone, rate
    second.tune(60, 20000, 2, True)
    assert second.feed.wish[1:3] == (960, 540) and first.feed.wish[1:3] == (1920, 1080)
    sender.Feed = real_feed
    # sharpening a still screen keeps to the rate that the guest asked for
    feed, shown = sender.Feed.__new__(sender.Feed), []
    vars(feed).update(media=types.SimpleNamespace(sample=1), fps=5, fresh=time.monotonic(), show=lambda *_: shown.append(1))
    for ago, count in ((.1, 0), (.25, 1)):
        feed.last = time.monotonic() - ago
        assert feed.refine() and len(shown) == count
    # an encoder may count the time from 1000 hours on, as NVIDIA's does: pictures are as old as they are all the same
    offset, segment, ages = 3_600_000 * sender.Gst.SECOND, sender.Gst.Segment.new(), []
    segment.init(sender.Gst.Format.TIME)
    segment.start = offset
    picture = sender.Gst.Buffer.new_wrapped(b"x")
    picture.pts = offset + 5
    sink = types.SimpleNamespace(emit=lambda _: sender.Gst.Sample.new(picture, None, segment, None))
    vars(feed).update(lock=threading.Lock(), pipeline=1, backlog=0, time=lambda: 12,
                      peers=[types.SimpleNamespace(take=lambda _sample, _picture, age, _whole: ages.append(age))])
    feed.compressed(sink)
    assert ages == [7]
    # whatever goes wrong at the start, the page gets an answer and nothing is left
    real_media, sender.Media = sender.Media, lambda *_: 1 / 0
    said, sender.tell = [], lambda **message: said.append(message)
    sender.handle({"do": "share", "media": 1})
    assert said.pop() == {"media": 1, "ended": "division by zero"} and not sender.medias
    sender.Media, sender.medias[1] = real_media, types.SimpleNamespace(peers=set(), feeds={}, size=None)
    sender.handle({"do": "offer", "media": 1, "peer": 2, "sound": False, "encoder": "gone"})
    assert said.pop() == {"peer": 2, "state": "failed", "error": "'gone'"}
    sender.encoders["bad"] = types.SimpleNamespace(about={"codec": "VP8"}, packets=lambda: "nothing-like-this")
    if sender.Gst.ElementFactory.find("webrtcbin"):
        sender.handle({"do": "offer", "media": 1, "peer": 2, "sound": False, "encoder": "bad"})
        assert said[-1]["state"] == "failed" and said[-1]["error"] and not sender.peers
for file in Path("encoders").glob("*.json"):  # what comes with Commander must be free of royalties
    assert json.loads(file.read_text())["codec"] in ("VP8", "VP9", "AV1"), file
for file in Path("encoders/optional").glob("*.json"):  # these only call what the user installed
    assert {"name", "codec", "encoder", "needs"} <= set(json.loads(file.read_text())) and not Path("encoders", file.name).exists(), file

# Commander's own encoder: a decoder that somebody else wrote shows exactly the pixels it thinks it sent
library = Path("rust/target/release/libcommander_vp8.so")
if library.exists() and shutil.which("ffmpeg"):
    vp8, pointer, size = ctypes.CDLL(str(library.resolve())), ctypes.c_void_p, ctypes.c_size_t
    vp8.vp8_new.restype, vp8.vp8_free.argtypes = pointer, [pointer]
    vp8.vp8_encode.restype = ctypes.c_ssize_t
    vp8.vp8_encode.argtypes = [pointer, ctypes.c_char_p, size, size, pointer, size, size, ctypes.c_uint32, ctypes.c_double, pointer, pointer]
    vp8.vp8_picture.argtypes = [pointer] * 3
    assert not vp8.vp8_new(0, 10, 1) and not vp8.vp8_new(16384, 10, 1)
    width, height = 361, 203
    chance = random.Random(1)
    page = b"".join(chance.choice((bytes(4), b"\xff" * 4, chance.randbytes(4))) * chance.randint(1, 9) for _ in range(60_000))
    stream, sent = b"", []
    encoder = vp8.vp8_new(width, height, 3)
    out, whole, q = pointer(), ctypes.c_int32(), ctypes.c_uint32()
    # scrolls both ways, stands still, becomes something else, and one whole picture in between
    for number, (x, y) in enumerate([(0, 0), (0, 3), (0, 40), (5, 40), (5, 40), (5, 40), (90, 9), (91, 8), (0, 300), (0, 300), (0, 300)] * 2):
        picture = page[(y * width + x) * 4:][:width * height * 4]
        if number % 3 == 2:
            picture = picture[:9000] + bytes(3000) + picture[12000:]
        whole.value = number == 13
        length = vp8.vp8_encode(encoder, picture, len(picture), width * 4, None, 0, 0, 3000, number / 60, ctypes.byref(whole), ctypes.byref(out))
        assert length > 0 and whole.value == (number in (0, 13))
        stream += struct.pack("<IQ", length, number) + ctypes.string_at(out, length)
        data = ctypes.string_at(out, vp8.vp8_picture(encoder, ctypes.byref(out), ctypes.byref(q)))
        across, down = (width + 15) // 16 * 16, (height + 15) // 16 * 16
        for begin, stride, w, h in ((0, across, width, height), (across * down, across // 2, (width + 1) // 2, (height + 1) // 2),
                                    (across * down * 5 // 4, across // 2, (width + 1) // 2, (height + 1) // 2)):
            sent.append(b"".join(data[begin + stride * line:][:w] for line in range(h)))
    assert vp8.vp8_encode(encoder, picture, len(picture) - 1, width * 4, None, 0, 0, 3000, 1, ctypes.byref(whole), ctypes.byref(out)) == -1
    vp8.vp8_free(encoder)
    head = b"DKIF" + struct.pack("<HH4sHHIIII", 0, 32, b"VP80", width, height, 60, 1, len(sent) // 3, 0)
    seen = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "vp8", "-f", "ivf", "-i", "-", "-f", "rawvideo", "-fps_mode", "passthrough", "-"],
                          input=head + stream, capture_output=True, check=True).stdout
    assert seen == b"".join(sent), "guests see something else than the encoder thinks"
elif os.environ.get("RUST") and sys.platform == "linux":
    raise AssertionError("cannot check the encoder")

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
status, joined = call("/join", {"pin": srv.pin, "name": "Phone", "screen": "2400 1080 60 1.5" + "x" * 99})
assert status == 200 and devices()[0]["screen"] == "2400 1080 60 1.5" + "x" * 24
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
# a guest that is a monitor of its own has a touchscreen of its own, and without one its touch goes nowhere
srv.backend.events.clear()
srv.backend.screens = {"two": FakeInput()}
assert inject({**finger, "screen": "two"}, {**finger, "screen": "gone"}) == 101
assert srv.backend.screens["two"].events == [("touch", 1, 1.0, 0.5, True)] and srv.backend.events == [("lift",)]


# a touchscreen that another thread removes meanwhile: what still comes is dropped, and goes in no other file
gone = inputs.Screen.__new__(inputs.Screen)
inputs.Touches.__init__(gone)
gone.tracked, (gone.screen, gone.stylus) = 0, (os.open(os.devnull, os.O_WRONLY) for _ in range(2))
gone.touch(0, .5, .5, True)
gone.close()
gone.touch(0, .5, .5, True), gone.pen(.5, .5, 1, 0, 0, True, False)
# if the pen cannot be made, the touchscreen does not stay
class Half(inputs.Screen):
    def _create(self, label, *_, **__):
        if "pen" in label:
            raise OSError("full")
        return 7


closed, real_os, inputs.os = [], inputs.os, types.SimpleNamespace(close=lambda fd: closed.append(fd))
try:
    Half()
    raise AssertionError("made without a pen")
except OSError:
    inputs.os = real_os
assert closed == [7]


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

# a save that fails leaves nothing behind
folder = Path(tempfile.mkdtemp())
(folder / "taken").mkdir()
try:
    commander.private_write(folder / "taken", "x")
    raise AssertionError("it wrote over a folder")
except OSError:
    assert [path.name for path in folder.iterdir()] == ["taken"]

# the pairing survives a server restart, with no PIN and no Accept
srv.shutdown()
srv = start(store)
assert devices()[0]["state"] == "offline"
assert call("/join", {"token": "nope"})[0] == 401
key = call("/join", {"token": token, "standby": True})[1]["key"]
assert devices()[0]["state"] == "disconnected"
assert event(key) == {"state": "disconnected"}
answer = []
poll = threading.Thread(target=lambda: answer.append(event(key)))
poll.start()
time.sleep(0.2)
again = call("/join", {"token": token})[1]["key"]
poll.join(2)
assert answer == [{"state": "replaced"}]  # so that the older window stays away
assert len(devices()) == 1 and devices()[0]["state"] == "connected"
assert event(key) == {"state": "replaced"} and call("/poll", key="x")[0] == 403  # also if it was not asking just then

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

# stopped from the host app: guests are gone and get nothing, the host app still does, and can start it again
prefs.DATA = commander.DATA = Path(tempfile.mkdtemp())
admin = lambda action, **more: call("/admin", {"action": action, **more}, srv.host_key)[0]
state = lambda: call("/devices?since=-1", key=srv.host_key)[1]
assert call("/admin", {"action": "stop"})[0] == 403 and srv.on
removed = []
srv.monitors.append((1, None, monitors.Undo(removed.append, 1)))
key, old = call("/join", {"token": token})[1]["key"], srv.pin
assert event(key)["state"] == "connected"
answer = []
poll = threading.Thread(target=lambda: answer.append(call("/poll", key=key)))
poll.start()
time.sleep(0.2)
assert admin("stop") == 200 and not state()["running"] and removed == [1] and not srv.monitors
poll.join(2)
assert answer == [(200, {})] and call("/poll", key=key)[0] == 403  # told at once, not after the long poll
assert call("/join", {"token": token})[0] == call("/join", {"pin": srv.pin})[0] == 503
assert admin("cable", on=True) == 200 and not srv.cable.off
srv.finish_request(None, ("192.0.2.7", 1))  # would fail on None if it read anything
assert admin("start") == 200 and state()["running"] and srv.pin != old and not srv.tls
real_which, real_data, commander.DATA = commander.shutil.which, commander.DATA, Path(tempfile.mkdtemp())
commander.shutil.which = lambda name: None  # so that no window opens
assert admin("encoders") == 409 and (commander.DATA / "encoders").is_dir()
commander.shutil.which, commander.DATA = real_which, real_data
assert call("/join", {"token": token})[0] == 200  # still paired
if shutil.which("openssl"):  # the switch counts from the next start
    assert admin("encrypt", on=True) == 200 and state()["encrypt"] is True and not srv.tls
    assert admin("stop") == admin("start") == 200 and srv.tls and srv.fingerprint and srv.cable.scheme == "https"
    assert admin("encrypt", on=False) == admin("stop") == admin("start") == 200 and not srv.tls and srv.cable.scheme == "http"
# asked twice at once, it starts once; and where --extend fails, it stays off and says so
def slow_monitor(_size, number):
    time.sleep(.2)
    return monitors.Undo(removed.append, number) if number == 1 else None


real_monitor, monitors.start = monitors.start, slow_monitor
real_kind, monitors.kind = monitors.kind, lambda: ""  # whatever this desktop has installed
srv.extend = ["800x600"]
assert admin("stop") == 200
both = [threading.Thread(target=admin, args=("start",)) for _ in range(2)]
[one.start() for one in both], [one.join() for one in both]
assert srv.on and len(srv.monitors) == 1
srv.extend, removed[:] = ["800x600", "800x600"], []
assert admin("stop") == 200 and admin("start") == 409 and not srv.on and removed == [1, 1] and not srv.monitors
assert admin("start") == 409
monitors.start, srv.extend, removed[:] = lambda size, number: monitors.Undo(removed.append, (size, number)), [], []
assert admin("start") == 200  # each device's own monitor goes with it, the others stay
assert [admin("monitor", size=f"{n}00x600", **more) for n, more in ((8, {"for": "a"}), (9, {}), (7, {"for": "b"}))] == [200] * 3
assert admin("unmonitor", **{"for": "a"}) == 200 and removed == [("800x600", 1)] and len(srv.monitors) == 2
assert admin("monitor", size="600x600") == admin("stop") == 200 and removed[1:] == [("600x600", 4), ("700x600", 3), ("900x600", 2)]
assert admin("touchscreen", screen="x", on=True) == 409  # this computer has none
def newest(size, number):  # Windows can only remove the newest: one that others came after waits for them
    undo = monitors.Undo(removed.append, number)
    undo.newest = True
    return undo


assert admin("start") == 200
monitors.start, removed[:] = newest, []
assert [admin("monitor", size="800x600", **{"for": one}) for one in "ab"] == [200] * 2
assert admin("unmonitor", **{"for": "a"}) == 200 and not removed and len(srv.monitors) == 2
assert admin("unmonitor", **{"for": "b"}) == 200 and removed == [2, 1] and not srv.monitors
assert admin("stop") == 200
srv.stopping = True  # nothing is added behind the back of the final clean-up
assert not srv.add_monitor("800x600") and not srv.monitors
srv.stopping = False
monitors.start, monitors.kind, srv.extend = real_monitor, real_kind, []
assert admin("start") == 200
login, changed = commander.autostart, []
commander.autostart = lambda *a: changed.append(a)
srv.login = ["host.py"]
assert admin("boot", on=True) == 200 and changed == [("commander-host", ["host.py"], True)] and state()["boot"] is True
commander.autostart = login
kept = []
real = sys.stdout, sys.stderr
sys.stdout, sys.stderr = io.StringIO(), None
try:
    commander.keep_output(kept)
    print("hello")
    assert "".join(kept) == sys.stdout.getvalue() == "hello\n"
finally:
    sys.stdout, sys.stderr = real

# without encryption no key or text is accepted, the mouse still is
typing = [{"t": "key", "code": "KeyA", "down": True}, {"t": "text", "text": "hi"}]
assert inject(*typing) == 101 and srv.backend.events == [("lift",)]
assert call("/admin", {"action": "quit"}, srv.host_key)[0] == 200

# discovery
listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", commander.DISCOVERY_PORT))
threading.Thread(target=commander.answer_discovery, args=(srv, listener), daemon=True).start()
assert f"127.0.0.1:{srv.server_address[1]}" in guest_app.discover(["127.0.0.1"], wait=0.5)
with contextlib.suppress(OSError):  # it ends the wait even where it fails
    listener.shutdown(socket.SHUT_RDWR)
listener.close()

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
    assert list(inputs.keystrokes(spanish, "^")) == [spanish["dead_circumflex"], spanish[" "]]
    assert list(inputs.keystrokes(spanish, "–…")) == list(inputs.keystrokes(spanish, "-..."))

    # a Wayland desktop says itself which one it uses, in pieces of any size
    if sys.platform == "linux":
        place, given = Path(tempfile.mkdtemp()) / "wayland", tempfile.TemporaryFile()
        given.write(b"the keymap\0")
        given.flush()
        told = lambda target, what, body=b"": struct.pack("=II", target, (8 + len(body)) << 16 | what) + body

        def desktop():
            with socket.socket(socket.AF_UNIX) as waiting:
                waiting.bind(str(place))
                waiting.listen()
                ready.set()
                with waiting.accept()[0] as program:
                    assert len(program.recv(24, socket.MSG_WAITALL)) == 24
                    for byte in (told(2, 0, struct.pack("=II", 1, 5) + b"wl_x\0\0\0\0" + struct.pack("=I", 1))
                                 + told(2, 0, struct.pack("=II", 7, 8) + b"wl_seat\0" + struct.pack("=I", 9)) + told(3, 0, bytes(4))):
                        program.send(bytes([byte]))
                    assert program.recv(56, socket.MSG_WAITALL)[8:12] == struct.pack("=I", 7)
                    socket.send_fds(program, [told(5, 0, struct.pack("=II", 1, 11))], [given.fileno()])

        ready = threading.Event()
        threading.Thread(target=desktop, daemon=True).start()
        real_place, os.environ["WAYLAND_DISPLAY"] = os.environ.get("WAYLAND_DISPLAY"), str(place)
        assert ready.wait(5) and inputs.wayland_keymap() == b"the keymap"
        os.environ["WAYLAND_DISPLAY"] = str(place) + "x"  # none there
        assert inputs.wayland_keymap() is None
        os.environ.pop("WAYLAND_DISPLAY") if real_place is None else os.environ.update(WAYLAND_DISPLAY=real_place)

# the pen: pressure and tilt, a floor under the pressure so that a light touch counts, and nothing left behind
class Paper(inputs.Screen):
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
    refused_whole()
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

# the control window hears of a device that asks at once, and when it no longer does
folder = Path(tempfile.mkdtemp())
srv = start(folder / "devices.json")
heard, link = queue.Queue(), f"http://localhost:{srv.server_address[1]}/host?key={srv.host_key}"
follower = threading.Thread(target=host_app.follow, args=(link, heard.put))
follower.start()
waiting = lambda: [d for d in heard.get(timeout=5)["devices"] if d["state"] == "pending"]
assert waiting() == []
call("/join", {"pin": srv.pin, "name": "Phone"})
asking, = waiting()
assert asking["name"] == "Phone"
assert host_app.call(link, "/control", {"action": "accept", "id": asking["id"]}) == {}
assert waiting() == [] and devices()[0]["state"] == "connected"
with srv.changed:
    srv.stopping = True
    srv.bump()
follower.join(5)
assert not follower.is_alive() and heard.get(timeout=5) is None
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

# which monitor touch goes to, and which one was picked in the desktop's dialog
if shutil.which("node"):
    text = Path(__file__).with_name("host.html").read_text(encoding="utf-8")
    functions = "".join(text[text.index(start):text.index(end)] for start, end in (
        ("// The monitor that this device's touch", "// Input goes to the server"), ("async function findPlace(", "// KDE keeps a touchscreen")))
    subprocess.run(["node", "-e", """
const main = { name: 'main', picture: [1920, 1080], left: 0, top: 0, width: 1920, height: 1080 };
const phone = { name: 'phone', picture: [1200, 2400], left: 1920, top: 0, width: 600, height: 1200 };
let places = [main, phone], own = new Map(), mine = new Map(), touching = new Map(), details = null, stream = {}, size = {}, chosen = '';
const source = id => own.get(id) || stream, settings = () => ({ screen: chosen }), $ = () => ({ value: '' });
const locate = async () => places, pictureSize = async () => size, turnTouch = () => {};
""" + functions + """
const assert = require('assert'), touch = { t: 'touch', x: .5, y: .5 }, click = { ...touch, t: 'down' };
(async () => {
  const picked = async (before, width, height) => { size = { width, height }; const media = {}; await findPlace(media, before); return media.place?.name; };
  assert.equal(await picked([main], 1920, 1080), 'phone');  // made by the dialog, whatever its size
  assert.equal(await picked(places, 1200, 2400), 'phone');
  assert.equal(await picked(places, 1920, 1080), 'main');
  assert.equal(await picked(places, 640, 480), undefined);  // a window
  assert.deepEqual(toDesktop(touch, 'x'), touch);  // unknown: as it came
  stream.place = phone;
  assert.deepEqual(toDesktop({ ...click, screen: 'evil' }, 'x'), { ...click, x: 2220 / 2520, y: .5 });
  assert.deepEqual(toDesktop(touch, 'x'), { ...touch, x: 2220 / 2520, y: .5 });  // it could get no touchscreen
  touching.set('phone', true);
  assert.deepEqual(toDesktop({ ...touch, screen: 'evil' }, 'x'), { ...touch, screen: 'phone' });
  [details, chosen] = [{ screens: [main, phone].map(({ name, ...rest }) => rest) }, '0'];  // the user's choice wins
  assert.equal(landing('x').name, 'main');
  chosen = '';
  own.set('x', {}), mine.set('x', { name: 'phone' }), stream.place = main;  // a monitor of its own
  assert.equal(landing('x').name, 'phone');
  assert.equal(landing('x').at, phone);
  own.set('x', { place: main });  // but another one was picked
  assert.equal(landing('x').name, 'main');
})().catch(error => { console.error(error); process.exit(1); });"""], check=True)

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
    host_page = Path(__file__).with_name("host.html").read_text(encoding="utf-8")
    functions += host_page[host_page.index("const DEFAULTS ="):host_page.index("function settings(id)")]
    subprocess.run(["node", "-e", "const STRINGS = {en: {}, es: {}}, native = null;" + functions + """
const assert = require('assert');
// what the host app really saves for a device comes back, without the desktop's permission to film
globalThis.localStorage = { 'device:0123456789abcdef': JSON.stringify({ ...DEFAULTS, extend: true, size: '1920x1080@60', zoom: 1.5, token: 'secret' }) };
Object.defineProperty(localStorage, 'getItem', { value: key => localStorage[key] });
const exported = JSON.stringify(collect());
assert(!exported.includes('secret') && !exported.includes('token'));
assert.equal(JSON.parse(parseImport(exported).settings['device:0123456789abcdef']).size, '1920x1080@60');
assert.equal(typeof parseImport(JSON.stringify({ app: 'commander', formatVersion: 1, settings: { 'device:0123456789abcdef': JSON.stringify({ ...DEFAULTS, token: undefined }) } })), 'object');
const file = (settings, native) => JSON.stringify({ app: 'commander', formatVersion: 1, settings, native });
const device = values => ({ 'device:0123456789abcdef': JSON.stringify(values) });
for (const good of [file({ prefs: '{"fps":"120","keys":false,"pen":true,"exit":"off"}', lang: 'es', theme: '' }), file(device({ control: false, left: 50, screen: '1', rotate: 12.5, wall: 2, fps: 30, mbps: 5 })),
  file({ prefs: '{"fps":"auto"}' }), file(device({ fps: 240 })), file({}, { auto: true, address: 'pc.local', lang: '' })]) assert.equal(typeof parseImport(good), 'object', good);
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
def check_relay(phone, page, other, user, password):
    """`phone` is a connection to the relay. `page` is the socket that it may talk to, `other` one that it may not."""
    answers = phone.makefile("rb")

    def ask(kind, *more, key=hashlib.md5(f"{user}:commander:{password}".encode()).digest()):
        phone.sendall(relay.message(kind, b"t" * 12, relay.attribute(6, user.encode()), *more, key=key))
        kind, size = struct.unpack("!HH", answers.read(4))
        answers.read(16)
        return kind, relay.attributes(answers.read(size))[0]

    address = lambda sock: relay.attribute(0x12, relay.packed(sock))
    number = lambda n: relay.attribute(0x0C, struct.pack("!HH", n, 0))
    assert ask(relay.ALLOCATE, key=b"wrong")[0] == 0x113 and ask(relay.ALLOCATE, key=None)[0] == 0x113
    assert ask(relay.BINDING)[0] == 0x101 and ask(relay.REFRESH)[0] == 0x114
    kind, found = ask(relay.ALLOCATE)
    assert kind == 0x103 and ask(relay.ALLOCATE)[0] == 0x113
    entrance = relay.unpacked(found[0x16])
    page_address, other_address = ((entrance[0], sock.getsockname()[1]) for sock in (page, other))
    assert ask(relay.CHANNEL, number(0x4001), address(other_address))[0] == 0x119  # only to the host page
    assert ask(relay.PERMISSION)[0] == 0x108
    page.sendto(b"hi", entrance)  # before it has a channel
    kind, size = struct.unpack("!HH", answers.read(4))
    answers.read(16)
    found = relay.attributes(answers.read(size))[0]
    assert kind == relay.DATA and found[0x13] == b"hi" and relay.unpacked(found[0x12]) == page_address
    assert ask(relay.CHANNEL, number(0x4000), address(page_address))[0] == 0x109
    phone.sendall(b"\x40\x00\x00\x03abc\x00" + b"\x40\x01\x00\x03bad\x00")
    phone.sendall(relay.message(relay.SEND, b"t" * 12, address(other_address), relay.attribute(0x13, b"bad")))
    assert page.recv(99) == b"abc"
    other.sendto(b"bad", entrance)  # another program on this computer
    page.sendto(b"hello", entrance)
    assert answers.read(12) == b"\x40\x00\x00\x05hello\x00\x00\x00"
    for sock in (page, other):
        try:
            raise AssertionError(sock.recv(99))
        except TimeoutError:
            pass
    phone.sendall(relay.message(relay.SEND, b"t" * 12, address(page_address), relay.attribute(0x13, b"last")))
    assert page.recv(99) == b"last"
    phone.close()


def udp_pair(host):
    pair = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2)]
    for sock in pair:
        sock.bind((host, 0))
        sock.settimeout(0.5)
    return pair


passes = relay.Passes()
page, other = udp_pair("127.0.0.1")
with page, other, socket.create_server(("127.0.0.1", 0)) as listener:
    user, password = passes.add(f"a=candidate:1 1 udp 1 127.0.0.1 {page.getsockname()[1]} typ host\r\n")
    phone = socket.create_connection(listener.getsockname(), timeout=5)
    threading.Thread(target=relay.serve, args=(listener.accept()[0], passes, "127.0.0.1"), daemon=True).start()
    check_relay(phone, page, other, user, password)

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

# the server from outside, as the control window runs it. Everything here holds for both of them, the one in Rust and the
# one in Python, and they take over from each other: a device stays paired.
home = Path(tempfile.mkdtemp())
tools = home / "tools"
tools.mkdir()
if os.name != "nt":  # a phone on a cable, which writes down what it is told
    (tools / "adb").write_text(f"""#!/bin/sh
echo "$*" >> "{home}/adb.log"
case "$*" in
  devices) printf 'List of devices attached\\nA1\\tdevice\\nB2\\tunauthorized\\n' ;;
  *"pm path dev.commander.guest") echo package:/x ;;
esac
""")
    (tools / "adb").chmod(0o755)
    (tools / "pactl").write_text("#!/bin/sh\necho 7\n")  # the sound server
    (tools / "pactl").chmod(0o755)
outside = {name: value for name, value in os.environ.items() if not name.startswith(("XDG_", "WAYLAND_", "COMMANDER_", "DISPLAY", "XAUTH", "DBUS_"))}
outside.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home), PYTHONUNBUFFERED="1",
               PATH=str(tools) + os.pathsep + os.environ["PATH"])


def run_managed(*options):
    """The process, with `srv` set for call() and the others."""
    global srv
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    process = subprocess.Popen([sys.executable, commander.__file__, "--managed", "--no-app", "--port", str(port), *options],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", env=outside)
    link = next(line for line in process.stdout if line.startswith("Host app URL")).split()[-1]
    srv = types.SimpleNamespace(server_address=("127.0.0.1", port), host_key=link.split("key=")[1])
    return process


def close_managed(process):
    """Ends with its pipe, cleanly, and tells the host app."""
    waiting, version = [], state()["version"]
    poll = threading.Thread(target=lambda: waiting.append(call(f"/devices?since={version}", key=srv.host_key)[1]))
    poll.start()
    time.sleep(0.3)
    process.stdin.close()
    assert process.wait(10) == 0
    poll.join(5)
    assert waiting[0]["stopping"] is True
    with socket.socket() as closed:
        assert closed.connect_ex(srv.server_address) != 0
    process.stdout.close()


def in_script(text, name):
    """The value of a constant at the start of a script."""
    return json.JSONDecoder().raw_decode(text, text.index(name + " = ") + len(name) + 3)[0]


def pair_up(name):
    key = call("/join", {"pin": state()["pin"], "name": name})[1]["key"]
    assert event(key) == {"state": "pending"}
    device_id = next(d["id"] for d in devices() if d["state"] == "pending")
    assert control("accept", device_id) == 200
    return key, device_id, event(key)["token"]


def check_outside(kind, token):
    """Returns the token of a paired device for the other server, and what must be the same for both."""
    same = {}
    process = run_managed(*(["--python"] if kind == "python" else []))
    address, port = commander.lan_address(), srv.server_address[1]
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as page_:
        assert ("Python" in page_.headers["Server"]) == (kind == "python"), page_.headers["Server"]
        assert page_.read() == (commander.ROOT / "view.html").read_bytes()
        assert page_.headers["Cache-Control"] == "no-store" and page_.headers["X-Frame-Options"] == "DENY"

    # pages, and who gets them
    script, pages = call("/common.js")[1].decode(), call("/pages")[1].decode()
    same["script"] = in_script(script, "const APP"), in_script(script, "STRINGS"), script.partition("};\n")[2]
    assert "GNU GENERAL PUBLIC LICENSE" in pages and not re.search(r"__[A-Z]+__", pages) and "</script>" in pages
    same["pages"] = in_script(pages, "DOCS"), pages.count("<script"), pages.partition("<script")[0]
    host = call(f"/host?key={srv.host_key}")[1].decode()
    same["host"] = {**in_script(host, "config"), "key": "", "port": 0, "paired": None}
    if shutil.which("node"):
        for text in (pages, script + "\n".join(re.findall(r"<script>\n(.*?)</script>", host, re.S))):
            text = "\n".join(re.findall(r"<script>\n(.*?)</script>", text, re.S)) or text
            subprocess.run(["node", "--check", "-"], input=text, text=True, encoding="utf-8", check=True)
    page = f"/host?key={srv.host_key}"
    evil = {"Host": "evil.example"}
    assert [call(p)[0] for p in ("/host", "/host?key=x", "/nothing", "/poll", "/devices", "/sender?key=x", "/../server.py")] \
        == [404, 404, 404, 403, 404, 404, 404]
    assert call(page, headers=evil)[0] == call("/devices?since=-1", key=srv.host_key, headers=evil)[0] == 404
    assert call("/icon.png")[1].startswith(b"\x89PNG") and call("/icon.svg")[1].startswith(b"<svg ") and call("/theme.css")[0] == 200
    drawn = call(f"/qr.svg?key={srv.host_key}&address={address}")
    assert drawn == (200, qr.svg(f"http://{address}:{port}/#pin={state()['pin']}").encode())
    assert call(f"/qr.svg?key={srv.host_key}&address=evil.example")[0] == call(f"/qr.svg?key=x&address={address}")[0] == 404
    assert address in state()["addresses"]
    same["virtual"] = state()["virtual"]

    # requests that make no sense, and several over one connection
    for body in (b"", b"{", b"[]", b'"x"', b"{}", b"x" * 300_000):
        with socket.create_connection(srv.server_address, timeout=5) as raw:
            raw.sendall(b"POST /join HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(body) + body[:1000])
            assert raw.recv(99).startswith(b"HTTP/1.1 400"), body[:9]
    with socket.create_connection(srv.server_address, timeout=5) as raw:
        raw.sendall(b"GET /nothing HTTP/1.1\r\nHost: x\r\n\r\n" * 2 + b"GET /nothing HTTP/1.1\r\nConnection: close\r\n\r\n")
        received = b""
        while part := raw.recv(9999):
            received += part
        assert received.count(b"HTTP/1.1 404") == 3
    click = {"t": "down", "b": 0, "x": 2, "y": -1}
    assert inject(click, key="") == inject(click, host="evil.example") == 404
    # nothing here moves the real pointer: what is not a proper event, and keys without encryption
    assert inject({"t": "scroll"}, {"t": "key", "code": "KeyA", "down": True}, {"t": "text", "text": "hi"}, [], {"pad": "x" * 200}) == 101

    # a device that the other server paired comes back
    if token:
        key = call("/join", {"token": token, "standby": True})[1]["key"]
        assert devices()[0]["name"] == "Phone ñ" and devices()[0]["state"] == "disconnected" and event(key) == {"state": "disconnected"}
        assert control("forget", devices()[0]["id"]) == 200 and event(key) == {"state": "forgotten"} and devices() == []
        assert call("/join", {"token": token})[0] == 401

    # a new one waits, is accepted, gets the offer and answers
    key = call("/join", {"pin": state()["pin"], "name": " Phone ñ "})[1]["key"]
    assert event(key) == {"state": "pending"} and guest("connect", key) == 409
    [device] = devices()
    assert device == {"id": device["id"], "name": "Phone ñ", "ip": device["ip"], "state": "pending", "epoch": 0, "answer": None,
                      "paired": False, "once": False, "screen": ""}
    assert call("/control", {"action": "accept", "id": device["id"]}, key)[0] == 403
    assert control("connect", device["id"]) == control("accept", "x") == 409 and control("accept", device["id"]) == 200
    accepted = event(key)
    token = accepted.pop("token")
    assert accepted == {"state": "connected", "once": False}
    saved = json.loads((home / ".commander" / "devices.json").read_text(encoding="utf-8"))
    assert saved[device["id"]]["name"] == "Phone ñ" and saved[device["id"]]["token"] == hashlib.sha256(token.encode()).hexdigest()
    if os.name != "nt":
        assert (home / ".commander" / "devices.json").stat().st_mode & 0o077 == 0
    sdp = ("v=0\r\na=candidate:1 1 udp 2113937151 1234-abcd.local 5000 typ host\r\n"
           "a=candidate:2 1 udp 1 10.0.0.9 5001 typ host\r\n")
    assert call("/offer", {"to": device["id"], "offer": "o1", "sdp": sdp}, srv.host_key)[0] == 200
    assert event(key) == {"sdp": sdp.replace("1234-abcd.local", address), "offer": "o1"}
    assert call("/answer", {"offer": "o1", "sdp": sdp}, key)[0] == 200
    assert devices()[0]["answer"] == {"sdp": sdp.replace("1234-abcd.local", device["ip"]), "offer": "o1"}
    assert call("/answer", {"offer": "o1", "sdp": sdp}, "x")[0] == 403 and call("/offer", {"to": "x"}, "x")[0] == 403
    epoch = devices()[0]["epoch"]
    assert control("disconnect", device["id"]) == 200 and event(key) == {"state": "disconnected"}
    assert call("/offer", {"to": device["id"], "offer": "o2", "sdp": sdp}, srv.host_key)[0] == 200  # not delivered
    assert guest("connect", key) == 200 and event(key) == {"state": "connected"} and devices()[0]["epoch"] > epoch
    answer = []
    poll = threading.Thread(target=lambda: answer.append(event(key)))
    poll.start()
    time.sleep(0.2)
    again = call("/join", {"token": token})[1]["key"]
    poll.join(2)
    assert answer == [{"state": "replaced"}]
    before = state()["version"]
    assert guest("nothing", again) == 409 and call("/join", {"token": "nope"})[0] == 401 and state()["version"] == before
    assert event(key) == {"state": "replaced"} and call("/poll", key="x")[0] == 403 and len(devices()) == 1  # also if it was not asking just then
    assert guest("leave", again) == 200 and devices() == [{"id": device["id"], "name": "Phone ñ", "state": "offline", "paired": True}]

    # rejected, cancelled, allowed once
    key = call("/join", {"pin": state()["pin"]})[1]["key"]
    asking = next(d for d in devices() if d["state"] == "pending")
    assert asking["name"] == "Unnamed device" and control("reject", asking["id"]) == 200
    assert [event(key), event(key)] == [{"state": "pending"}, {"state": "rejected"}] and len(devices()) == 1
    assert guest("disconnect", call("/join", {"pin": state()["pin"]})[1]["key"]) == 200 and len(devices()) == 1
    key = call("/join", {"pin": state()["pin"], "name": "x" * 99})[1]["key"]
    asking = next(d for d in devices() if d["state"] == "pending")
    assert asking["name"] == "x" * 40 and control("once", asking["id"]) == 200
    event(key)
    once = event(key)["token"]
    assert next(d for d in devices() if d["id"] == asking["id"])["once"]
    assert asking["id"] not in json.loads((home / ".commander" / "devices.json").read_text(encoding="utf-8"))
    assert control("disconnect", asking["id"]) == 200 and event(key) == {"state": "forgotten"} and call("/join", {"token": once})[0] == 401

    # wrong PINs lock this address out until there is a new PIN; closed to new connections
    wrong = "000000" if state()["pin"] != "000000" else "111111"
    assert [call("/join", {"pin": wrong})[0] for _ in range(5)] == [403] * 5 and call("/join", {"pin": state()["pin"]})[0] == 429
    assert admin("newpin") == 200 and call("/admin", {"action": "newpin"})[0] == 403
    assert re.fullmatch(r"\d{6}", state()["pin"]) and call("/join", {"pin": wrong})[0] == 403
    assert admin("open", on=False) == 200 and state()["open"] is False
    assert call("/join", {"pin": state()["pin"]})[0] == call("/join", {"token": token})[0] == 503 and admin("open", on=True) == 200

    # what the host app asks of the system, as far as it opens nothing
    assert [admin("monitor", size="1x1; rm"), admin("arrange", mode="extend; rm"), admin("nonsense"), admin("open")] == [409, 409, 400, 400]
    assert admin("boot", on=True) == 200 and state()["boot"] is True
    if sys.platform == "linux":
        entry = home / ".config" / "autostart" / "commander-host.desktop"
        same["login"] = entry.read_text(encoding="utf-8")
        assert str(commander.ROOT / "host.py") in same["login"]
        assert admin("boot", on=False) == 200 and not entry.exists() and state()["boot"] is False
    assert admin("window") == 200
    assert next(line for line in process.stdout if line.startswith(("Show", "Guest"))) and state()["running"]
    same["output"] = [line.split("  ")[0] for line in state()["output"].splitlines()]

    # discovery: another server on this computer may answer first
    assert f"127.0.0.1:{port}" in guest_app.discover(["127.0.0.1"], wait=0.5) or same["output"][0].startswith("Discovery is off")

    # a phone on a cable, and the relay for its video
    if os.name != "nt":
        (home / "adb.log").unlink(missing_ok=True)
        assert admin("cable", on=True) == 200
        deadline = time.monotonic() + 8
        while state()["cable"] != "usb.on" and time.monotonic() < deadline:
            time.sleep(0.05)
        told = (home / "adb.log").read_text()
        phone_port = int(re.search(r"reverse tcp:(\d+) tcp:%d$" % port, told, re.M)[1])
        same["adb"] = phone_port, re.sub(r":%d\b" % port, ":PORT", told).splitlines()[:6]
        key = call("/join", {"token": token}, headers={"Host": f"127.0.0.1:{phone_port}"})[1]["key"]
        assert event(key) == {"state": "connected"}
        page_socket, other = udp_pair("")
        with page_socket, other:
            sdp = f"a=candidate:1 1 udp 1 1234.local {page_socket.getsockname()[1]} typ host\r\n"
            call("/offer", {"to": devices()[0]["id"], "offer": "o", "sdp": sdp}, srv.host_key)
            way = event(key)["relay"]
            assert way["urls"] == f"turn:127.0.0.1:{phone_port}?transport=tcp"
            check_relay(socket.create_connection(srv.server_address, timeout=5), page_socket, other, way["username"], way["credential"])
        assert guest("leave", key) == 200 and admin("cable", on=False) == 200 and state()["cable"] == ""
        with socket.create_connection(srv.server_address, timeout=5) as raw:  # nobody listens to this protocol now
            raw.sendall(relay.message(relay.ALLOCATE, b"t" * 12))
            with contextlib.suppress(ConnectionResetError):
                assert raw.recv(9) == b""

    # stopped and started from the host app, with and without encryption
    key, old = call("/join", {"token": token})[1]["key"], state()["pin"]
    event(key)
    answer = []
    poll = threading.Thread(target=lambda: answer.append(call("/poll", key=key)))
    poll.start()
    time.sleep(0.2)
    if os.name != "nt":
        assert admin("audio") == 200
    assert admin("stop") == 200 and not state()["running"]
    assert admin("audio") == admin("monitor", size="800x600") == 409  # nobody would remove them
    poll.join(2)
    assert answer == [(200, {})] and call("/join", {"token": token})[0] == 503  # told at once, not after the long poll
    if shutil.which("openssl"):
        assert admin("encrypt", on=True) == 200 and state()["encrypt"] is True
        assert admin("start") == 200 and state()["running"] and state()["pin"] != old
        mark = in_script(call(f"/host?key={srv.host_key}")[1].decode(), "config")["fingerprint"]
        der = guest_app.certificate("127.0.0.1", port)
        same["certificate"] = mark
        assert hashlib.sha256(der).hexdigest().upper() == mark
        assert os.name == "nt" or (home / ".commander" / "tls.key").stat().st_mode & 0o077 == 0
        assert call("/join", {"token": token}, headers={"Host": "192.0.2.1"})[0] == 403  # plain HTTP guest
        refused_whole()
        with socket.create_connection(srv.server_address, timeout=5) as plain:
            plain.sendall(b"GET /?name=x HTTP/1.1\r\nHost: 192.0.2.1:8080\r\nConnection: close\r\n\r\n")
            assert b"Location: https://192.0.2.1:8080/?name=x\r\n" in plain.recv(500)
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        for version in (ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3):
            context.minimum_version = context.maximum_version = version
            wish = urllib.request.Request(f"https://127.0.0.1:{port}/join", json.dumps({"token": token}).encode())
            with urllib.request.urlopen(wish, context=context, timeout=5) as answered:
                key = json.load(answered)["key"]
            with urllib.request.urlopen(f"https://127.0.0.1:{port}/pages", context=context, timeout=5) as answered:
                assert answered.read().decode() == call("/pages")[1].decode()
        assert event(key) == {"state": "connected"}
        assert admin("encrypt", on=False) == admin("stop") == 200
    assert admin("start") == 200 and state()["running"] and in_script(call(f"/host?key={srv.host_key}")[1].decode(), "config")["fingerprint"] == ""
    (home / ".commander" / "host.json").unlink(missing_ok=True)
    close_managed(process)
    return token, same


token, by_python = check_outside("python", None)
native = commander.native()
if native:
    token, by_rust = check_outside("rust", token)
    for name, value in by_python.items():
        assert by_rust[name] == value, (name, value, by_rust[name])
    check_outside("python", token)
    if sys.platform != "win32":  # another way to end it, and the options that are wrong
        process = run_managed()
        process.terminate()
        assert process.wait(10) == 0
        process.stdin.close()
    for wrong, code in ((["--close-delay", "3"], 2), (["--port", "x"], 2), (["--nothing"], 2)):
        assert subprocess.run([native, *wrong], capture_output=True).returncode == code
    with socket.create_server(("0.0.0.0", 0)) as taken:
        result = subprocess.run([native, "--no-app", "--port", str(taken.getsockname()[1])], capture_output=True, text=True, env=outside)
        assert result.returncode == 1 and "Cannot use port" in result.stderr
    if sys.platform == "linux":  # the host page and sender.py: messages of any size, and it ends with the page
        fake = Path(tempfile.mkdtemp())
        for path in commander.ROOT.iterdir():
            if path.name not in ("sender.py", ".git"):
                (fake / path.name).symlink_to(path)
        (fake / "sender.py").write_text("import os, sys\nprint(os.getpid(), flush=True)\n"
                                       "for line in sys.stdin: print(line.strip()[::-1], flush=True)\nprint('bye')")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        process = subprocess.Popen([native, "--managed", "--no-app", "--port", str(port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   text=True, env={**outside, "COMMANDER_ROOT": str(fake), "WAYLAND_DISPLAY": "none"})
        key = next(line for line in process.stdout if line.startswith("Host app URL")).split("key=")[1].strip()
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            sock.sendall(f"GET /sender?key={key} HTTP/1.1\r\nHost: localhost:{port}\r\nSec-WebSocket-Key: x\r\n\r\n".encode())
            head = b""
            while not head.endswith(b"\r\n\r\n"):
                head += sock.recv(1)
            assert head.split()[1] == b"101"
            assert exactly(sock, exactly(sock, 2)[1]).isdigit()
            assert talk(sock, "abc" * 50) == (0x81, "cba" * 50) and talk(sock, "short") == (0x81, "trohs")
            assert talk(sock, "x" * 40_000)[1] == "x" * 40_000 and talk(sock, "x" * 127)[1] == "x" * 127
            sock.sendall(b"\x88\x80" + bytes(4))
            assert exactly(sock, 7) == b"\x81\x03bye\x88\x00"
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:  # it can be ended, which closes the socket
            sock.sendall(f"GET /sender?key={key} HTTP/1.1\r\nHost: localhost:{port}\r\nSec-WebSocket-Key: x\r\n\r\n".encode())
            while sock.recv(1) != b"\x81":
                pass
            os.kill(int(exactly(sock, sock.recv(1)[0])), signal.SIGTERM)
            assert exactly(sock, 2) == b"\x88\x00"
        process.stdin.close()
        assert process.wait(10) == 0
elif os.environ.get("RUST"):  # CI builds it first
    raise AssertionError("the Rust server does not run")
else:
    print("skipped the Rust server: build it with cargo build --release in rust/")

# where the Rust server is damaged or missing, the Python one starts
with tempfile.TemporaryDirectory() as folder:
    real_root, commander.ROOT = commander.ROOT, Path(folder)
    assert commander.native() is None
    broken = Path(folder, "commander-server.exe" if os.name == "nt" else "commander-server")
    broken.write_text("#!/bin/sh\nexit 1\n")
    broken.chmod(0o755)
    assert commander.native() is None
    broken.write_bytes(b"\0\1\2")
    assert commander.native() is None
    commander.ROOT = real_root
print("ok")
