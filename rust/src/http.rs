//! One port for everything: TLS, plain HTTP, the host app's WebSockets and the video of phones on a cable.
use crate::input::{self, INPUT};
use crate::server::Server;
use crate::system::{self, LINUX, OUTPUT, WINDOWS, base64, lock, root, same, say};
use crate::{monitors, pages, qr, relay};
use serde_json::{Value, json};
use std::io::{self, BufRead, BufReader, ErrorKind, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::time::{Duration, Instant};

const MAX_HEAD: u64 = 64 * 1024;
const MAX_BODY: usize = 256 * 1024;
const JSON: &str = "application/json";
const HTML: &str = "text/html; charset=utf-8";

enum Stream {
    Plain(TcpStream),
    Tls(Box<rustls::StreamOwned<rustls::ServerConnection, TcpStream>>),
}

impl Read for Stream {
    fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
        match self {
            Self::Plain(stream) => stream.read(data),
            Self::Tls(stream) => stream.read(data),
        }
    }
}

impl Write for Stream {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        match self {
            Self::Plain(stream) => stream.write(data),
            Self::Tls(stream) => stream.write(data),
        }
    }

    fn flush(&mut self) -> io::Result<()> {
        match self {
            Self::Plain(stream) => stream.flush(),
            Self::Tls(stream) => stream.flush(),
        }
    }
}

/// Everything about one connection.
struct Connection {
    server: Arc<Server>,
    stream: BufReader<Stream>,
    client: Ipv4Addr,
    here: Ipv4Addr,
    secure: bool,
    last: bool, // close after this request
}

struct Request {
    method: String,
    path: String, // with what follows the "?"
    headers: Vec<(String, String)>,
}

impl Request {
    fn header(&self, name: &str) -> &str {
        self.headers.iter().find(|header| header.0.eq_ignore_ascii_case(name)).map_or("", |header| &header.1)
    }

    /// The path and the query apart.
    fn parts(&self) -> (&str, &str) {
        self.path.split_once('?').unwrap_or((&self.path, ""))
    }

    /// A value from the query. All that are used here consist of letters, digits, "-", "_" and ".".
    fn query(&self, name: &str) -> &str {
        self.parts().1.split('&').find_map(|part| part.strip_prefix(name)?.strip_prefix('=')).unwrap_or("")
    }
}

/// Runs in the connection's own thread, until it closes.
pub fn serve(server: Arc<Server>, stream: TcpStream) -> io::Result<()> {
    let (SocketAddr::V4(client), SocketAddr::V4(here)) = (stream.peer_addr()?, stream.local_addr()?) else { return Ok(()) };
    let (client, here) = (*client.ip(), *here.ip());
    let (on, tls, cable) = {
        let state = lock(&server.state);
        (state.on, state.tls.clone(), state.cable.clone())
    };
    if !on && !client.is_loopback() {
        return Ok(());
    }
    stream.set_read_timeout(Some(Duration::from_secs(60)))?;
    stream.set_write_timeout(Some(Duration::from_secs(60)))?;
    stream.set_nodelay(true)?; // replies are small and latency matters more than packet count
    let mut first = [0];
    if stream.peek(&mut first)? == 0 {
        return Ok(());
    }
    let (stream, secure) = match (first[0], tls) {
        (0, _) => { // neither TLS nor HTTP starts like this, the relay's protocol does
            if cable.is_on() && client.is_loopback() {
                stream.set_read_timeout(None)?;
                relay::serve(stream, &server.passes, system::lan_address());
            }
            return Ok(());
        }
        (0x16, Some(tls)) => {
            let session = rustls::ServerConnection::new(tls.config).map_err(io::Error::other)?;
            (Stream::Tls(Box::new(rustls::StreamOwned::new(session, stream))), true)
        }
        _ => (Stream::Plain(stream), false),
    };
    let mut connection = Connection { server, stream: BufReader::new(stream), client, here, secure, last: false };
    while !connection.last {
        let Some(request) = connection.request()? else { break };
        connection.answer(&request)?;
    }
    if let Stream::Tls(stream) = connection.stream.get_mut() {
        stream.conn.send_close_notify();
        let _ = stream.flush();
    }
    Ok(())
}

impl Connection {
    /// The next request's head. None at the end.
    fn request(&mut self) -> io::Result<Option<Request>> {
        let mut head = (&mut self.stream).take(MAX_HEAD);
        let mut next = || -> io::Result<String> {
            let mut line = Vec::new();
            head.read_until(b'\n', &mut line)?;
            if line.pop() != Some(b'\n') {
                return Err(ErrorKind::UnexpectedEof.into()); // it left, or sends too much
            }
            if line.last() == Some(&b'\r') {
                line.pop();
            }
            String::from_utf8(line).map_err(|_| ErrorKind::InvalidData.into())
        };
        let first = match next() {
            Err(error) if error.kind() == ErrorKind::UnexpectedEof => return Ok(None),
            line => line?,
        };
        let mut headers = Vec::new();
        loop {
            let line = next()?;
            if line.is_empty() {
                break;
            }
            let (name, value) = line.split_once(':').ok_or(ErrorKind::InvalidData)?;
            headers.push((name.to_string(), value.trim().to_string()));
        }
        let mut words = first.split(' ');
        let (method, path, version) = (words.next(), words.next(), words.next());
        let (Some(method), Some(path), Some(version @ ("HTTP/1.1" | "HTTP/1.0"))) = (method, path, version) else {
            return Err(ErrorKind::InvalidData.into());
        };
        let request = Request { method: method.into(), path: path.into(), headers };
        let wish = request.header("Connection").to_ascii_lowercase();
        self.last = if version == "HTTP/1.0" { wish != "keep-alive" } else { wish.split(',').any(|word| word.trim() == "close") };
        Ok(Some(request))
    }

    /// `more` holds further headers, each with its line end.
    fn send(&mut self, status: u16, more: &str, body: &[u8]) -> io::Result<()> {
        let reason = match status {
            101 => "Switching Protocols", 200 => "OK", 301 => "Moved Permanently", 400 => "Bad Request", 401 => "Unauthorized",
            403 => "Forbidden", 404 => "Not Found", 409 => "Conflict", 429 => "Too Many Requests", 501 => "Not Implemented",
            503 => "Service Unavailable", _ => "Error",
        };
        let close = if self.last && status != 101 { "Connection: close\r\n" } else { "" };
        let mut data = format!("HTTP/1.1 {status} {reason}\r\nServer: Commander\r\n{more}{close}\r\n").into_bytes();
        data.extend(body);
        self.stream.get_mut().write_all(&data)?;
        self.stream.get_mut().flush()
    }

    fn reply(&mut self, status: u16, kind: &str, body: &[u8]) -> io::Result<()> {
        let more = format!("Content-Type: {kind}\r\nContent-Length: {}\r\nCache-Control: no-store\r\nX-Frame-Options: DENY\r\n", body.len());
        self.send(status, &more, body)
    }

    fn page(&mut self, kind: &str, text: io::Result<impl AsRef<[u8]>>) -> io::Result<()> {
        match text {
            Ok(text) => self.reply(200, kind, text.as_ref()),
            Err(error) => {
                say(&format!("Cannot read {}: {error}", root().display()));
                self.reply(500, JSON, b"")
            }
        }
    }

    /// True for this machine's own browser. The Host check stops DNS rebinding.
    fn local(&self, request: &Request) -> bool {
        let port = self.server.settings.port;
        self.client.is_loopback() && [format!("localhost:{port}"), format!("127.0.0.1:{port}")].iter().any(|name| name == request.header("Host"))
    }

    /// The host app shows its key in a header, or in the address where a browser cannot set headers.
    fn is_host(&self, request: &Request, key: &str) -> bool {
        self.local(request) && same(key, &self.server.host_key)
    }

    fn answer(&mut self, request: &Request) -> io::Result<()> {
        // Encryption is on and this request from another device came without it.
        let insecure = !self.secure && !self.local(request) && lock(&self.server.state).tls.is_some();
        match request.method.as_str() {
            "GET" if insecure => {
                let place = format!("Location: https://{}{}\r\nContent-Length: 0\r\n", request.header("Host"), request.path);
                self.send(301, &place, b"")
            }
            "GET" => self.get(request),
            "POST" => {
                let result = self.post(request, insecure)?;
                let (status, result) = result.unwrap_or((400, json!({})));
                self.last |= insecure || status == 400; // it is unclear where the next request starts
                self.reply(status, JSON, result.to_string().as_bytes())
            }
            _ => {
                self.last = true;
                self.reply(501, JSON, b"")
            }
        }
    }

    // ---------- GET ----------

    fn get(&mut self, request: &Request) -> io::Result<()> {
        let server = self.server.clone();
        let file = |name: &str| std::fs::read(root().join(name));
        let host = self.is_host(request, request.query("key"));
        match request.parts().0 {
            "/" => self.page(HTML, file("view.html")),
            "/icon.svg" => self.page("image/svg+xml", file("assets/icon.svg")),
            "/icon.png" => self.page("image/png", file("assets/icon-512.png")), // iOS takes no SVG
            "/theme.css" => self.page("text/css; charset=utf-8", file("theme.css")),
            "/common.js" => self.page("text/javascript; charset=utf-8", pages::script()),
            "/pages" => self.page(HTML, pages::page()), // help, about, settings and the other pages
            // The key in the link keeps other user accounts on this computer out.
            "/host" if host => self.page(HTML, host_page(&server)),
            // The pairing QR code holds the PIN, so it is for the host app only.
            "/qr.svg" if host => {
                let address = request.query("address");
                let known = server.addresses().iter().any(|known| known == address);
                match known.then(|| qr::svg(&server.pairing_link(address))).flatten() {
                    Some(drawing) => self.reply(200, "image/svg+xml", drawing.as_bytes()),
                    None => self.reply(404, JSON, b""),
                }
            }
            "/input" if host => self.input_socket(request),
            "/sender" if host && sender().is_some() => self.sender_socket(request),
            "/devices" if self.is_host(request, request.header("X-Key")) => {
                let result = news(&server, request.query("since"));
                self.reply(200, JSON, result.to_string().as_bytes())
            }
            "/poll" => {
                let key = request.header("X-Key");
                let mut state = lock(&server.state);
                if state.replaced.values().any(|old| old == key) { // between two polls: it has to know, or it would come back
                    drop(state);
                    return self.reply(200, JSON, br#"{"state": "replaced"}"#);
                }
                let mail = state.sessions.iter_mut().find(|session| session.key == key).map(|session| {
                    session.seen = Instant::now();
                    session.mail.clone()
                });
                drop(state);
                let Some(mail) = mail else { return self.reply(403, JSON, b"") };
                let message = mail.take(Duration::from_secs(20)).unwrap_or(json!({}));
                self.reply(200, JSON, message.to_string().as_bytes())
            }
            _ => self.reply(404, JSON, b""),
        }
    }

    // ---------- WebSockets, for the host page only ----------

    /// Turn this request into a WebSocket. Only without TLS, as the host page always comes from http://localhost.
    fn open_socket(&mut self, request: &Request) -> io::Result<Option<TcpStream>> {
        let Stream::Plain(stream) = self.stream.get_ref() else {
            self.reply(404, JSON, b"")?;
            return Ok(None);
        };
        let writer = stream.try_clone()?;
        writer.set_read_timeout(None)?;
        let magic = format!("{}258EAFA5-E914-47DA-95CA-C5AB0DC85B11", request.header("Sec-WebSocket-Key"));
        let proof = base64(ring::digest::digest(&ring::digest::SHA1_FOR_LEGACY_USE_ONLY, magic.as_bytes()).as_ref(), false);
        self.last = true;
        self.send(101, &format!("Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {proof}\r\n"), b"")?;
        Ok(Some(writer))
    }

    /// The next text that comes in over the WebSocket. None when it closes, however it does.
    fn message(&mut self) -> Option<Vec<u8>> {
        loop {
            let mut head = [0; 2];
            self.stream.read_exact(&mut head).ok()?;
            let mut length = (head[1] & 0x7F) as usize;
            if length == 126 {
                let mut size = [0; 2];
                self.stream.read_exact(&mut size).ok()?;
                length = u16::from_be_bytes(size) as usize;
            }
            // Stop on close, and on frames a browser never sends here: unmasked or over 64 KiB.
            if head[0] & 0x0F == 8 || head[1] & 0x7F == 127 || head[1] & 0x80 == 0 {
                return None;
            }
            let (mut mask, mut data) = ([0; 4], vec![0; length]);
            self.stream.read_exact(&mut mask).ok()?;
            self.stream.read_exact(&mut data).ok()?;
            if head[0] & 0x0F == 1 {
                data.iter_mut().zip(mask.iter().cycle()).for_each(|(byte, mask)| *byte ^= mask);
                return Some(data);
            }
        }
    }

    /// The host app streams input events over one WebSocket: no per-event request.
    fn input_socket(&mut self, request: &Request) -> io::Result<()> {
        if self.open_socket(request)?.is_none() {
            return Ok(());
        }
        let mut held = Vec::new();
        while let Some(message) = self.message() {
            let keyboard = lock(&self.server.state).tls.is_some();
            let Ok(event) = serde_json::from_slice::<Value>(&message) else { continue };
            if let Some(input) = lock(&INPUT).as_mut() { // it may come later, once the user allows it
                input.apply(&event, keyboard, &mut held); // one bad event must not cut off the rest
            }
        }
        if let Some(input) = lock(&INPUT).as_mut() {
            input.release(&mut held);
        }
        Ok(())
    }

    /// Connects the host page to sender.py, line by line, for as long as the page is open.
    fn sender_socket(&mut self, request: &Request) -> io::Result<()> {
        let (Some(command), Some(mut writer)) = (sender(), self.open_socket(request)?) else { return Ok(()) };
        let mut sender = Command::new(&command[0]).args(&command[1..]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
        let (mut give, take) = (sender.stdin.take().expect("it is piped"), sender.stdout.take().expect("it is piped"));
        let back = std::thread::spawn(move || -> io::Result<()> {
            for line in BufReader::new(take).split(b'\n') {
                let line = line?;
                let line = line.trim_ascii();
                let mut data = vec![0x81];
                match line.len() {
                    size @ 0..126 => data.push(size as u8),
                    size @ 126..65536 => {
                        data.push(126);
                        data.extend((size as u16).to_be_bytes());
                    }
                    size => {
                        data.push(127);
                        data.extend((size as u64).to_be_bytes());
                    }
                }
                data.extend(line);
                writer.write_all(&data)?;
            }
            writer.write_all(b"\x88\x00") // it ended: close
        });
        while let Some(mut message) = self.message() {
            message.push(b'\n');
            if give.write_all(&message).is_err() {
                break; // it ended
            }
        }
        drop(give); // it says goodbye to the guests and ends
        if system::wait(&mut sender, Duration::from_secs(3)).is_none() {
            let _ = sender.kill();
            let _ = sender.wait();
        }
        let _ = back.join(); // an error only means that the page is gone
        Ok(())
    }

    // ---------- POST ----------

    /// The status and the body of the answer. None: the request makes no sense.
    fn post(&mut self, request: &Request, insecure: bool) -> io::Result<Option<(u16, Value)>> {
        let length = request.header("Content-Length").parse().unwrap_or(0);
        if length == 0 || length > MAX_BODY {
            return Ok(None);
        }
        let mut body = vec![0; length];
        self.stream.read_exact(&mut body)?;
        let Ok(data @ Value::Object(_)) = serde_json::from_slice(&body) else { return Ok(None) };
        if insecure { // only now: closing with something unread resets the connection, and the answer can get lost
            return Ok(Some((403, json!({}))));
        }
        let (server, key) = (self.server.clone(), request.header("X-Key"));
        let host = self.is_host(request, key);
        Ok(match request.path.as_str() {
            "/admin" if host => admin(&server, &data),
            "/join" => {
                let through = request.header("Host").rsplit(':').next().and_then(|port| port.parse().ok());
                server.answer(|state| Some(server.join(state, &data, self.client, self.here, through)))
            }
            "/guest" | "/answer" => server.answer(|state| {
                let Some(session) = state.sessions.iter_mut().find(|session| session.key == key) else { return Some((403, json!({}))) };
                session.seen = Instant::now();
                if request.path == "/answer" {
                    let sdp = without_names(data["sdp"].as_str()?, session.client_ip);
                    session.answer = json!({"sdp": sdp, "offer": data.get("offer")?});
                    return Some((200, json!({})));
                }
                let (id, pending, action) = (session.id.clone(), session.state == "pending", data["action"].as_str()?);
                match (action, state.paired(&id)) {
                    ("leave", _) => server.end(state, key),
                    ("disconnect", _) if pending => server.end(state, key),
                    ("unpair", _) => server.forget(state, &id),
                    ("connect", true) => state.set(&id, "connected", json!({})),
                    ("disconnect", true) => server.disconnect(state, &id),
                    _ => return Some((409, json!({}))),
                }
                Some((200, json!({})))
            }),
            "/offer" if host => offer(&server, &data),
            "/control" if host => data["action"].as_str().zip(data["id"].as_str()).and_then(|(action, id)| {
                server.answer(|state| Some((if server.control(state, action, id) { 200 } else { 409 }, json!({}))))
            }),
            _ => Some((403, json!({}))),
        })
    }
}

/// The host page's offer goes to one guest. Nothing in it is news for the host app itself.
fn offer(server: &Server, data: &Value) -> Option<(u16, Value)> {
    let (to, sdp, number) = (data["to"].as_str()?, data["sdp"].as_str()?, data.get("offer")?);
    let mut state = lock(&server.state);
    if let Some(session) = state.session(to).filter(|session| session.state == "connected") {
        let sdp = without_names(sdp, session.server_ip);
        let mut message = json!({"sdp": sdp, "offer": number});
        if let Some(port) = session.phone_port {
            server.passes.remove(&session.pass);
            let (user, password) = server.passes.add(&sdp);
            message["relay"] = json!({"urls": format!("turn:127.0.0.1:{port}?transport=tcp"), "username": user, "credential": password});
            session.pass = Some(user);
        }
        session.mail.put(message);
    }
    Some((200, json!({})))
}

/// The SDP with this address in place of the *.local names of its candidates.
fn without_names(sdp: &str, ip: Ipv4Addr) -> String {
    sdp.split_inclusive('\n').map(|line| {
        let mut words: Vec<&str> = line.split(' ').collect();
        let ip = ip.to_string();
        if line.starts_with("a=candidate:") && words.get(4).is_some_and(|word| word.ends_with(".local")) {
            words[4] = &ip;
        }
        words.join(" ")
    }).collect()
}

/// Films and compresses the screen in place of the browser. Only the Wayland desktops have a dialog to pick a screen.
fn sender() -> Option<[String; 3]> {
    let there = LINUX && std::env::var_os("WAYLAND_DISPLAY").is_some_and(|name| !name.is_empty());
    let text = |path: std::path::PathBuf| path.to_string_lossy().into_owned();
    there.then(|| ["/usr/bin/python3".into(), text(root().join("sender.py")), text(system::data().join("encoders"))])
}

fn host_page(server: &Server) -> io::Result<String> {
    let (addresses, on) = (server.addresses(), lock(&INPUT).is_some());
    let state = lock(&server.state);
    let config = json!({
        "key": server.host_key, "input": if on { "input.on" } else if LINUX { "input.uinput" } else { "input.unsupported" },
        "fingerprint": state.tls.as_ref().map_or("", |tls| &tls.fingerprint), "paired": !state.devices.is_empty(),
        "window": server.settings.managed, "addresses": addresses, "port": server.settings.port, "linux": LINUX, "windows": WINDOWS,
        "sender": sender().is_some(), "allow": LINUX && !on && system::which("pkexec").is_some(),
    });
    Ok(pages::read("host.html")?.replace("__CONFIG__", &config.to_string()))
}

/// What the host app shows, as soon as it is not `since` any more.
fn news(server: &Server, since: &str) -> Value {
    let state = lock(&server.state);
    let result = server.changed.wait_timeout_while(state, Duration::from_secs(10), |state| state.version.to_string() == since);
    let mut state = result.unwrap_or_else(std::sync::PoisonError::into_inner).0;
    let devices = server.listing(&mut state);
    let output: String = lock(&OUTPUT).iter().flatten().map(String::as_str).collect();
    let saved = system::host_settings(); // the control window may have changed it
    let mut result = json!({
        "version": state.version, "pin": state.pin, "stopping": state.stopping, "open": state.open, "cable": state.cable.state(),
        "devices": devices, "running": state.on, "output": output,
        "encrypt": saved["encrypt"].as_bool().unwrap_or(state.tls.is_some()), "boot": saved["boot"].as_bool().unwrap_or(false),
    });
    drop(state);
    result["addresses"] = server.addresses().into(); // networks come and go: Wi-Fi, USB tethering
    result["virtual"] = monitors::kind().into(); // so may the driver for it
    result
}

/// Host app actions that are not about one connection. Outside the lock, as they run other programs.
fn admin(server: &Arc<Server>, data: &Value) -> Option<(u16, Value)> {
    let refuse = |code: &str| Some((409, json!({"code": code})));
    let on = || data["on"].as_bool();
    match data["action"].as_str()? {
        "newpin" => server.new_pin(),
        "open" => {
            let open = on()?;
            server.change(|state| state.open = open);
        }
        "arrange" => if !monitors::arrange(data["mode"].as_str()?) {
            return refuse("err.settings");
        },
        "quit" => drop(lock(&server.quit).send(())),
        "stop" => {
            let _power = lock(&server.power);
            let running = lock(&server.state).on;
            if running {
                server.turn_off();
            }
        }
        "start" => {
            let _power = lock(&server.power);
            let (running, encrypted) = { let state = lock(&server.state); (state.on, state.tls.is_some()) };
            if !running {
                let encrypt = system::host_settings()["encrypt"].as_bool().unwrap_or(encrypted);
                let tls = encrypt.then(|| system::load_tls(&system::data())).transpose();
                if let Err(error) = tls.and_then(|tls| server.turn_on(tls)) {
                    say(&format!("Could not start: {error}"));
                    return refuse("host.failed");
                }
            }
        }
        "encrypt" => if let Err(error) = system::save_host_setting("encrypt", on()?) { // from the next start on
            say(&format!("Could not save the setting: {error}"));
            return refuse("host.failed");
        },
        "boot" => {
            let on = on()?;
            let done = system::autostart("commander-host", &server.settings.login, on);
            if let Err(error) = done.and_then(|_| system::save_host_setting("boot", on)) {
                say(&format!("Could not change what starts at login: {error}"));
                return refuse("host.failed");
            }
        }
        "guest" => {
            let command = system::command("guest");
            if let Err(error) = system::launch(Command::new(&command[0]).args(&command[1..])) {
                say(&format!("Could not start {}: {error}", command[0]));
                return refuse("host.failed");
            }
        }
        "window" if server.settings.managed => {
            let _ = writeln!(io::stdout(), "Show window"); // for host.py, not for the output that the host app shows
        }
        action @ ("settings" | "hotspot") => if !system::open_settings(action == "settings") {
            return refuse("err.settings");
        },
        "encoders" => { // Linux: where the user's own go
            let folder = system::data().join("encoders");
            let made = std::fs::create_dir_all(&folder);
            if made.is_err() || system::which("xdg-open").is_none() || system::launch(Command::new("xdg-open").arg(folder)).is_err() {
                return refuse("err.folder");
            }
        }
        "cable" => {
            let on = on()?;
            let (cable, running) = { let state = lock(&server.state); (state.cable.clone(), state.on) };
            cable.turn(on && running);
        }
        "input" => if !input::allow() { // Linux: asks for the administrator's password
            return refuse("err.input");
        },
        "driver" => if let Err(error) = monitors::install_driver(&system::data()) {
            say(&format!("Could not set up the driver: {error}"));
            return refuse("err.driver");
        },
        "monitor" => {
            if monitors::kind() == "krfb" {
                return refuse("err.krfb");
            }
            let _power = lock(&server.power);
            if !lock(&server.state).on || !server.add_monitor(data["size"].as_str()?, data["for"].as_str()) {
                return refuse("err.monitor");
            }
        }
        "unmonitor" => {
            let _power = lock(&server.power);
            server.remove_monitors(Some(data["for"].as_str()?));
        }
        "touchscreen" => if !input::own_screen(data["screen"].as_str()?, on()?) { // KDE: one that only touches this monitor
            return refuse("err.input");
        },
        "audio" => {
            let _power = lock(&server.power);
            let up = { let state = lock(&server.state); state.on && !state.stopping };
            let mut audio = lock(&server.audio);
            if up { // otherwise nobody would remove it
                *audio = audio.take().or_else(system::start_audio_source);
            }
            if audio.is_none() {
                return refuse("err.audio");
            }
        }
        _ => return None,
    }
    Some((200, json!({})))
}

#[cfg(test)]
mod tests {
    #[test]
    fn names_become_addresses() {
        let sdp = "v=0\r\na=candidate:1 1 udp 2113937151 1234-abcd.local 5000 typ host\r\na=candidate:2 1 udp 1 10.0.0.9 5001 typ host\r\n";
        assert_eq!(super::without_names(sdp, [192, 0, 2, 1].into()), sdp.replace("1234-abcd.local", "192.0.2.1"));
    }
}
