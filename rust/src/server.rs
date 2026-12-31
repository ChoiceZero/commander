//! Who is here, who is paired and what they are doing. http.rs carries the requests.
//!
//! A session is one open guest page. Its state is one of:
//!   pending       typed the right PIN, waits for Accept or Reject on the host
//!   connected     the host page streams to it
//!   disconnected  paired and online, but not streaming
//!   rejected / forgotten   final; the guest has been told
use crate::cable::Cable;
use crate::monitors;
use crate::relay::Passes;
use crate::system::{self, OUTPUT, Tls, lock, private_write, random, say, sha256};
use serde_json::{Value, json};
use std::collections::{HashMap, VecDeque};
use std::net::{IpAddr, Ipv4Addr};
use std::path::{Path, PathBuf};
use std::sync::mpsc::Sender;
use std::sync::{Arc, Condvar, Mutex};
use std::time::{Duration, Instant};

pub struct Device {
    pub id: String,
    pub name: String,
    pub token: String, // its digest
    pub once: bool,    // not saved, ends with its session
}

/// What the guest's long poll delivers.
#[derive(Default)]
pub struct Mail(Mutex<VecDeque<Value>>, Condvar);

impl Mail {
    pub fn put(&self, message: Value) {
        lock(&self.0).push_back(message);
        self.1.notify_one();
    }

    pub fn take(&self, time: Duration) -> Option<Value> {
        let result = self.1.wait_timeout_while(lock(&self.0), time, |mail| mail.is_empty());
        result.unwrap_or_else(std::sync::PoisonError::into_inner).0.pop_front()
    }
}

pub struct Session {
    pub key: String,
    pub id: String,
    pub name: String,
    pub state: &'static str,
    pub mail: Arc<Mail>,
    pub seen: Instant,
    pub screen: String, // its size, for a monitor of its own
    pub client_ip: Ipv4Addr,
    pub server_ip: Ipv4Addr,
    pub phone_port: Option<u16>, // through a cable
    pub epoch: u64,
    pub answer: Value,
    pub pass: Option<String>, // for the relay
}

pub struct State {
    pub version: u64,
    pub epoch: u64, // a new value makes the host page start a fresh video connection
    pub pin: String,
    pub failures: HashMap<IpAddr, u32>,
    pub open: bool, // false: only devices that are here already may (re)connect
    pub on: bool,   // false: stopped from the host app, which is then the only one that gets an answer
    pub stopping: bool,
    pub tls: Option<Tls>,
    pub cable: Arc<Cable>,
    pub local_name: Option<String>,
    pub sessions: Vec<Session>,
    pub replaced: HashMap<String, String>, // device id -> the key of its session that a newer one replaced
    pub devices: Vec<Device>,
}

pub struct Settings {
    pub port: u16,
    pub close_delay: Option<Duration>, // None: guests are kept for ever
    pub store: PathBuf,
    pub extend: Vec<String>, // sizes of the virtual monitors to have from the start
    pub login: Vec<String>,  // the command that starts this at login
    pub managed: bool,       // the control window started this
}

pub struct Server {
    pub settings: Settings,
    pub host_key: String,
    pub passes: Passes,
    pub state: Mutex<State>,
    pub changed: Condvar,
    pub input_status: String,
    pub monitors: Mutex<Vec<monitors::Entry>>,
    pub power: Mutex<()>, // one start or stop at a time, so that monitors are not added twice
    pub audio: Mutex<Option<String>>, // the sound server's module
    pub quit: Mutex<Sender<()>>,
}

/// A damaged file is set aside: its devices pair again, and the server still starts.
fn read_devices(store: &Path) -> Vec<Device> {
    let text = match std::fs::read(store) {
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Vec::new(),
        result => result.unwrap_or_default(),
    };
    let read = |text: &[u8]| -> Option<Vec<Device>> {
        serde_json::from_slice::<Value>(text).ok()?.as_object()?.iter().map(|(id, device)| Some(Device {
            id: id.clone(), name: device["name"].as_str()?.into(), token: device["token"].as_str()?.into(), once: false,
        })).collect()
    };
    read(&text).unwrap_or_else(|| {
        let aside = store.with_file_name("devices.json.damaged");
        if let Err(error) = std::fs::rename(store, &aside) {
            system::fail(&format!("Cannot read {}: {error}", store.display())); // starting would lose the pairings
        }
        say(&format!("The list of paired devices was damaged and is now {}. Devices must pair again.", aside.display()));
        Vec::new()
    })
}

fn new_pin() -> String {
    // 2^64 is so much more than a million that all are as good as equally likely.
    format!("{:06}", u64::from_ne_bytes(random()) % 1_000_000)
}

impl State {
    pub fn session(&mut self, id: &str) -> Option<&mut Session> {
        self.sessions.iter_mut().find(|session| session.id == id)
    }

    pub fn paired(&self, id: &str) -> bool {
        self.devices.iter().any(|device| device.id == id)
    }

    fn once(&self, id: &str) -> bool {
        self.devices.iter().any(|device| device.id == id && device.once)
    }

    /// Sends `extra` along to the guest. Without such a session, nothing.
    pub fn set(&mut self, id: &str, state: &'static str, mut extra: Value) {
        self.epoch += (state == "connected") as u64;
        let epoch = self.epoch;
        let Some(session) = self.session(id) else { return };
        if state == "connected" {
            session.epoch = epoch;
        }
        session.state = state;
        extra["state"] = state.into();
        session.mail.put(extra);
    }
}

impl Server {
    pub fn new(settings: Settings, input_status: String, tls: Option<Tls>, quit: Sender<()>) -> Arc<Self> {
        let server = Arc::new(Self {
            host_key: system::token(),
            passes: Passes::default(),
            changed: Condvar::new(),
            input_status,
            monitors: Mutex::default(),
            power: Mutex::default(),
            audio: Mutex::default(),
            quit: Mutex::new(quit),
            state: Mutex::new(State {
                version: 0, epoch: 0, pin: new_pin(), failures: HashMap::new(), replaced: HashMap::new(), open: true, on: true, stopping: false,
                tls: None, cable: Cable::new(0, 0, "http", || {}), local_name: None, sessions: Vec::new(),
                devices: read_devices(&settings.store),
            }),
            settings,
        });
        server.secure(tls);
        server
    }

    /// Change something that the host app or a guest waits for.
    pub fn change<T>(&self, work: impl FnOnce(&mut State) -> T) -> T {
        let mut state = lock(&self.state);
        let result = work(&mut state);
        state.version += 1;
        self.changed.notify_all();
        result
    }

    /// The same for a request, which changes nothing if it is refused.
    pub fn answer(&self, work: impl FnOnce(&mut State) -> Option<(u16, Value)>) -> Option<(u16, Value)> {
        let mut state = lock(&self.state);
        let result = work(&mut state);
        if matches!(result, Some((200, _))) {
            state.version += 1;
            self.changed.notify_all();
        }
        result
    }

    fn secure(self: &Arc<Self>, tls: Option<Tls>) {
        // A phone keeps its pairing per address, so each computer gets a port of its own on the phone.
        let name = tls.as_ref().map_or_else(system::host_name, |tls| tls.fingerprint.clone());
        let phone_port = 20000 + (system::crc32(name.as_bytes()) % 40000) as u16;
        let (server, scheme) = (self.clone(), if tls.is_some() { "https" } else { "http" });
        let cable = Cable::new(self.settings.port, phone_port, scheme, move || server.change(|_| ()));
        // Only with encryption: elsewhere another computer may use this name, and the certificate gives it away.
        if tls.is_some() {
            let server = self.clone();
            std::thread::spawn(move || server.find_name());
        }
        let mut state = lock(&self.state);
        (state.tls, state.cable, state.local_name) = (tls, cable, None);
    }

    /// A name like pc.local stays the same on every network, so a guest that used it stays paired on all.
    /// Not every system announces one, and asking can take seconds.
    fn find_name(&self) {
        let name = format!("{}.local", system::host_name().split('.').next().unwrap_or_default().to_lowercase());
        if system::look_up(&name).first().is_some_and(|ip| !ip.is_loopback()) {
            lock(&self.state).local_name = Some(name);
        }
    }

    /// Stop from the host app: for everybody else the server is gone, but the host app can start it again.
    pub fn turn_off(&self) {
        self.change(|state| {
            state.on = false;
            for key in state.sessions.iter().map(|session| session.key.clone()).collect::<Vec<_>>() {
                self.end(state, &key);
            }
        });
        self.clean_up();
    }

    pub fn turn_on(self: &Arc<Self>, tls: Option<Tls>) -> Result<(), String> {
        if let Some(output) = lock(&OUTPUT).as_mut() {
            output.clear();
        }
        self.add_extended()?;
        self.secure(tls);
        self.new_pin();
        self.change(|state| state.on = true);
        self.announce();
        Ok(())
    }

    pub fn add_extended(&self) -> Result<(), String> {
        if self.settings.extend.iter().all(|size| self.add_monitor(size, None)) {
            return Ok(());
        }
        self.clean_up();
        Err("--extend could not add a monitor of that size. On KDE it needs krfb, on Windows a driver. See README.".into())
    }

    pub fn new_pin(&self) {
        self.change(|state| (state.pin, state.failures) = (new_pin(), HashMap::new()));
    }

    pub fn announce(&self) {
        let port = self.settings.port;
        let addresses: Vec<String> = self.addresses().iter().filter(|a| !a.ends_with(".local")).map(|a| format!("{a}:{port}")).collect();
        let state = lock(&self.state);
        say(&format!("Guest address         {}\nPIN                   {}\n{}", addresses.join(", "), state.pin, self.input_status));
        say(&match &state.tls {
            Some(tls) => format!("Encrypted. Certificate fingerprint {}", tls.fingerprint),
            None => "Not encrypted, and guests cannot type. Use --encrypt for both.".into(),
        });
    }

    pub fn add_monitor(&self, size: &str, owner: Option<&str>) -> bool {
        if lock(&self.state).stopping { // nobody would remove it
            return false;
        }
        let mut monitors = lock(&self.monitors);
        let number = monitors.iter().map(|monitor| monitor.0).max().unwrap_or(0) + 1;
        let monitor = monitors::start(size, number);
        let made = monitor.is_some();
        monitors.extend(monitor.map(|monitor| (number, owner.map(str::to_string), monitor)));
        made
    }

    /// Those for this device, or all of them.
    pub fn remove_monitors(&self, owner: Option<&str>) {
        let gone = monitors::leaving(&mut lock(&self.monitors), owner);
        gone.into_iter().for_each(monitors::Monitor::remove);
    }

    /// Give back what this added to the system.
    pub fn clean_up(&self) {
        let cable = lock(&self.state).cable.clone();
        cable.turn(false);
        self.remove_monitors(None);
        if let Some(module) = lock(&self.audio).take() {
            let _ = system::run(&["pactl", "unload-module", &module], 5);
        }
    }

    pub fn save(&self, state: &State) {
        let saved: serde_json::Map<String, Value> = state.devices.iter().filter(|device| !device.once)
            .map(|device| (device.id.clone(), json!({"name": device.name, "token": device.token}))).collect();
        if let Err(error) = private_write(&self.settings.store, &Value::Object(saved).to_string()) {
            say(&format!("Could not save the paired devices: {error}"));
        }
    }

    /// The guest is gone. One that was allowed once has to ask again.
    pub fn end(&self, state: &mut State, key: &str) {
        let Some(at) = state.sessions.iter().position(|session| session.key == key) else { return };
        let session = state.sessions.remove(at);
        session.mail.put(json!({})); // ends its long poll, so the guest notices
        self.passes.remove(&session.pass);
        state.devices.retain(|device| !(device.once && device.id == session.id));
    }

    pub fn disconnect(&self, state: &mut State, id: &str) {
        if state.once(id) {
            self.forget(state, id);
        } else {
            state.set(id, "disconnected", json!({}));
        }
    }

    pub fn forget(&self, state: &mut State, id: &str) {
        if state.paired(id) {
            state.devices.retain(|device| device.id != id);
            self.save(state);
        }
        state.set(id, "forgotten", json!({}));
    }

    /// Where guests can reach this computer, the usual network first.
    pub fn addresses(&self) -> Vec<String> {
        let current = system::lan_address(); // asked again: the network may have changed
        let mut found = system::lan_addresses();
        if found.is_empty() {
            found.push(current);
        }
        found.sort_by_key(|ip| *ip != current);
        found.iter().map(ToString::to_string).chain(lock(&self.state).local_name.clone()).collect()
    }

    /// What the QR code holds. After "#", so the PIN is never sent as part of a request.
    pub fn pairing_link(&self, address: &str) -> String {
        let state = lock(&self.state);
        let (scheme, proof) = match &state.tls {
            Some(tls) => ("https", format!("&fp={}", tls.fingerprint)),
            None => ("http", String::new()),
        };
        format!("{scheme}://{address}:{}/#pin={}{proof}", self.settings.port, state.pin)
    }

    /// What the host app shows: every live guest, then paired devices that are offline.
    pub fn listing(&self, state: &mut State) -> Value {
        if let Some(delay) = self.settings.close_delay {
            let old = state.sessions.iter().filter(|session| session.seen.elapsed() > delay);
            for key in old.map(|session| session.key.clone()).collect::<Vec<_>>() {
                self.end(state, &key);
            }
        }
        let live = state.sessions.iter().filter(|session| !["rejected", "forgotten"].contains(&session.state));
        let mut all: Vec<Value> = live.map(|s| json!({
            "id": s.id, "name": s.name, "screen": s.screen, "ip": s.client_ip.to_string(), "state": s.state, "epoch": s.epoch, "answer": s.answer,
            "paired": state.paired(&s.id), "once": state.once(&s.id),
        })).collect();
        for device in &state.devices {
            if !all.iter().any(|other| other["id"] == device.id) {
                all.push(json!({"id": device.id, "name": device.name, "state": "offline", "paired": true}));
            }
        }
        all.into()
    }

    /// A paired device shows its token. A new one needs the PIN, then the host's Accept.
    /// `through`: the port that the guest asked for. Returns the status and the key of the new session.
    pub fn join(&self, state: &mut State, data: &Value, ip: Ipv4Addr, mut server_ip: Ipv4Addr, through: Option<u16>) -> (u16, Value) {
        let text = |value: &Value| value.as_str().map_or_else(|| value.to_string(), String::from);
        let (id, name, next);
        if let Some(token) = data.get("token") {
            let digest = sha256(text(token).as_bytes());
            let Some(device) = state.devices.iter().find(|device| device.token == digest) else { return (401, json!({})) };
            (id, name) = (device.id.clone(), device.name.clone());
            if !(state.open && state.on) && state.session(&id).is_none() {
                return (503, json!({}));
            }
            next = if data["standby"] == true { "disconnected" } else { "connected" };
        } else {
            if !(state.open && state.on) {
                return (503, json!({}));
            }
            let from: IpAddr = ip.into();
            if state.failures.get(&from).is_some_and(|n| *n >= 5) || state.failures.values().sum::<u32>() >= 50 {
                return (429, json!({}));
            }
            let Some(pin) = data.get("pin") else { return (400, json!({})) };
            if !system::same(&text(pin), &state.pin) {
                *state.failures.entry(from).or_default() += 1;
                return (403, json!({}));
            }
            let given: String = data["name"].as_str().unwrap_or_default().trim().chars().take(40).collect();
            name = if given.is_empty() { "Unnamed device".into() } else { given };
            (id, next) = (system::hex(&random::<8>()), "pending");
        }
        // One session per device: a reloaded guest replaces its old one.
        while let Some(at) = state.sessions.iter().position(|session| session.id == id) {
            let old = state.sessions.remove(at);
            old.mail.put(json!({"state": "replaced"})); // if that is another window, it must not come back by itself
            self.passes.remove(&old.pass);
            state.replaced.insert(old.id, old.key);
        }
        // Browsers hide LAN addresses behind *.local names that often fail to resolve,
        // so remember the real ones and write them back into the SDP.
        let lan = system::lan_address();
        // Through a cable the phone asks for its own port, not for this server's.
        let phone_port = through.filter(|port| ip.is_loopback() && state.cable.is_on() && *port == state.cable.phone_port);
        if server_ip.is_loopback() || phone_port.is_some() { // on a cable, that is where the relay will be
            server_ip = lan;
        }
        let key = system::token();
        state.sessions.push(Session {
            key: key.clone(), id: id.clone(), name, state: next, mail: Arc::default(), seen: Instant::now(),
            client_ip: if ip.is_loopback() { lan } else { ip }, server_ip, phone_port, epoch: 0, answer: Value::Null, pass: None,
            screen: data["screen"].as_str().unwrap_or_default().chars().take(40).collect(),
        });
        state.set(&id, next, json!({}));
        (200, json!({"key": key}))
    }

    /// The host user's buttons. Whether that was possible.
    pub fn control(&self, state: &mut State, action: &str, id: &str) -> bool {
        let session = state.session(id).map(|session| (session.state, session.name.clone()));
        match (action, session) {
            ("forget", _) => self.forget(state, id),
            ("accept" | "once", Some(("pending", name))) => {
                let (token, once) = (system::token(), action == "once");
                state.devices.push(Device { id: id.into(), name, token: sha256(token.as_bytes()), once });
                self.save(state);
                state.set(id, "connected", json!({"token": token, "once": once}));
            }
            ("reject", Some(("pending", _))) => state.set(id, "rejected", json!({})),
            ("connect", Some(("disconnected", _))) => state.set(id, "connected", json!({})),
            ("disconnect", Some(("connected", _))) => self.disconnect(state, id),
            _ => return false,
        }
        true
    }
}
