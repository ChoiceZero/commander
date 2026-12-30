//! Extra monitors that exist only in software, to extend the desktop onto a guest.
use crate::system::{LINUX, WINDOWS, launch, open_file, private_folder, root, run, say, sha256, token, wait, which};
use serde_json::Value;
use std::io;
use std::net::TcpListener;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::time::Duration;

const PIPE: &str = "MTTVirtualDisplayPipe"; // https://github.com/VirtualDrivers/Virtual-Display-Driver (MIT)
const SETTINGS: &str = "C:/VirtualDisplayDriver/vdd_settings.xml";
/// The driver project's own signed setup program, always this exact file.
const SETUP: (&str, &str) = (
    "https://github.com/VirtualDrivers/Virtual-Display-Driver/releases/download/26.12.3/VirtualDriverControl-2.0.1-x64.exe",
    "875b905fdc1b4b589f99bf96cdfa31cb3b813e7755738645326cee80e275f1cc",
);

pub enum Monitor {
    /// It exists while this program runs.
    Program(Child),
    /// This command removes it.
    Command(Vec<String>),
    /// Windows: one of the driver's. Removing it removes the newest one, whichever that is. See `leaving`.
    Driver,
}

impl Monitor {
    pub fn remove(self) {
        match self { // an error means that the desktop is gone already
            Self::Program(mut child) => {
                #[cfg(unix)]
                // SAFETY: the child was not waited for, so its number is still its own.
                unsafe { libc::kill(child.id() as i32, libc::SIGTERM) }; // asks, so that it can clean up
                #[cfg(not(unix))]
                let _ = child.kill();
                wait(&mut child, Duration::from_secs(1));
            }
            Self::Command(command) => drop(run(&command.iter().map(String::as_str).collect::<Vec<_>>(), 5)),
            Self::Driver => drop(count(-1)),
        }
    }
}

/// Its number, the device it is for if any, and how to remove it. "" is a device that is gone.
pub type Entry = (usize, Option<String>, Monitor);

/// Takes out those for this device, or all of them, in the order to remove them. Windows can only remove the newest. One
/// that others came after stays without an owner until they are gone.
// shortcut: it stays visible until then. Tell them apart once the driver can.
pub fn leaving(monitors: &mut Vec<Entry>, owner: Option<&str>) -> Vec<Monitor> {
    let mut gone = Vec::new();
    for at in (0..monitors.len()).rev() {
        let entry = &mut monitors[at];
        if owner.is_none() || entry.1.as_deref() == owner {
            entry.1 = Some(String::new());
        }
        if entry.1.as_deref() == Some("") && (at + 1 == monitors.len() || !matches!(monitors[at].2, Monitor::Driver)) {
            gone.push(monitors.remove(at).2);
        }
    }
    gone
}

/// Which way of adding a monitor this desktop has. "" if none, "krfb" or "driver" if one can be installed.
pub fn kind() -> &'static str {
    let has = |name: &str| std::env::var_os(name).is_some_and(|value| !value.is_empty());
    if WINDOWS {
        let found = std::fs::read_dir("//./pipe/").is_ok_and(|all| all.flatten().any(|pipe| pipe.file_name() == PIPE));
        return if found { "windows" } else { "driver" };
    }
    if has("SWAYSOCK") && which("swaymsg").is_some() {
        return "sway";
    }
    if has("HYPRLAND_INSTANCE_SIGNATURE") && which("hyprctl").is_some() {
        return "hyprland";
    }
    let desktop = std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().to_uppercase();
    let is = |name: &str| has("WAYLAND_DISPLAY") && desktop.split(':').any(|part| part == name);
    if is("KDE") {
        return if which("krfb-virtualmonitor").is_some() { "kde" } else { "krfb" };
    }
    if LINUX && is("GNOME") && Path::new("/usr/bin/python3").exists() { "gnome" } else { "" }
}

/// Add a monitor of "WIDTHxHEIGHT". None if that did not work.
pub fn start(size: &str, number: usize) -> Option<Monitor> {
    let (width, height) = size.split_once('x')?;
    if ![width, height].iter().all(|n| (3..=5).contains(&n.len()) && n.bytes().all(|byte| byte.is_ascii_digit())) {
        return None;
    }
    let made = match kind() {
        "kde" => kde(size, number),
        "gnome" => lasting(Command::new("/usr/bin/python3").arg(root().join("gnome_monitor.py")).arg(size)),
        "sway" => sway(size).map(Some),
        "hyprland" => hyprland(size, number).map(Some),
        "windows" => windows(width, height).map(Some),
        _ => Ok(None),
    };
    made.unwrap_or_else(|error| {
        say(&format!("Could not add a monitor: {error}"));
        None
    })
}

/// A monitor that exists while a program runs. None if the program gives up at once.
fn lasting(command: &mut Command) -> io::Result<Option<Monitor>> {
    let mut child = command.stdin(Stdio::null()).spawn()?;
    Ok(if wait(&mut child, Duration::from_millis(1500)).is_some() { None } else { Some(Monitor::Program(child)) })
}

fn kde(size: &str, number: usize) -> io::Result<Option<Monitor>> {
    let port = TcpListener::bind(("0.0.0.0", 0))?.local_addr()?.port();
    // It also serves VNC, which we do not use: a random password keeps others out.
    lasting(Command::new("krfb-virtualmonitor").args(["--name", &format!("commander{number}"), "--resolution", size,
                                                      "--password", &token(), "--port", &port.to_string()]))
}

fn words(command: &[&str]) -> Vec<String> {
    command.iter().map(|word| word.to_string()).collect()
}

/// No monitor rather than one of the wrong size.
fn sized(monitor: Monitor, command: &[&str]) -> io::Result<Monitor> {
    match run(command, 5) {
        Ok(_) => Ok(monitor),
        Err(error) => {
            monitor.remove();
            Err(error)
        }
    }
}

fn sway(size: &str) -> io::Result<Monitor> {
    let outputs = || -> io::Result<Vec<String>> {
        let all: Value = serde_json::from_str(&run(&["swaymsg", "-r", "-t", "get_outputs"], 5)?)?;
        Ok(all.as_array().into_iter().flatten().filter_map(|output| Some(output["name"].as_str()?.to_string())).collect())
    };
    let before = outputs()?;
    run(&["swaymsg", "create_output"], 5)?;
    let name = outputs()?.into_iter().find(|name| !before.contains(name)).ok_or(io::Error::other("sway made none"))?;
    sized(Monitor::Command(words(&["swaymsg", "output", &name, "unplug"])),
          &["swaymsg", "--", "output", &name, "mode", "--custom", &format!("{size}@60Hz")])
}

fn hyprland(size: &str, number: usize) -> io::Result<Monitor> {
    let name = format!("commander{number}");
    run(&["hyprctl", "output", "create", "headless", &name], 5)?;
    sized(Monitor::Command(words(&["hyprctl", "output", "remove", &name])),
          &["hyprctl", "keyword", "monitor", &format!("{name},{size}@60,auto,1")])
}

/// The driver's settings with this size among the ones its monitors offer. None if it is there already.
fn with_size(text: &str, width: &str, height: &str) -> Option<String> {
    let wanted = format!("<height>{height}</height>");
    if text.split(&format!("<width>{width}</width>")).skip(1).any(|rest| rest.trim_start().starts_with(&wanted)) {
        return None;
    }
    let entry = format!("    <resolution><width>{width}</width>{wanted}<refresh_rate>60</refresh_rate></resolution>\n    </resolutions>");
    Some(text.replacen("</resolutions>", &entry, 1))
}

fn windows(width: &str, height: &str) -> io::Result<Monitor> {
    let text = std::fs::read_to_string(SETTINGS)?;
    if let Some(text) = with_size(&text, width, height)
        && let Err(error) = std::fs::write(SETTINGS, text) && error.kind() != io::ErrorKind::PermissionDenied {
        return Err(error); // without permission the monitor still comes, in one of the sizes the driver has
    }
    count(1)?;
    Ok(Monitor::Driver)
}

/// The driver keeps in its settings how many monitors it has.
fn count(change: i32) -> io::Result<()> {
    let text = std::fs::read_to_string(SETTINGS)?;
    let now = text.split_once("<count>").and_then(|(_, rest)| rest.split('<').next()?.trim().parse::<i32>().ok());
    let now = now.ok_or(io::Error::other("the driver's settings have no count"))?;
    tell(&format!("SETDISPLAYCOUNT {}", (now + change).max(0)))
}

fn tell(command: &str) -> io::Result<()> {
    let mut pipe = std::fs::OpenOptions::new().read(true).write(true).open(format!(r"\\.\pipe\{PIPE}"))?;
    io::Write::write_all(&mut pipe, &command.encode_utf16().flat_map(u16::to_le_bytes).collect::<Vec<_>>())?;
    drop(pipe);
    std::thread::sleep(Duration::from_secs(1)); // it takes one command at a time, and restarts its monitors after each
    Ok(())
}

/// Download a file, and keep it only if it is exactly the expected one.
fn fetch(url: &str, digest: &str, path: &Path) -> io::Result<()> {
    if std::fs::read(path).is_ok_and(|data| sha256(&data) == digest) {
        return Ok(());
    }
    private_folder(path.parent().expect("it is in a folder"))?;
    let part = path.with_extension("part");
    run(&["curl", "-fsSL", "--max-time", "300", "-o", &part.to_string_lossy(), "--", url], 310)?; // part of Windows
    if sha256(&std::fs::read(&part)?) != digest {
        std::fs::remove_file(&part)?;
        return Err(io::Error::other(format!("{url} is not the expected file")));
    }
    std::fs::rename(&part, path)
}

/// Windows: open the driver's setup program, which asks for permission itself.
pub fn install_driver(folder: &Path) -> io::Result<()> {
    if !WINDOWS {
        return Err(io::Error::other("only Windows has one"));
    }
    let what = if cfg!(target_arch = "x86_64") { // that program is for x64 only
        let path = folder.join("VirtualDriverControl.exe");
        fetch(SETUP.0, SETUP.1, &path)?;
        path.to_string_lossy().into_owned()
    } else {
        "https://github.com/VirtualDrivers/Virtual-Display-Driver/releases/latest".into()
    };
    if open_file(&what) { Ok(()) } else { Err(io::Error::other(format!("Windows did not open {what}"))) }
}

/// Windows: what Win+P does. Other systems have their own dialog.
pub fn arrange(mode: &str) -> bool {
    WINDOWS && ["extend", "clone"].contains(&mode) && launch(Command::new("DisplaySwitch.exe").arg(format!("/{mode}"))).is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sizes() {
        let text = "<resolutions>\n    <resolution><width>1920</width>\n<height>1080</height></resolution>\n    </resolutions>";
        assert_eq!(with_size(text, "1920", "1080"), None);
        assert_eq!(with_size(text, "1280", "800").unwrap().matches("<resolution>").count(), 2);
        assert!(start("1x1; rm", 1).is_none() && start("1920", 1).is_none());
    }

    #[test]
    fn one_that_others_came_after_waits_for_them_on_windows() {
        let named = |number: usize, owner: Option<&str>| (number, owner.map(str::to_string), Monitor::Driver);
        let mut all = vec![named(1, Some("a")), named(2, Some("b")), named(3, None)];
        assert!(leaving(&mut all, Some("a")).is_empty() && leaving(&mut all, Some("b")).is_empty() && all.len() == 3);
        assert_eq!(leaving(&mut all, None).len(), 3);
        let mut all = vec![named(1, Some("a")), named(2, Some("b"))];
        leaving(&mut all, Some("a"));
        assert!(leaving(&mut all, Some("b")).len() == 2 && all.is_empty());
        let mut all = vec![(1, Some("a".into()), Monitor::Command(vec![])), (2, Some("b".into()), Monitor::Command(vec![]))];
        assert!(leaving(&mut all, Some("a")).len() == 1 && all.len() == 1 && all[0].0 == 2);
    }

    #[test]
    fn a_changed_download_is_refused() {
        if which("curl").is_none() {
            return;
        }
        let folder = std::env::temp_dir().join(format!("commander-fetch-{}", std::process::id()));
        std::fs::create_dir(&folder).unwrap();
        std::fs::write(folder.join("setup.exe"), "program").unwrap();
        let url = format!("file:///{}", folder.join("setup.exe").to_string_lossy().replace('\\', "/").trim_start_matches('/'));
        fetch(&url, &sha256(b"program"), &folder.join("good")).unwrap();
        assert!(fetch(&url, &"0".repeat(64), &folder.join("bad")).is_err());
        assert_eq!(std::fs::read_dir(&folder).unwrap().count(), 2);
        std::fs::remove_dir_all(&folder).unwrap();
    }
}
