//! Android phones on a USB cable. adb makes a port of the phone lead here, then opens the guest app on it.
use crate::system::{WINDOWS, home, lock, run, wait, which};
use std::collections::{BTreeMap, BTreeSet};
use std::io;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, TryRecvError, channel};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const APPS: [&str; 2] = ["dev.commander.guest", "dev.commander.guest.modern"];

fn find_adb() -> Option<String> {
    let places = [home().join("Android/Sdk"), home().join("Library/Android/sdk"),
                  PathBuf::from(std::env::var_os("LOCALAPPDATA").unwrap_or_default()).join("Android/Sdk")];
    let name = if WINDOWS { "platform-tools/adb.exe" } else { "platform-tools/adb" };
    let found = which("adb").or_else(|| places.iter().map(|place| place.join(name)).find(|path| path.exists()));
    found.map(|path| path.to_string_lossy().into_owned())
}

/// {serial: state} from `adb devices`, without phones connected over Wi-Fi.
fn phones(listing: &str) -> BTreeMap<String, String> {
    listing.lines().skip(1).filter_map(|line| line.split_once('\t'))
        .filter(|(serial, _)| !serial.contains(':') && !serial.contains("._adb"))
        .map(|(serial, state)| (serial.into(), state.into())).collect()
}

/// Watches for phones while it is on. `state` is a message for the host app, `changed` is called with each new one.
pub struct Cable {
    port: u16,
    pub phone_port: u16,
    pub scheme: &'static str,
    state: Mutex<&'static str>,
    off: Mutex<Option<Sender<()>>>, // the thread ends when this is dropped
    changed: Box<dyn Fn() + Send + Sync>,
}

impl Cable {
    pub fn new(port: u16, phone_port: u16, scheme: &'static str, changed: impl Fn() + Send + Sync + 'static) -> Arc<Self> {
        Arc::new(Self { port, phone_port, scheme, state: Mutex::new(""), off: Mutex::new(None), changed: Box::new(changed) })
    }

    pub fn state(&self) -> &'static str {
        *lock(&self.state)
    }

    pub fn is_on(&self) -> bool {
        lock(&self.off).is_some()
    }

    pub fn turn(self: &Arc<Self>, on: bool) {
        let mut off = lock(&self.off);
        if on && off.is_none() {
            let ((give, take), cable) = (channel(), self.clone());
            *off = Some(give);
            std::thread::spawn(move || cable.watch(take));
        } else if !on && off.take().is_some() {
            drop(off);
            self.say("");
        }
    }

    fn say(&self, state: &'static str) {
        let before = std::mem::replace(&mut *lock(&self.state), state);
        if before != state {
            (self.changed)();
        }
    }

    fn watch(&self, off: Receiver<()>) {
        let (mut adb, mut ready) = (None, BTreeSet::new());
        loop {
            adb = adb.or_else(find_adb);
            // An error: adb is busy or was just stopped. Ask again.
            if let Ok(state) = adb.as_ref().map_or(Ok("usb.noAdb"), |adb| self.look(adb, &mut ready))
                && off.try_recv() != Err(TryRecvError::Disconnected) {
                self.say(state);
            }
            if off.recv_timeout(Duration::from_secs(2)) == Err(RecvTimeoutError::Disconnected) {
                break;
            }
        }
        for serial in ready {
            let _ = run(&[adb.as_deref().unwrap_or("adb"), "-s", &serial, "reverse", "--remove", &format!("tcp:{}", self.phone_port)], 15);
        }
    }

    fn look(&self, adb: &str, ready: &mut BTreeSet<String>) -> io::Result<&'static str> {
        if ready.is_empty() { // it leaves a program running, which would hold on to a pipe
            let mut start = Command::new(adb).arg("start-server")
                .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn()?;
            wait(&mut start, Duration::from_secs(15));
        }
        let found = phones(&run(&[adb, "devices"], 15)?);
        ready.retain(|serial| found.get(serial).is_some_and(|state| state == "device"));
        for (serial, _) in found.iter().filter(|(_, state)| *state == "device") {
            if !ready.contains(serial) && self.connect(adb, serial) {
                ready.insert(serial.clone());
            }
        }
        let unauthorized = found.values().any(|state| state == "unauthorized");
        Ok(if !ready.is_empty() { "usb.on" } else if unauthorized { "usb.allow" } else { "usb.wait" })
    }

    fn connect(&self, adb: &str, serial: &str) -> bool {
        let ask = |arguments: &[&str]| run(&[&[adb, "-s", serial], arguments].concat(), 15);
        if ask(&["reverse", &format!("tcp:{}", self.phone_port), &format!("tcp:{}", self.port)]).is_err() {
            return false;
        }
        let address = format!("127.0.0.1:{}", self.phone_port);
        for app in APPS {
            if ask(&["shell", "pm", "path", app]).is_ok_and(|text| !text.trim().is_empty()) {
                let _ = ask(&["shell", "am", "start", "-n", &format!("{app}/dev.commander.guest.MainActivity"), "--es", "cable", &address]);
                return true;
            }
        }
        let _ = ask(&["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", &format!("{}://{address}/", self.scheme)]);
        true
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn only_phones_on_a_cable() {
        let found = super::phones("List of devices attached\nA1\tdevice\nB2\tunauthorized\n192.168.1.9:5555\tdevice\n\
                                   adb-C._adb-tls-connect._tcp\tdevice\n\n");
        assert_eq!(found.into_iter().collect::<Vec<_>>(),
                   [("A1".to_string(), "device".to_string()), ("B2".to_string(), "unauthorized".to_string())]);
    }
}
