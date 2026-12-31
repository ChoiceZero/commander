//! What the operating system does for the server: files, other programs, addresses, the certificate, starting at login.
use ring::rand::{SecureRandom, SystemRandom};
use rustls::pki_types::pem::PemObject;
use rustls::pki_types::{CertificateDer, PrivateKeyDer};
use serde_json::Value;
use std::collections::VecDeque;
use std::io::{self, Read, Write};
use std::net::{IpAddr, Ipv4Addr, UdpSocket};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex, MutexGuard, OnceLock, PoisonError};
use std::time::{Duration, Instant};

pub const LINUX: bool = cfg!(target_os = "linux");
pub const MAC: bool = cfg!(target_os = "macos");
pub const WINDOWS: bool = cfg!(windows);

/// A thread that panicked must not take the others along.
pub fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

// ---------- folders and output ----------

/// Where the pages are: what server.py says, else the nearest folder above this program that has them.
pub fn root() -> &'static Path {
    static ROOT: OnceLock<PathBuf> = OnceLock::new();
    ROOT.get_or_init(|| {
        let program = std::env::current_exe().unwrap_or_default();
        let above = || program.ancestors().skip(1).find(|folder| folder.join("app.json").exists()).map(Path::to_path_buf);
        std::env::var_os("COMMANDER_ROOT").map(PathBuf::from).or_else(above).unwrap_or_default()
    })
}

pub fn home() -> PathBuf {
    std::env::var_os(if WINDOWS { "USERPROFILE" } else { "HOME" }).unwrap_or_default().into()
}

pub fn data() -> PathBuf {
    home().join(".commander")
}

/// What was printed since the start, for the host app. None: not kept yet.
pub static OUTPUT: Mutex<Option<VecDeque<String>>> = Mutex::new(None);

pub fn say(text: &str) {
    if let Some(kept) = lock(&OUTPUT).as_mut() {
        kept.push_back(format!("{text}\n"));
        if kept.len() > 100 {
            kept.pop_front();
        }
    }
    let _ = writeln!(io::stdout(), "{text}"); // whoever reads it may be gone
}

/// Say why this cannot go on, and end.
pub fn fail(reason: &str) -> ! {
    eprintln!("{reason}");
    std::process::exit(1);
}

/// Write a file only this user can read, without ever leaving it half written.
pub fn private_write(path: &Path, text: &str) -> io::Result<()> {
    private_folder(path.parent().unwrap_or(Path::new(".")))?;
    let mut temp = path.as_os_str().to_owned();
    temp.push(format!(".{}.tmp", hex(&random::<4>()))); // the control window may write the same file now
    let mut options = std::fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
    let mut file = options.open(&temp)?;
    let saved = file.write_all(text.as_bytes());
    drop(file);
    let saved = saved.and_then(|()| std::fs::rename(&temp, path));
    if saved.is_err() {
        let _ = std::fs::remove_file(&temp);
    }
    saved
}

pub fn private_folder(path: &Path) -> io::Result<()> {
    let mut builder = std::fs::DirBuilder::new();
    builder.recursive(true);
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(path)
}

/// The switches that the control window (host.py) has too.
pub fn host_settings() -> Value {
    let text = std::fs::read_to_string(data().join("host.json")).unwrap_or_default();
    serde_json::from_str(&text).ok().filter(Value::is_object).unwrap_or_else(|| Value::Object(Default::default()))
}

pub fn save_host_setting(name: &str, on: bool) -> io::Result<()> {
    let mut settings = host_settings();
    settings[name] = on.into();
    private_write(&data().join("host.json"), &settings.to_string())
}

// ---------- bytes ----------

pub fn random<const N: usize>() -> [u8; N] {
    let mut bytes = [0; N];
    SystemRandom::new().fill(&mut bytes).expect("the system has no random numbers");
    bytes
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub fn sha256(data: &[u8]) -> String {
    hex(ring::digest::digest(&ring::digest::SHA256, data).as_ref())
}

/// With `url`, the alphabet for addresses and no padding.
pub fn base64(data: &[u8], url: bool) -> String {
    const LETTERS: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut text = String::with_capacity(data.len() * 4 / 3 + 3);
    for part in data.chunks(3) {
        let bits = part.iter().fold(0u32, |bits, &byte| bits << 8 | byte as u32) << (8 * (3 - part.len()));
        for i in 0..4 {
            match LETTERS[(bits >> (18 - 6 * i) & 63) as usize] {
                _ if i > part.len() => text += if url { "" } else { "=" },
                b'+' if url => text.push('-'),
                b'/' if url => text.push('_'),
                letter => text.push(letter as char),
            }
        }
    }
    text
}

pub fn token() -> String {
    base64(&random::<24>(), true)
}

/// Compares without telling through its duration how much was right.
pub fn same(a: &str, b: &str) -> bool {
    a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0, |all, (a, b)| all | (a ^ b)) == 0
}

/// The same number as Python's zlib.crc32, on which each phone's port on a cable depends.
pub fn crc32(data: &[u8]) -> u32 {
    !data.iter().fold(!0, |sum, &byte| {
        (0..8).fold(sum ^ byte as u32, |sum, _| if sum & 1 == 1 { sum >> 1 ^ 0xEDB8_8320 } else { sum >> 1 })
    })
}

// ---------- other programs ----------

pub fn which(name: &str) -> Option<PathBuf> {
    let name = if WINDOWS { format!("{name}.exe") } else { name.to_string() };
    std::env::split_paths(&std::env::var_os("PATH")?).map(|folder| folder.join(&name)).find(|path| {
        #[cfg(unix)]
        let runs = std::os::unix::fs::PermissionsExt::mode(&match path.metadata() { Ok(data) => data.permissions(), _ => return false }) & 0o111 != 0;
        #[cfg(not(unix))]
        let runs = true;
        runs && path.is_file()
    })
}

/// Wait for a program to end, but no longer than this. None: it still runs.
pub fn wait(child: &mut Child, time: Duration) -> Option<bool> {
    let end = Instant::now() + time;
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return Some(status.success()),
            Ok(None) if Instant::now() < end => std::thread::sleep(Duration::from_millis(10)),
            Ok(None) => return None,
            Err(_) => return Some(false),
        }
    }
}

/// Run a program to its end and return what it printed, or an error if it fails or takes longer than this many seconds.
pub fn run(command: &[&str], seconds: u64) -> io::Result<String> {
    let mut child = Command::new(command[0]).args(&command[1..])
        .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn()?;
    let (mut output, (give, take)) = (child.stdout.take().expect("it is piped"), channel());
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let _ = output.read_to_end(&mut bytes);
        let _ = give.send(bytes);
    });
    let text = take.recv_timeout(Duration::from_secs(seconds));
    match (text, wait(&mut child, Duration::from_secs(1))) {
        (Ok(text), Some(true)) => Ok(String::from_utf8_lossy(&text).into_owned()),
        (_, Some(_)) => Err(io::Error::other(format!("{} failed", command[0]))),
        (_, None) => {
            let _ = child.kill();
            let _ = child.wait();
            Err(io::Error::other(format!("{} took too long", command[0])))
        }
    }
}

/// Start a program and leave it alone.
pub fn launch(command: &mut Command) -> io::Result<()> {
    let mut child = command.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn()?;
    std::thread::spawn(move || child.wait()); // so that nothing is left of it when it ends
    Ok(())
}

/// How to run server.py, host.py or guest.py. server.py, which starts this, says what the app or the Python is.
pub fn command(role: &str) -> Vec<String> {
    if let Ok(app) = std::env::var("COMMANDER_APP") {
        return vec![app, role.into()];
    }
    let python = std::env::var("COMMANDER_PYTHON").unwrap_or(if WINDOWS { "python" } else { "python3" }.into());
    vec![python, root().join(format!("{role}.py")).to_string_lossy().into_owned()]
}

/// A Chromium browser that can open a page as a standalone app window.
fn find_browser() -> Option<PathBuf> {
    let names = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
                 "microsoft-edge-stable", "chrome", "msedge"];
    let mut places = Vec::new();
    if MAC { // it keeps them off the PATH
        for name in ["Google Chrome", "Microsoft Edge", "Chromium"] {
            for base in [PathBuf::from("/Applications"), home().join("Applications")] {
                places.push(base.join(format!("{name}.app/Contents/MacOS/{name}")));
            }
        }
    }
    if WINDOWS {
        for base in ["PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"].iter().filter_map(std::env::var_os) {
            for tail in ["Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"] {
                places.push(Path::new(&base).join(tail));
            }
        }
    }
    names.iter().find_map(|name| which(name)).or_else(|| places.into_iter().find(|path| path.exists()))
}

/// Open the host app. The URL holds a secret, so pass it through a private file,
/// not the command line that other users can read.
pub fn open_app(url: &str) -> bool {
    let Some(browser) = find_browser() else { return false };
    let redirect = data().join("open.html");
    if private_write(&redirect, &format!("<meta http-equiv=\"refresh\" content=\"0;url={url}\">")).is_err() {
        return false;
    }
    // The field trial marks the video "show at once" (playout delay 0), so guests do not smooth it: about 10 ms less.
    // A browser that already runs ignores such options, hence a profile of its own.
    launch(Command::new(browser).arg(format!("--app={}", file_address(&redirect)))
        .arg(format!("--user-data-dir={}", data().join("host-profile").display()))
        .args(["--no-first-run", "--force-fieldtrials=WebRTC-ForceSendPlayoutDelay/min_ms:0,max_ms:0/"])).is_ok()
}

fn file_address(path: &Path) -> String {
    let path = path.to_string_lossy().replace('\\', "/");
    let mut address = String::from(if path.starts_with('/') { "file://" } else { "file:///" });
    for byte in path.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'/' | b':' | b'.' | b'-' | b'_' | b'~' => address.push(byte as char),
            _ => address += &format!("%{byte:02X}"),
        }
    }
    address
}

/// Extend, duplicate, arrangement, primary display and the Wi-Fi hotspot are the operating system's settings.
pub fn open_settings(display: bool) -> bool {
    if WINDOWS {
        return open_file(if display { "ms-settings:display" } else { "ms-settings:network-mobilehotspot" });
    }
    let choices: &[[&str; 2]] = match (MAC, display) {
        (true, true) => &[["open", "x-apple.systempreferences:com.apple.Displays-Settings.extension"]],
        (true, false) => &[["open", "x-apple.systempreferences:com.apple.Sharing-Settings.extension"]],
        (false, true) => &[["kcmshell6", "kcm_kscreen"], ["gnome-control-center", "display"]],
        (false, false) => &[["kcmshell6", "kcm_networkmanagement"], ["gnome-control-center", "wifi"]],
    };
    choices.iter().filter(|c| which(c[0]).is_some()).any(|c| launch(Command::new(c[0]).arg(c[1])).is_ok())
}

/// Windows: open a file or an address as a double click would.
#[cfg(windows)]
pub fn open_file(what: &str) -> bool {
    use windows_sys::Win32::UI::{Shell::ShellExecuteW, WindowsAndMessaging::SW_SHOWNORMAL};
    let wide: Vec<u16> = what.encode_utf16().chain([0]).collect();
    let none = std::ptr::null();
    // SAFETY: `wide` ends with a zero and outlives the call. Null stands for "none" in the others.
    let result = unsafe { ShellExecuteW(std::ptr::null_mut(), none, wide.as_ptr(), none, none, SW_SHOWNORMAL) };
    result as usize > 32 // that is how it says that it worked
}
#[cfg(not(windows))]
pub fn open_file(_what: &str) -> bool {
    false
}

/// Linux: browsers hide "monitor" devices, so expose what the speakers play as a microphone.
pub fn start_audio_source() -> Option<String> {
    // One left over from a server that was killed is reused, then removed on exit.
    let loaded = run(&["pactl", "list", "short", "modules"], 5).ok()?;
    if let Some(line) = loaded.lines().find(|line| line.contains("source_name=commander_audio")) {
        return line.split_whitespace().next().map(String::from);
    }
    let sink = run(&["pactl", "get-default-sink"], 5).ok()?;
    let master = format!("master={}.monitor", sink.trim());
    let module = run(&["pactl", "load-module", "module-remap-source", &master, "source_name=commander_audio",
                       "source_properties=device.description=CommanderAudio"], 5).ok()?;
    Some(module.trim().to_string())
}

// ---------- starting at login ----------

/// Run this command when the user logs in, or stop doing so.
pub fn autostart(name: &str, command: &[String], enabled: bool) -> io::Result<PathBuf> {
    let (path, content) = if WINDOWS {
        let folder = PathBuf::from(std::env::var_os("APPDATA").unwrap_or_default());
        let mut command = command.to_vec();
        if std::env::var_os("COMMANDER_APP").is_none() {
            command[0] = Path::new(&command[0]).with_file_name("pythonw.exe").to_string_lossy().into_owned(); // no console window
        }
        let line = command.iter().map(|a| quoted_for_windows(a)).collect::<Vec<_>>().join(" ").replace('%', "%%");
        (folder.join("Microsoft/Windows/Start Menu/Programs/Startup").join(format!("{name}.bat")),
         format!("@chcp 65001 >nul\r\n@start \"\" {line}\r\n")) // UTF-8: the path may have letters like "ñ"
    } else if MAC {
        let escape = |text: &str| text.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;");
        let arguments: String = command.iter().map(|a| format!("<string>{}</string>", escape(a))).collect();
        (home().join("Library/LaunchAgents").join(format!("{name}.plist")),
         format!("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \
                  \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n<plist version=\"1.0\"><dict><key>Label</key>\
                  <string>{name}</string><key>ProgramArguments</key><array>{arguments}</array><key>RunAtLoad</key><true/></dict></plist>\n"))
    } else {
        let folder = std::env::var_os("XDG_CONFIG_HOME").map_or_else(|| home().join(".config"), PathBuf::from);
        let line = command.iter().map(|a| quoted_for_desktop(a)).collect::<Vec<_>>().join(" ");
        (folder.join("autostart").join(format!("{name}.desktop")),
         format!("[Desktop Entry]\nType=Application\nName={name}\nExec={line}\n"))
    };
    if enabled {
        std::fs::create_dir_all(path.parent().expect("it is in a folder"))?;
        std::fs::write(&path, content)?;
    } else if let Err(error) = std::fs::remove_file(&path) && error.kind() != io::ErrorKind::NotFound {
        return Err(error);
    }
    Ok(path)
}

/// Quoted for Exec, then escaped once more because every value in the file is.
fn quoted_for_desktop(argument: &str) -> String {
    let mut text = String::from("\"");
    for letter in argument.chars() {
        match letter {
            '"' | '`' | '$' => text.extend(["\\\\", &letter.to_string()]),
            '\\' => text += "\\\\\\\\",
            '%' => text += "%%",
            _ => text.push(letter),
        }
    }
    text + "\""
}

/// As the C library of the program that starts will read it.
fn quoted_for_windows(argument: &str) -> String {
    if !argument.is_empty() && !argument.contains([' ', '\t', '"']) {
        return argument.into();
    }
    let (mut text, mut slashes) = (String::from("\""), 0);
    for letter in argument.chars() {
        match letter {
            '\\' => slashes += 1,
            '"' => text += &"\\".repeat(slashes + 1), // those before it, doubled, and one for itself
            _ => slashes = 0,
        }
        text.push(letter);
        if letter == '"' {
            slashes = 0;
        }
    }
    text + &"\\".repeat(slashes) + "\""
}

// ---------- the network ----------

pub fn host_name() -> String {
    #[cfg(unix)]
    {
        let mut name = [0u8; 256];
        // SAFETY: the buffer is as long as said, minus one byte that stays zero.
        unsafe { libc::gethostname(name.as_mut_ptr().cast(), name.len() - 1) };
        String::from_utf8_lossy(name.split(|&byte| byte == 0).next().unwrap_or_default()).into_owned()
    }
    #[cfg(windows)]
    {
        use windows_sys::Win32::System::SystemInformation::{ComputerNamePhysicalDnsHostname, GetComputerNameExW};
        let (mut name, mut size) = ([0u16; 256], 256);
        // SAFETY: `size` says how long the buffer is, and then how much was written.
        let good = unsafe { GetComputerNameExW(ComputerNamePhysicalDnsHostname, name.as_mut_ptr(), &mut size) };
        if good == 0 { String::new() } else { String::from_utf16_lossy(&name[..size as usize]) }
    }
}

/// This computer's IPv4 addresses for a name.
pub fn look_up(name: &str) -> Vec<Ipv4Addr> {
    let found = std::net::ToSocketAddrs::to_socket_addrs(&(name, 0)).into_iter().flatten();
    found.filter_map(|address| match address.ip() { IpAddr::V4(ip) => Some(ip), _ => None }).collect()
}

/// The address on the network that leads to others.
pub fn lan_address() -> Ipv4Addr {
    let ask = || -> io::Result<IpAddr> {
        let socket = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0))?;
        socket.connect(("10.255.255.255", 1))?; // sends nothing, only picks the outgoing interface
        Ok(socket.local_addr()?.ip())
    };
    match ask() {
        Ok(IpAddr::V4(ip)) => ip,
        _ => Ipv4Addr::LOCALHOST,
    }
}

/// Every IPv4 address a guest might reach, including USB tethering and Wi-Fi hotspots.
pub fn lan_addresses() -> Vec<Ipv4Addr> {
    #[cfg(windows)]
    let mut found = look_up(&host_name());
    #[cfg(unix)]
    let mut found = {
        let (mut found, mut first) = (Vec::new(), std::ptr::null_mut());
        // SAFETY: the list is only read between getifaddrs and freeifaddrs, and an AF_INET entry is a sockaddr_in.
        unsafe {
            if libc::getifaddrs(&mut first) == 0 {
                let mut next = first;
                while let Some(entry) = next.as_ref() {
                    if entry.ifa_addr.as_ref().is_some_and(|address| address.sa_family as i32 == libc::AF_INET) {
                        let address = entry.ifa_addr.cast::<libc::sockaddr_in>().read_unaligned();
                        found.push(Ipv4Addr::from(u32::from_be(address.sin_addr.s_addr)));
                    }
                    next = entry.ifa_next;
                }
                libc::freeifaddrs(first);
            }
        }
        found
    };
    found.retain(|ip| !ip.is_loopback() && !ip.is_link_local());
    found
}

// ---------- encryption ----------

#[derive(Clone)]
pub struct Tls {
    pub config: Arc<rustls::ServerConfig>,
    pub fingerprint: String,
}

/// The self-signed certificate is made once.
pub fn load_tls(folder: &Path) -> Result<Tls, String> {
    let (certificate, key) = (folder.join("tls.crt"), folder.join("tls.key"));
    if !(certificate.exists() && key.exists()) {
        let openssl = which("openssl")
            .ok_or("--encrypt needs the openssl program (on Windows it comes with Git: add it to PATH).")?;
        private_folder(folder).map_err(|error| error.to_string())?;
        let mut command = Command::new(openssl);
        command.args(["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-subj", "/CN=Commander", "-keyout"])
            .arg(&key).arg("-out").arg(&certificate);
        #[cfg(unix)]
        // SAFETY: umask is all it calls before the program starts, and that is allowed there.
        unsafe {
            std::os::unix::process::CommandExt::pre_exec(&mut command, || { libc::umask(0o077); Ok(()) });
        }
        let output = command.output().map_err(|error| error.to_string())?;
        if !output.status.success() {
            return Err(format!("openssl: {}", String::from_utf8_lossy(&output.stderr)));
        }
    }
    let chain = CertificateDer::pem_file_iter(&certificate).and_then(Iterator::collect::<Result<Vec<_>, _>>);
    let chain = chain.map_err(|error| format!("{}: {error}", certificate.display()))?;
    let fingerprint = sha256(chain.first().ok_or("tls.crt holds no certificate")?).to_uppercase();
    let key = PrivateKeyDer::from_pem_file(&key).map_err(|error| format!("{}: {error}", key.display()))?;
    // shortcut: ring has no post-quantum key exchange, hence "deprecated". Change to aws-lc-rs once that is worth its C build.
    #[allow(deprecated)]
    let provider = rustls::crypto::ring::default_provider();
    let config = rustls::ServerConfig::builder_with_provider(Arc::new(provider))
        .with_safe_default_protocol_versions()
        .and_then(|builder| builder.with_no_client_auth().with_single_cert(chain, key));
    Ok(Tls { config: Arc::new(config.map_err(|error| error.to_string())?), fingerprint })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_failed_save_leaves_nothing_behind() {
        let folder = std::env::temp_dir().join(format!("commander-{}", super::hex(&super::random::<4>())));
        std::fs::create_dir_all(folder.join("taken")).unwrap();
        assert!(super::private_write(&folder.join("taken"), "x").is_err());
        assert_eq!(std::fs::read_dir(&folder).unwrap().count(), 1);
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn bytes_as_text() {
        assert_eq!(["", "f", "fo", "foo"].map(|text| base64(text.as_bytes(), false)), ["", "Zg==", "Zm8=", "Zm9v"]);
        assert_eq!(base64(&[0xFB, 0xFF], true), "-_8");
        assert_eq!(crc32(b"123456789"), 0xCBF4_3926); // the check value of this CRC
        assert!(same("abc", "abc") && !same("abc", "abd") && !same("abc", "ab"));
    }

    #[test]
    fn quoting() {
        // What re.sub in server.py and subprocess.list2cmdline make of the same text.
        assert_eq!(quoted_for_desktop("/a%f $x`\"\\"), r#""/a%%f \\$x\\`\\"\\\\""#);
        assert_eq!(["a", "", "a b", r"C:\a b\", r#"a"b"#, r#"\\" x"#].map(quoted_for_windows),
                   ["a", r#""""#, r#""a b""#, r#""C:\a b\\""#, r#""a\"b""#, r#""\\\\\" x""#]);
        assert_eq!(file_address(Path::new("/a b/ñ.html")), "file:///a%20b/%C3%B1.html");
    }

    #[cfg(unix)]
    #[test]
    fn programs() {
        assert_eq!(run(&["echo", "hello"], 5).unwrap(), "hello\n");
        assert!(run(&["false"], 5).is_err() && run(&["sleep", "9"], 0).is_err() && run(&["/nonexistent"], 5).is_err());
        assert!(which("sh").is_some() && which("no such program").is_none());
    }
}
