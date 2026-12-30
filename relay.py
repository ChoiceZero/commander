"""Carries video through a USB cable: a small TURN server (RFC 8656) over TCP. Standard library only.

Browsers send video over UDP, which adb cannot pass on. They do know how to reach a relay over TCP, so the guest
talks to this one, and it talks UDP to the host page on this same computer, and to nothing else."""
import hashlib
import hmac
import re
import secrets
import socket
import struct
import threading

COOKIE = 0x2112A442
REALM = b"commander"
BINDING, ALLOCATE, REFRESH, SEND, DATA, PERMISSION, CHANNEL = 1, 3, 4, 0x16, 0x17, 8, 9
CANDIDATE = re.compile(r"a=candidate:\S+ \d+ udp \d+ (\d+\.\d+\.\d+\.\d+) (\d+) ", re.I)


def attribute(kind, value):
    return struct.pack("!HH", kind, len(value)) + value + bytes(-len(value) % 4)


def packed(address):
    host, port = address
    return struct.pack("!BBHI", 0, 1, port ^ COOKIE >> 16, int.from_bytes(socket.inet_aton(host), "big") ^ COOKIE)


def unpacked(value):
    """(host, port), or None for IPv6, which the relay does not have."""
    if len(value) != 8 or value[1] != 1:
        return None
    _, _, port, host = struct.unpack("!BBHI", value)
    return socket.inet_ntoa((host ^ COOKIE).to_bytes(4, "big")), port ^ COOKIE >> 16


def message(kind, transaction, *attributes, key=None):
    body = b"".join(attributes)
    data = struct.pack("!HHI", kind, len(body) + (24 if key else 0), COOKIE) + transaction + body
    return data + attribute(8, hmac.digest(key, data, "sha1")) if key else data


def attributes(body):
    """({attribute: value}, how many bytes come before the signature)."""
    found, at, signed = {}, 0, None
    while at + 4 <= len(body):
        kind, size = struct.unpack_from("!HH", body, at)
        if kind == 8 and signed is None:
            signed = at
        found.setdefault(kind, body[at + 4:at + 4 + size])
        at += 4 + size + -size % 4
    return found, signed


class Passes:
    """Who may use the relay, and where to: one user name per video connection, for the ports in that offer."""

    def __init__(self):
        self.users = {}

    def add(self, sdp):
        user, password = secrets.token_hex(8), secrets.token_urlsafe(16)
        peers = {int(port): (host, int(port)) for host, port in CANDIDATE.findall(sdp)}
        key = hashlib.md5(b":".join((user.encode(), REALM, password.encode()))).digest()  # what the standard asks for
        self.users[user.encode()] = key, peers
        return user, password


def serve(connection, passes, address):
    """One guest's connection, until it closes. `address` is this computer's, where the host page finds the relay."""
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    stream, nonce, sending = connection.makefile("rb"), secrets.token_hex(8).encode(), threading.Lock()
    channels, numbers = {}, {}  # number -> peer, peer -> number
    key, peers, relay = None, {}, None  # peers: port -> address, as the offer has it

    def reply(data):
        with sending:
            connection.sendall(data)

    def back():
        """From the host page to the guest."""
        try:
            while True:
                data, (host, port) = relay.recvfrom(65535)
                peer = peers.get(port)
                # The host page may answer from another of this computer's addresses, never from another computer.
                if not peer or host not in (address, "127.0.0.1", *(known for known, _ in peers.values())):
                    continue
                if peer in numbers:
                    reply(struct.pack("!HH", numbers[peer], len(data)) + data + bytes(-len(data) % 4))
                else:
                    reply(message(DATA, secrets.token_bytes(12), attribute(0x12, packed(peer)), attribute(0x13, data)))
        except (OSError, TypeError):
            pass  # either side closed, which can also read as a packet from nowhere

    try:
        while len(head := stream.read(4)) == 4:
            kind, size = struct.unpack("!HH", head)
            if kind >= 0x4000:  # video on a channel
                data = stream.read(size + -size % 4)[:size]
                if kind in channels:
                    relay.sendto(data, channels[kind])
                continue
            cookie, transaction, body = stream.read(4), stream.read(12), stream.read(size)
            if cookie != COOKIE.to_bytes(4, "big") or len(body) != size:
                return
            found, signed = attributes(body)
            peer = unpacked(found.get(0x12, b""))
            if kind == SEND:
                if relay and peer in peers.values():
                    relay.sendto(found.get(0x13, b""), peer)
                continue
            if kind == BINDING:
                reply(message(kind | 0x100, transaction, attribute(0x20, packed(connection.getpeername()))))
                continue

            def refuse(code, *more):
                reply(message(kind | 0x110, transaction, attribute(9, struct.pack("!HBB", 0, code // 100, code % 100)), *more))
            known = passes.users.get(found.get(6))
            good = known and signed is not None and (key is None or key == known[0]) and hmac.compare_digest(
                found[8], hmac.digest(known[0], struct.pack("!HH", kind, signed + 24) + cookie + transaction
                                      + body[:signed], "sha1"))
            if not good:
                refuse(401, attribute(0x14, REALM), attribute(0x15, nonce))
                continue
            key = known[0]
            lifetime = attribute(0x0D, struct.pack("!I", 600))
            if kind == ALLOCATE:
                if relay:
                    refuse(437)
                    continue
                peers = known[1]
                relay = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                relay.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)  # a key frame comes all at once
                relay.bind((address, 0))
                threading.Thread(target=back, daemon=True).start()
                reply(message(kind | 0x100, transaction, attribute(0x16, packed(relay.getsockname())),
                              attribute(0x20, packed(connection.getpeername())), lifetime, key=key))
            elif not relay:
                refuse(437)
            elif kind == REFRESH:
                reply(message(kind | 0x100, transaction, lifetime, key=key))
                if found.get(0x0D) == bytes(4):
                    return
            elif kind == PERMISSION:  # the addresses are checked again for every packet
                reply(message(kind | 0x100, transaction, key=key))
            elif kind == CHANNEL and peer in peers.values() and len(found.get(0x0C, b"")) == 4:
                number, = struct.unpack("!H", found[0x0C][:2])
                channels[number], numbers[peer] = peer, number
                reply(message(kind | 0x100, transaction, key=key))
            else:
                refuse(403)
    except OSError:
        pass  # the cable was pulled
    finally:
        stream.close()
        if relay:
            try:
                relay.shutdown(socket.SHUT_RDWR)  # wakes the other thread
            except OSError:
                pass
            relay.close()
