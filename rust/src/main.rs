//! Commander: use any device with a browser as a second screen. The server.
//!
//! server.py starts this in its place, and does the same work itself where this cannot run.
mod cable;
mod http;
mod input;
mod monitors;
mod pages;
mod qr;
mod relay;
mod server;
mod system;

use server::{Server, Settings};
use socket2::{Domain, Socket, Type};
use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddrV4, TcpListener, UdpSocket};
use std::sync::Arc;
use std::sync::mpsc::{Sender, channel};
use std::time::Duration;
use system::{fail, lock, say};

const CLOSE_DELAY: u64 = 35; // seconds a silent guest is kept; guests poll at least every 20
const DISCOVERY_PORT: u16 = 47811;
const HELP: &str = "Commander: use any device with a browser as a second screen.

  --port PORT            default 8080
  --encrypt              HTTPS for guests; also allows them to type on this computer
  --extend WxH           create a virtual monitor, repeat for more
  --close-delay SECONDS  how long to keep a guest that stopped responding (at least 25, or -1 for ever)
  --autostart on|off     start at login with these options, then exit
  --no-app               do not open the host app window
  --python               use the server that is written in Python (only for server.py and host.py)";

struct Options {
    port: u16,
    encrypt: bool,
    extend: Vec<String>,
    close_delay: Option<Duration>,
    autostart: Option<bool>,
    no_app: bool,
    managed: bool, // by host.py, which puts its own options first and reads the output
}

fn options(arguments: &[String]) -> Result<Options, String> {
    let mut options = Options { port: 8080, encrypt: false, extend: Vec::new(), close_delay: Some(Duration::from_secs(CLOSE_DELAY)),
                                autostart: None, no_app: false, managed: false };
    let mut rest = arguments.iter();
    while let Some(argument) = rest.next() {
        let (name, given) = argument.split_once('=').map_or((argument.as_str(), None), |(name, value)| (name, Some(value.to_string())));
        let mut value = || given.clone().or_else(|| rest.next().cloned()).ok_or(format!("{name} needs a value"));
        match name {
            "--port" => options.port = value()?.parse().map_err(|_| "--port needs a number up to 65535")?,
            "--extend" => options.extend.push(value()?),
            "--close-delay" => options.close_delay = match value()?.parse::<i64>() {
                Ok(-1) => None,
                Ok(seconds @ 25..) => Some(Duration::from_secs(seconds as u64)),
                _ => return Err("--close-delay must be at least 25, or -1".into()),
            },
            "--autostart" => options.autostart = Some(match value()?.as_str() {
                "on" => true,
                "off" => false,
                _ => return Err("--autostart must be on or off".into()),
            }),
            "--encrypt" => options.encrypt = true,
            "--no-app" => options.no_app = true,
            "--managed" => options.managed = true,
            _ => return Err(format!("unknown option: {argument}")),
        }
    }
    Ok(options)
}

/// The arguments without --autostart and its value.
fn without_autostart(arguments: &[String]) -> Vec<String> {
    let after = |i: usize| i > 0 && arguments[i - 1] == "--autostart";
    arguments.iter().enumerate().filter(|(i, a)| !a.starts_with("--autostart") && !after(*i)).map(|(_, a)| a.clone()).collect()
}

/// Logout and `kill` clean up too. A handler and not a blocked signal, because the programs started here would inherit that.
#[cfg(unix)]
fn end_on_signal(quit: Sender<()>) {
    use std::{io::Read, os::fd::IntoRawFd, sync::atomic::{AtomicI32, Ordering}};
    static WAKE: AtomicI32 = AtomicI32::new(-1);
    extern "C" fn handle(_signal: i32) {
        // SAFETY: a handler may call write, and the pipe stays open.
        unsafe { libc::write(WAKE.load(Ordering::Relaxed), c"".as_ptr().cast(), 1) };
    }
    let (mut reader, writer) = std::io::pipe().unwrap_or_else(|error| fail(&error.to_string()));
    WAKE.store(writer.into_raw_fd(), Ordering::Relaxed);
    for signal in [libc::SIGTERM, libc::SIGINT] {
        // SAFETY: the handler has the right signature and does only what a handler may.
        unsafe { libc::signal(signal, handle as extern "C" fn(i32) as libc::sighandler_t) };
    }
    std::thread::spawn(move || {
        let _ = reader.read(&mut [0]);
        let _ = quit.send(());
    });
}

#[cfg(windows)]
fn end_on_signal(quit: Sender<()>) {
    use windows_sys::Win32::System::Console::SetConsoleCtrlHandler;
    static QUIT: std::sync::Mutex<Option<Sender<()>>> = std::sync::Mutex::new(None);
    unsafe extern "system" fn handle(_event: u32) -> i32 {
        if let Some(quit) = lock(&QUIT).as_ref() {
            let _ = quit.send(());
        }
        std::thread::sleep(Duration::from_secs(5)); // Windows ends the program when this returns
        1
    }
    *lock(&QUIT) = Some(quit);
    // SAFETY: the handler has the right signature and may run in any thread.
    unsafe { SetConsoleCtrlHandler(Some(handle), 1) };
}

/// Guests broadcast "commander?" to find hosts.
fn answer_discovery(server: &Server, socket: &UdpSocket) {
    let mut data = [0; 64];
    loop {
        match socket.recv_from(&mut data) {
            Ok((size, guest)) if &data[..size] == b"commander?" => {
                let (on, tls) = { let state = lock(&server.state); (state.on, state.tls.is_some()) };
                if on {
                    let answer = serde_json::json!({"commander": 1, "name": system::host_name(), "port": server.settings.port, "tls": tls});
                    let _ = socket.send_to(answer.to_string().as_bytes(), guest);
                }
            }
            Ok(_) => {}
            Err(_) => std::thread::sleep(Duration::from_millis(100)), // such as a guest that is gone already
        }
    }
}

/// Several servers on one computer may listen: a broadcast reaches them all.
fn discovery_socket() -> std::io::Result<UdpSocket> {
    let socket = Socket::new(Domain::IPV4, Type::DGRAM, None)?;
    socket.set_reuse_address(true)?;
    socket.bind(&SocketAddrV4::new(Ipv4Addr::UNSPECIFIED, DISCOVERY_PORT).into())?;
    Ok(socket.into())
}

fn main() {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    match arguments.first().map(String::as_str) {
        Some("--help" | "-h") => return println!("{HELP}"),
        Some("--check") => { // server.py asks whether this runs here
            let folder = system::data();
            if folder.join("tls.crt").exists() && folder.join("tls.key").exists() && let Err(error) = system::load_tls(&folder) {
                fail(&error);
            }
            match pages::page() {
                Ok(_) => return println!("ok"),
                Err(error) => fail(&format!("no pages in {}: {error}", system::root().display())),
            }
        }
        _ => {}
    }
    let options = options(&arguments).unwrap_or_else(|error| {
        eprintln!("{error}\n\n{HELP}");
        std::process::exit(2);
    });
    if let Some(on) = options.autostart {
        let command = [system::command("server"), without_autostart(&arguments)].concat();
        match system::autostart("commander-host", &command, on) {
            Ok(path) => return println!("Autostart {}: {}", if on { "on" } else { "off" }, path.display()),
            Err(error) => fail(&format!("Could not change what starts at login: {error}")),
        }
    }

    let (quit, end) = channel();
    end_on_signal(quit.clone());
    let (input, status) = input::open();
    *lock(&input::INPUT) = input;
    let tls = options.encrypt.then(|| system::load_tls(&system::data())).transpose().unwrap_or_else(|error| fail(&error));
    let port = options.port;
    let listener = TcpListener::bind((Ipv4Addr::UNSPECIFIED, port))
        .unwrap_or_else(|error| fail(&format!("Cannot use port {port} ({error}). Is Commander already running?")));
    let login = if options.managed {
        let own = arguments.iter().take_while(|argument| *argument != "--managed").cloned().collect();
        [system::command("host"), own].concat()
    } else {
        [system::command("server"), arguments].concat()
    };
    let server = Server::new(Settings { port, close_delay: options.close_delay, store: system::data().join("devices.json"),
                                        extend: options.extend, login, managed: options.managed }, status, tls, quit.clone());
    for size in &server.settings.extend {
        if !server.add_monitor(size) {
            server.clean_up();
            fail("--extend could not add a monitor of that size. On KDE it needs krfb, on Windows a driver. See README.");
        }
    }
    match discovery_socket() {
        Ok(socket) => {
            let server = server.clone();
            std::thread::spawn(move || answer_discovery(&server, &socket));
        }
        Err(_) => say("Discovery is off: its port is in use."),
    }
    let url = format!("http://localhost:{port}/host?key={}", server.host_key);
    if options.managed {
        say(&format!("Host app URL          {url}"));
        // host.py stops the server by closing the pipe, which also happens if it crashes.
        std::thread::spawn(move || {
            let _ = std::io::stdin().read_to_end(&mut Vec::new());
            let _ = quit.send(());
        });
    }
    accept(&server, listener);
    *lock(&system::OUTPUT) = Some(Default::default());
    let opened = !options.no_app && system::open_app(&url);
    say(&format!("Host app              {}", if opened { "opened".into() } else { url + "  (open in Chrome or Edge)" }));
    server.announce();

    let _ = end.recv();
    server.change(|state| state.stopping = true); // lets the host app close its window
    std::thread::sleep(Duration::from_millis(300));
    server.clean_up();
    let _ = std::io::stdout().flush();
    std::process::exit(0); // the other threads end with it
}

fn accept(server: &Arc<Server>, listener: TcpListener) {
    let server = server.clone();
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(stream) = stream else {
                std::thread::sleep(Duration::from_millis(50)); // too many files are open, perhaps
                continue;
            };
            let server = server.clone();
            // An error only means that the guest is gone or sent nonsense. Without a thread for it, the guest tries again.
            let _ = std::thread::Builder::new().spawn(move || http::serve(server, stream));
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn command_line() {
        let read = |line: &str| options(&line.split_whitespace().map(String::from).collect::<Vec<_>>());
        let given = read("--port=9000 --extend 1920x1080 --extend 800x600 --close-delay -1 --managed --encrypt").unwrap_or_else(|e| panic!("{e}"));
        assert!(given.port == 9000 && given.extend.len() == 2 && given.close_delay.is_none() && given.managed && given.encrypt && !given.no_app);
        for bad in ["--port", "--port x", "--port 70000", "--close-delay 3", "--autostart maybe", "--what"] {
            assert!(read(bad).is_err(), "{bad}");
        }
        let words = |line: &str| line.split(' ').map(String::from).collect::<Vec<_>>();
        assert_eq!(without_autostart(&words("--encrypt --autostart on --port 9")), words("--encrypt --port 9"));
        assert_eq!(without_autostart(&words("--autostart=on --port 9")), words("--port 9"));
    }
}
