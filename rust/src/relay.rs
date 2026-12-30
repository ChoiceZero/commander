//! Carries video through a USB cable: a small TURN server (RFC 8656) over TCP.
//!
//! Browsers send video over UDP, which adb cannot pass on. They do know how to reach a relay over TCP, so the guest
//! talks to this one, and it talks UDP to the host page on this same computer, and to nothing else.
use crate::system::{base64, hex, lock, random};
use ring::hmac;
use std::collections::HashMap;
use std::io::{BufReader, ErrorKind, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, SocketAddrV4, TcpStream, UdpSocket};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const COOKIE: u32 = 0x2112_A442;
const REALM: &str = "commander";
const BINDING: u16 = 1;
const ALLOCATE: u16 = 3;
const REFRESH: u16 = 4;
const PERMISSION: u16 = 8;
const CHANNEL: u16 = 9;
const SEND: u16 = 0x16;
const DATA: u16 = 0x17;

fn attribute(kind: u16, value: &[u8]) -> Vec<u8> {
    let mut data = [kind.to_be_bytes(), (value.len() as u16).to_be_bytes()].concat();
    data.extend(value);
    data.resize(data.len().next_multiple_of(4), 0);
    data
}

fn packed(address: SocketAddrV4) -> Vec<u8> {
    let mut data = vec![0, 1];
    data.extend((address.port() ^ (COOKIE >> 16) as u16).to_be_bytes());
    data.extend((u32::from(*address.ip()) ^ COOKIE).to_be_bytes());
    data
}

/// None for IPv6, which the relay does not have.
fn unpacked(value: &[u8]) -> Option<SocketAddrV4> {
    let [_, 1, p1, p2, a, b, c, d] = *value else { return None };
    let ip = Ipv4Addr::from(u32::from_be_bytes([a, b, c, d]) ^ COOKIE);
    Some(SocketAddrV4::new(ip, u16::from_be_bytes([p1, p2]) ^ (COOKIE >> 16) as u16))
}

fn message(kind: u16, transaction: &[u8], body: &[u8], key: Option<&[u8]>) -> Vec<u8> {
    let mut data = Vec::with_capacity(body.len() + 44);
    data.extend(kind.to_be_bytes());
    data.extend(((body.len() + if key.is_some() { 24 } else { 0 }) as u16).to_be_bytes());
    data.extend(COOKIE.to_be_bytes());
    data.extend(transaction);
    data.extend(body);
    if let Some(key) = key {
        let tag = hmac::sign(&hmac::Key::new(hmac::HMAC_SHA1_FOR_LEGACY_USE_ONLY, key), &data);
        data.extend(attribute(8, tag.as_ref()));
    }
    data
}

/// The attributes, and how many bytes come before the signature.
fn attributes(body: &[u8]) -> (HashMap<u16, &[u8]>, Option<usize>) {
    let (mut found, mut at, mut signed) = (HashMap::new(), 0, None);
    while at + 4 <= body.len() {
        let kind = u16::from_be_bytes([body[at], body[at + 1]]);
        let size = u16::from_be_bytes([body[at + 2], body[at + 3]]) as usize;
        if kind == 8 && signed.is_none() {
            signed = Some(at);
        }
        found.entry(kind).or_insert(&body[at + 4..(at + 4 + size).min(body.len())]);
        at += 4 + size.next_multiple_of(4);
    }
    (found, signed)
}

/// What the standard asks for as the key of a user.
fn secret(user: &str, password: &str) -> [u8; 16] {
    md5::compute(format!("{user}:{REALM}:{password}")).0
}

#[derive(Clone)]
struct Pass {
    key: [u8; 16],
    peers: HashMap<u16, SocketAddrV4>, // port -> address, as the offer has it
}

/// Who may use the relay, and where to: one user name per video connection, for the ports in that offer.
#[derive(Default)]
pub struct Passes(Mutex<HashMap<String, Pass>>);

impl Passes {
    pub fn add(&self, sdp: &str) -> (String, String) {
        let (user, password) = (hex(&random::<8>()), base64(&random::<16>(), true));
        let peers = sdp.lines().filter_map(candidate).map(|peer| (peer.port(), peer)).collect();
        lock(&self.0).insert(user.clone(), Pass { key: secret(&user, &password), peers });
        (user, password)
    }

    pub fn remove(&self, user: &Option<String>) {
        if let Some(user) = user {
            lock(&self.0).remove(user);
        }
    }
}

fn candidate(line: &str) -> Option<SocketAddrV4> {
    let fields: Vec<&str> = line.strip_prefix("a=candidate:")?.split(' ').collect();
    let udp = fields.get(2)?.eq_ignore_ascii_case("udp");
    udp.then_some(SocketAddrV4::new(fields.get(4)?.parse().ok()?, fields.get(5)?.parse().ok()?))
}

/// From the host page to the guest.
fn back(relay: &UdpSocket, done: &AtomicBool, writer: &Mutex<TcpStream>, numbers: &Mutex<HashMap<SocketAddrV4, u16>>,
        peers: &HashMap<u16, SocketAddrV4>, address: Ipv4Addr) {
    let mut data = vec![0; 65535];
    while !done.load(Ordering::Relaxed) {
        let (size, from) = match relay.recv_from(&mut data) {
            Ok((size, SocketAddr::V4(from))) => (size, from),
            Ok(_) => continue,
            // Nothing came for a while, or Windows tells that the page has closed a port.
            Err(e) if matches!(e.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut | ErrorKind::ConnectionReset) => continue,
            Err(_) => return,
        };
        // The host page may answer from another of this computer's addresses, never from another computer.
        let Some(&peer) = peers.get(&from.port()) else { continue };
        if *from.ip() != address && !from.ip().is_loopback() && !peers.values().any(|known| known.ip() == from.ip()) {
            continue;
        }
        let number = lock(numbers).get(&peer).copied();
        let out = match number {
            Some(number) => attribute(number, &data[..size]), // the same form: number, length, data, padding
            None => message(DATA, &random::<12>(), &[attribute(0x12, &packed(peer)), attribute(0x13, &data[..size])].concat(), None),
        };
        if lock(writer).write_all(&out).is_err() {
            return;
        }
    }
}

/// One guest's connection, until it closes. `address` is this computer's, where the host page finds the relay.
pub fn serve(connection: TcpStream, passes: &Passes, address: Ipv4Addr) {
    let done = Arc::new(AtomicBool::new(false));
    let _ = talk(connection, passes, address, &done);
    done.store(true, Ordering::Relaxed); // the other thread notices within a second
}

fn talk(connection: TcpStream, passes: &Passes, address: Ipv4Addr, done: &Arc<AtomicBool>) -> std::io::Result<()> {
    connection.set_nodelay(true)?;
    let SocketAddr::V4(guest) = connection.peer_addr()? else { return Ok(()) };
    let writer = Arc::new(Mutex::new(connection.try_clone()?));
    let reply = |data: Vec<u8>| lock(&writer).write_all(&data);
    let mut stream = BufReader::with_capacity(1 << 16, connection);
    let nonce = hex(&random::<8>());
    let (mut channels, numbers) = (HashMap::<u16, SocketAddrV4>::new(), Arc::new(Mutex::new(HashMap::new())));
    let (mut key, mut peers, mut relay) = (None, HashMap::new(), None::<UdpSocket>);
    let mut body = Vec::new();
    loop {
        let mut head = [0; 4];
        stream.read_exact(&mut head)?;
        let (kind, size) = (u16::from_be_bytes([head[0], head[1]]), u16::from_be_bytes([head[2], head[3]]) as usize);
        if kind >= 0x4000 { // video on a channel
            body.resize(size.next_multiple_of(4), 0);
            stream.read_exact(&mut body)?;
            if let (Some(relay), Some(&peer)) = (&relay, channels.get(&kind)) {
                let _ = relay.send_to(&body[..size], peer);
            }
            continue;
        }
        let mut rest = [0; 16];
        stream.read_exact(&mut rest)?;
        body.resize(size, 0);
        stream.read_exact(&mut body)?;
        let (cookie, transaction) = rest.split_at(4);
        if cookie != COOKIE.to_be_bytes() {
            return Ok(());
        }
        let (found, signed) = attributes(&body);
        let peer = found.get(&0x12).and_then(|value| unpacked(value)).filter(|peer| peers.get(&peer.port()) == Some(peer));
        if kind == SEND {
            if let (Some(relay), Some(peer)) = (&relay, peer) {
                let _ = relay.send_to(found.get(&0x13).unwrap_or(&&[][..]), peer);
            }
            continue;
        }
        if kind == BINDING {
            reply(message(kind | 0x100, transaction, &attribute(0x20, &packed(guest)), None))?;
            continue;
        }
        let refuse = |code: u16, more: &[u8]| {
            let error = attribute(9, &[0, 0, (code / 100) as u8, (code % 100) as u8]);
            reply(message(kind | 0x110, transaction, &[&error, more].concat(), None))
        };
        let user = found.get(&6).and_then(|user| std::str::from_utf8(user).ok());
        let known = user.and_then(|user| lock(&passes.0).get(user).cloned());
        let good = known.filter(|pass| {
            let Some(signed) = signed else { return false };
            let mut text = [kind.to_be_bytes(), (signed as u16 + 24).to_be_bytes()].concat();
            text.extend(&rest);
            text.extend(&body[..signed]);
            key.is_none_or(|key| key == pass.key)
                && hmac::verify(&hmac::Key::new(hmac::HMAC_SHA1_FOR_LEGACY_USE_ONLY, &pass.key), &text, found[&8]).is_ok()
        });
        let Some(pass) = good else {
            refuse(401, &[attribute(0x14, REALM.as_bytes()), attribute(0x15, nonce.as_bytes())].concat())?;
            continue;
        };
        key = Some(pass.key);
        let accept = |body: &[u8]| reply(message(kind | 0x100, transaction, body, Some(&pass.key)));
        let lifetime = attribute(0x0D, &600u32.to_be_bytes());
        match (kind, &relay) {
            (ALLOCATE, None) => {
                peers = pass.peers.clone();
                let socket = UdpSocket::bind((address, 0))?;
                let _ = socket2::SockRef::from(&socket).set_recv_buffer_size(1 << 20); // a key frame comes all at once
                socket.set_read_timeout(Some(Duration::from_secs(1)))?;
                let SocketAddr::V4(entrance) = socket.local_addr()? else { return Ok(()) };
                let (incoming, done, writer, numbers, peers) =
                    (socket.try_clone()?, done.clone(), writer.clone(), numbers.clone(), peers.clone());
                std::thread::spawn(move || back(&incoming, &done, &writer, &numbers, &peers, address));
                relay = Some(socket);
                accept(&[attribute(0x16, &packed(entrance)), attribute(0x20, &packed(guest)), lifetime].concat())?;
            }
            (ALLOCATE, Some(_)) | (_, None) => refuse(437, &[])?,
            (REFRESH, _) => {
                accept(&lifetime)?;
                if found.get(&0x0D) == Some(&&[0; 4][..]) {
                    return Ok(());
                }
            }
            (PERMISSION, _) => accept(&[])?, // the addresses are checked again for every packet
            (CHANNEL, _) => match (peer, found.get(&0x0C)) {
                (Some(peer), Some(&[a, b, _, _])) => {
                    let number = u16::from_be_bytes([*a, *b]);
                    channels.insert(number, peer);
                    lock(&numbers).insert(peer, number);
                    accept(&[])?;
                }
                _ => refuse(403, &[])?,
            },
            _ => refuse(403, &[])?,
        }
    }
}
