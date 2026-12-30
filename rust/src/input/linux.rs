//! Linux: a mouse, a keyboard, a touchscreen and a pen through /dev/uinput. Works on X11 and Wayland.
use super::{Device, Finger, Ink, Key, Phase};
use crate::system::run;
use std::collections::HashMap;
use std::ffi::{CStr, CString, c_char, c_int, c_long, c_void};
use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::os::fd::{AsRawFd, FromRawFd};
use std::os::unix::fs::FileExt;
use std::os::unix::net::UnixStream;
use std::time::Duration;
use unicode_normalization::UnicodeNormalization;

const BUTTONS: [u16; 3] = [0x110, 0x112, 0x111]; // left, middle, right: browser button order
const SYN: u16 = 0;
const KEY: u16 = 1;
const REL: u16 = 2;
const ABS: u16 = 3;
const BTN_TOUCH: u16 = 0x14A;
const BTN_PEN: u16 = 0x140;
const BTN_SIDE: u16 = 0x14B;
const PRESSURE: u16 = 0x18;
const TILT: [u16; 2] = [0x1A, 0x1B];
const SLOT: u16 = 0x2F;
const TOUCH_X: u16 = 0x35;
const TOUCH_Y: u16 = 0x36;
const TRACKING: u16 = 0x39;

type Event = (u16, u16, i32);
/// The key to press and the ones to hold with it.
type Stroke = (u16, &'static [u16]);

pub struct UInput {
    pointer: File,
    keyboard: File,
    screen: Screen,
    table: Option<HashMap<String, Stroke>>,
}

/// A touchscreen and a pen
pub struct Screen {
    screen: File,
    stylus: File,
    tracked: i32,
}

fn screen(name: &str) -> io::Result<Screen> {
    Ok(Screen {
        screen: create(&format!("commander touchscreen{name}"), &[KEY, ABS], &[BTN_TOUCH], &[], &[0, 1, SLOT, TOUCH_X, TOUCH_Y, TRACKING], true)?,
        stylus: create(&format!("commander pen{name}"), &[KEY, ABS], &[BTN_PEN, BTN_TOUCH, BTN_SIDE], &[], &[0, 1, PRESSURE, TILT[0], TILT[1]], true)?,
        tracked: 0,
    })
}

/// KDE: one whose touches are on that monitor, not on one that KDE picks.
pub fn own_screen(monitor: &str) -> io::Result<Screen> {
    let end: Vec<char> = monitor.chars().rev().take(40).collect();
    let made = screen(&format!(" {}", end.iter().rev().collect::<String>()))?; // KDE keeps its settings by this name
    put_on(&made.screen, monitor)?;
    put_on(&made.stylus, monitor)?;
    Ok(made)
}

fn put_on(device: &File, monitor: &str) -> io::Result<()> {
    let mut name = [0u8; 64];
    // SAFETY: UI_GET_SYSNAME writes at most the 64 bytes that its number says.
    if unsafe { libc::ioctl(device.as_raw_fd(), 0x8040_552Cu32 as _, name.as_mut_ptr()) } < 0 {
        return Err(io::Error::last_os_error());
    }
    let name = String::from_utf8_lossy(&name).trim_end_matches('\0').to_string();
    for _ in 0..20 { // KDE notices a new device a moment later
        for entry in std::fs::read_dir(format!("/sys/class/input/{name}"))?.flatten() {
            let event = entry.file_name().to_string_lossy().into_owned();
            if event.starts_with("event") && run(&["busctl", "--user", "set-property", "org.kde.KWin", &format!("/org/kde/KWin/InputDevice/{event}"),
                                                   "org.kde.KWin.InputDevice", "outputName", "s", monitor], 5).is_ok() {
                return Ok(());
            }
        }
        std::thread::sleep(std::time::Duration::from_millis(100));
    }
    Err(io::Error::other(format!("KDE does not know the input device {name}")))
}

pub fn open() -> io::Result<UInput> {
    let keys: Vec<u16> = (1..128).collect();
    Ok(UInput {
        pointer: create("commander pointer", &[KEY, REL, ABS], &BUTTONS, &[6, 8], &[0, 1], false)?,
        keyboard: create("commander keyboard", &[KEY], &keys, &[], &[], false)?,
        screen: screen("")?,
        table: None,
    })
}

/// `direct`: a touchscreen or a tablet with a screen, not a touchpad.
fn create(label: &str, types: &[u16], keys: &[u16], relative: &[u16], absolute: &[u16], direct: bool) -> io::Result<File> {
    let device = OpenOptions::new().write(true).open("/dev/uinput")?;
    let done = |result: c_int| if result < 0 { Err(io::Error::last_os_error()) } else { Ok(()) };
    // SAFETY: these requests take a number, not a pointer.
    let set = |request: u32, value: u16| done(unsafe { libc::ioctl(device.as_raw_fd(), request as _, value as c_int) });
    // SAFETY: `data` is as long as its request says, as the size is part of that number.
    let give = |request: u32, data: &[u8]| {
        assert_eq!(data.len(), (request >> 16 & 0x3FFF) as usize);
        done(unsafe { libc::ioctl(device.as_raw_fd(), request as _, data.as_ptr()) })
    };
    for (request, values) in [(0x4004_5564, types), (0x4004_5565, keys), (0x4004_5566, relative), (0x4004_5567, absolute)] {
        for &value in values {
            set(request, value)?;
        }
    }
    if direct {
        set(0x4004_556E, 1)?; // INPUT_PROP_DIRECT
    }
    for &axis in absolute {
        let (low, high, resolution) = match axis {
            SLOT => (0, 9, 0),
            _ if TILT.contains(&axis) => (-90, 90, 57), // degrees, 57 to the radian
            // A touchscreen needs a size: 200 units per millimetre makes it about 33 cm.
            0 | 1 | TOUCH_X | TOUCH_Y if direct => (0, 65535, 200),
            _ => (0, 65535, 0),
        };
        let mut setup = (axis as u32).to_ne_bytes().to_vec(); // struct uinput_abs_setup; the code is 16 bits and a gap
        if cfg!(target_endian = "big") {
            setup.rotate_left(2);
        }
        for number in [0i32, low, high, 0, 0, resolution] {
            setup.extend(number.to_ne_bytes());
        }
        give(0x401C_5504, &setup)?;
    }
    let mut setup = Vec::new(); // struct uinput_setup: bus, vendor, product, version, name, effects
    for number in [6u16, 1, 1, 1] {
        setup.extend(number.to_ne_bytes());
    }
    setup.extend(label.bytes());
    setup.resize(92, 0);
    give(0x405C_5503, &setup)?;
    set(0x5501, 0)?;
    Ok(device)
}

fn emit(mut device: &File, events: &[Event]) {
    let mut data = Vec::with_capacity(24 * (events.len() + 1));
    for &(kind, code, value) in events.iter().chain(&[(SYN, 0, 0)]) {
        data.extend([0; 2 * size_of::<c_long>()]); // the time, which the kernel fills in
        data.extend(kind.to_ne_bytes());
        data.extend(code.to_ne_bytes());
        data.extend(value.to_ne_bytes());
    }
    let _ = device.write_all(&data);
}

fn whole(share: f64) -> i32 {
    (share * 65535.0).round_ties_even() as i32
}

/// What a touchscreen reports when this finger changes. `tracked` is the number of the newest finger.
fn touches(fingers: &[Finger], slot: u8, phase: Phase, tracked: i32) -> Vec<Event> {
    let mut events = vec![(ABS, SLOT, slot as i32)];
    if phase == Phase::Down {
        events.push((ABS, TRACKING, tracked));
    }
    let &(_, x, y) = fingers.iter().find(|finger| finger.0 == slot).expect("it is among them");
    let (x, y) = (whole(x), whole(y));
    match phase {
        Phase::Up => events.push((ABS, TRACKING, -1)),
        _ => events.extend([(ABS, TOUCH_X, x), (ABS, TOUCH_Y, y)]),
    }
    if phase != Phase::Move && fingers.len() == 1 {
        events.push((KEY, BTN_TOUCH, (phase == Phase::Down) as i32));
    }
    if phase != Phase::Up && fingers.iter().all(|finger| finger.0 >= slot) { // the same for programs that know one finger
        events.extend([(ABS, 0, x), (ABS, 1, y)]);
    }
    events
}

fn strokes(ink: Option<Ink>) -> Vec<Event> {
    let Some(ink) = ink else {
        return vec![(ABS, PRESSURE, 0), (KEY, BTN_TOUCH, 0), (KEY, BTN_SIDE, 0), (KEY, BTN_PEN, 0)];
    };
    // The desktop goes by the pressure, not the tip, and takes under 5% for a pen that only hovers.
    let force = if ink.down { whole(ink.pressure.max(0.06)) } else { 0 };
    vec![(KEY, BTN_PEN, 1), (ABS, 0, whole(ink.x)), (ABS, 1, whole(ink.y)), (ABS, PRESSURE, force), (ABS, TILT[0], ink.tilt.0),
         (ABS, TILT[1], ink.tilt.1), (KEY, BTN_TOUCH, ink.down as i32), (KEY, BTN_SIDE, ink.side as i32)]
}

impl Device for UInput {
    fn pointer(&mut self, x: f64, y: f64) {
        emit(&self.pointer, &[(ABS, 0, whole(x)), (ABS, 1, whole(y))]);
    }

    fn button(&mut self, button: u8, down: bool) {
        emit(&self.pointer, &[(KEY, BUTTONS[button as usize], down as i32)]);
    }

    fn scroll(&mut self, dx: i32, dy: i32) {
        emit(&self.pointer, &[(REL, 6, dx), (REL, 8, dy)]);
    }

    fn key(&mut self, key: Key, down: bool) {
        emit(&self.keyboard, &[(KEY, key.linux, down as i32)]);
    }

    fn text(&mut self, text: &str) {
        let table = self.table.get_or_insert_with(|| {
            let (layout, variant) = host_layout();
            key_table(&layout, &variant, wayland_keymap()).unwrap_or_default()
        });
        for (code, modifiers) in keystrokes(table, text) {
            for &key in modifiers.iter().chain(&[code]) {
                emit(&self.keyboard, &[(KEY, key, 1)]);
            }
            for &key in [code].iter().chain(modifiers.iter().rev()) {
                emit(&self.keyboard, &[(KEY, key, 0)]);
            }
            std::thread::sleep(Duration::from_millis(1)); // the kernel holds 64 events: of a long text, the desktop would miss some
        }
    }

    fn touch(&mut self, fingers: &[Finger], slot: u8, phase: Phase) {
        self.screen.touch(fingers, slot, phase);
    }

    fn pen(&mut self, ink: Option<Ink>, before: Option<Ink>) {
        self.screen.pen(ink, before);
    }
}

impl Device for Screen {
    fn touch(&mut self, fingers: &[Finger], slot: u8, phase: Phase) {
        if phase == Phase::Down {
            self.tracked = (self.tracked + 1) % 65536;
        }
        emit(&self.screen, &touches(fingers, slot, phase, self.tracked));
    }

    fn pen(&mut self, ink: Option<Ink>, _before: Option<Ink>) {
        emit(&self.stylus, &strokes(ink));
    }
}

/// The keymap that a Wayland desktop gives to every program, or None. This is its protocol, without its library.
/// X11's answer is no help there: it is that of Xwayland, which often says "us" whatever the desktop uses.
fn wayland_keymap() -> Option<CString> {
    let place = std::env::var_os("WAYLAND_DISPLAY").filter(|place| !place.is_empty())?;
    let mut desktop = UnixStream::connect(std::path::Path::new(&std::env::var_os("XDG_RUNTIME_DIR").unwrap_or_default()).join(place)).ok()?;
    desktop.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
    let request = |target: u32, what: u32, body: &[u32]| -> Vec<u8> {
        let size = 8 + 4 * body.len() as u32;
        [target, size << 16 | what].iter().chain(body).flat_map(|number| number.to_ne_bytes()).collect()
    };
    let number = |bytes: &[u8], at: usize| bytes.get(at..at + 4).map(|four| u32::from_ne_bytes(four.try_into().unwrap()));
    let text = |bytes: &[u8]| [number(bytes, 0).unwrap(), number(bytes, 4).unwrap()];
    // what is there? 2 lists it, 3 says that it is done
    desktop.write_all(&[request(1, 1, &[2]), request(1, 0, &[3])].concat()).ok()?;
    let (mut data, mut files, mut seat) = (Vec::new(), Vec::new(), None);
    loop {
        while data.len() < 8 || data.len() < number(&data, 4)? as usize >> 16 {
            receive(&desktop, &mut data, &mut files)?;
        }
        let (target, what) = (number(&data, 0)?, number(&data, 4)?);
        let body: Vec<u8> = data.drain(..(what as usize >> 16).max(8)).skip(8).collect();
        match (target, what & 0xFFFF) {
            (2, _) if body.get(8..16) == Some(b"wl_seat\0") => seat = seat.or(number(&body, 0)),
            (3, _) => { // the seat becomes 4, its keyboard 5, and 6 says that it is done
                let [wl_s, eat] = text(b"wl_seat\0");
                let ask = [request(2, 0, &[seat?, 8, wl_s, eat, 1, 4]), request(4, 1, &[5]), request(1, 0, &[6])];
                desktop.write_all(&ask.concat()).ok()?;
            }
            (5, 0) => {
                let mut keymap = vec![0; number(&body, 4)?.min(1 << 20) as usize];
                files.first()?.read_exact_at(&mut keymap, 0).ok()?;
                return CString::new(keymap.split(|byte| *byte == 0).next()?).ok().filter(|keymap| !keymap.is_empty());
            }
            (6, _) | (1, 0) => return None, // no keyboard, or an error
            _ => {}
        }
    }
}

/// Adds what comes next to `data`, and the files that come with it to `files`. None at the end.
fn receive(from: &UnixStream, data: &mut Vec<u8>, files: &mut Vec<File>) -> Option<()> {
    let (mut part, mut control) = ([0u8; 4096], [0u64; 8]);
    let mut place = libc::iovec { iov_base: part.as_mut_ptr().cast(), iov_len: part.len() };
    // SAFETY: the message only points to the three above, which outlive it and have the sizes it says. The files are new,
    // and nobody else owns them.
    unsafe {
        let mut message: libc::msghdr = std::mem::zeroed();
        (message.msg_iov, message.msg_iovlen) = (&mut place, 1);
        (message.msg_control, message.msg_controllen) = (control.as_mut_ptr().cast(), size_of_val(&control) as _);
        let length = libc::recvmsg(from.as_raw_fd(), &mut message, libc::MSG_CMSG_CLOEXEC);
        if length <= 0 {
            return None;
        }
        data.extend(&part[..length as usize]);
        let head = libc::CMSG_FIRSTHDR(&message);
        if !head.is_null() && (*head).cmsg_level == libc::SOL_SOCKET && (*head).cmsg_type == libc::SCM_RIGHTS {
            let count = ((*head).cmsg_len as usize - libc::CMSG_LEN(0) as usize) / size_of::<c_int>();
            files.extend((0..count).map(|i| File::from_raw_fd(libc::CMSG_DATA(head).cast::<c_int>().add(i).read_unaligned())));
        }
    }
    Some(())
}

/// Layout and variant of this desktop, where wayland_keymap() finds nothing.
fn host_layout() -> (String, String) {
    // shortcut: with several layouts the first is assumed active, query the desktop if that is wrong
    let wayland = std::env::var_os("WAYLAND_DISPLAY").is_some_and(|place| !place.is_empty());
    let query = if wayland { String::new() } else { run(&["setxkbmap", "-query"], 3).unwrap_or_default() };
    let ask = |name: &str, variable: &str, usual: &str| {
        let found = query.lines().find_map(|line| line.strip_prefix(name)?.strip_prefix(':').map(|value| value.trim().to_string()));
        let all = found.or_else(|| std::env::var(variable).ok()).unwrap_or_else(|| usual.into());
        all.split(',').next().unwrap_or_default().to_string()
    };
    (ask("layout", "XKB_DEFAULT_LAYOUT", "us"), ask("variant", "XKB_DEFAULT_VARIANT", ""))
}

#[repr(C)]
struct Names {
    rules: *const c_char,
    model: *const c_char,
    layout: *const c_char,
    variant: *const c_char,
    options: *const c_char,
}

/// Which key, with which modifiers, types each character in this layout, or in this keymap. Dead keys go by their name.
/// None without libxkbcommon, which every desktop has: loaded here, so that the server also runs without a desktop.
fn key_table(layout: &str, variant: &str, keymap: Option<CString>) -> Option<HashMap<String, Stroke>> {
    const MODIFIERS: [&[u16]; 4] = [&[], &[42], &[100], &[42, 100]]; // plain, Shift, AltGr, both
    let (layout, variant) = (CString::new(layout).ok()?, CString::new(variant).ok()?);
    let mut table = HashMap::new();
    // SAFETY: the signatures are those of xkbcommon.h, the texts outlive the call that reads them, and `symbols` is only
    // read when the library says that it points to exactly one.
    unsafe {
        let library = libc::dlopen(c"libxkbcommon.so.0".as_ptr(), libc::RTLD_NOW);
        if library.is_null() {
            return None;
        }
        macro_rules! function {
            ($name:literal, $kind:ty) => {{
                let found = libc::dlsym(library, $name.as_ptr());
                if found.is_null() { return None; }
                std::mem::transmute::<*mut c_void, $kind>(found)
            }};
        }
        let context_new = function!(c"xkb_context_new", extern "C" fn(c_int) -> *mut c_void);
        let from_names = function!(c"xkb_keymap_new_from_names", extern "C" fn(*mut c_void, *const Names, c_int) -> *mut c_void);
        let from_string = function!(c"xkb_keymap_new_from_string", extern "C" fn(*mut c_void, *const c_char, c_int, c_int) -> *mut c_void);
        let by_level = function!(c"xkb_keymap_key_get_syms_by_level",
                                 extern "C" fn(*mut c_void, u32, u32, u32, *mut *const u32) -> c_int);
        let to_utf32 = function!(c"xkb_keysym_to_utf32", extern "C" fn(u32) -> u32);
        let get_name = function!(c"xkb_keysym_get_name", extern "C" fn(u32, *mut c_char, usize) -> c_int);
        let names = Names { rules: c"evdev".as_ptr(), model: c"pc105".as_ptr(), layout: layout.as_ptr(), variant: variant.as_ptr(),
                            options: std::ptr::null() };
        let context = context_new(0);
        if context.is_null() {
            return None;
        }
        let given = keymap.map_or(std::ptr::null_mut(), |keymap| from_string(context, keymap.as_ptr(), 1, 0));
        let keymap = if given.is_null() { from_names(context, &names, 0) } else { given };
        if keymap.is_null() {
            return None;
        }
        for code in 1..128u16 {
            for (level, modifiers) in MODIFIERS.into_iter().enumerate() {
                let mut symbols = std::ptr::null();
                if by_level(keymap, code as u32 + 8, 0, level as u32, &mut symbols) != 1 {
                    continue;
                }
                let mut name = [0; 64];
                get_name(*symbols, name.as_mut_ptr(), name.len());
                let name = CStr::from_ptr(name.as_ptr()).to_string_lossy();
                let character = char::from_u32(to_utf32(*symbols)).filter(|character| *character >= ' ');
                let types = if name.starts_with("dead_") { Some(name.into_owned()) } else { character.map(String::from) };
                if let Some(types) = types {
                    table.entry(types).or_insert((code, modifiers));
                }
            }
        }
    }
    table.insert("\n".into(), (28, &[]));
    table.insert("\t".into(), (15, &[]));
    Some(table)
}

/// The presses that type `text`. Characters the layout lacks are skipped.
fn keystrokes(table: &HashMap<String, Stroke>, text: &str) -> Vec<Stroke> {
    let mut presses = Vec::new();
    for character in text.chars() {
        if let Some(&stroke) = table.get(&character.to_string()) {
            presses.push(stroke);
            continue;
        }
        let mut parts: Vec<char> = character.nfd().collect();
        match character { // characters that layouts have only as a dead key: that and a space
            '`' => parts = vec![' ', '\u{300}'],
            '^' => parts = vec![' ', '\u{302}'],
            '~' => parts = vec![' ', '\u{303}'],
            _ => {}
        }
        let dead = match parts[1..] {
            ['\u{300}'] => "dead_grave",
            ['\u{301}'] => "dead_acute",
            ['\u{302}'] => "dead_circumflex",
            ['\u{303}'] => "dead_tilde",
            ['\u{308}'] => "dead_diaeresis",
            _ => {
                // what phones write by themselves, and what comes closest where the layout lacks it
                presses.extend(keystrokes(table, match character {
                    '\u{2018}' | '\u{2019}' => "'",
                    '\u{201C}' | '\u{201D}' | '\u{201E}' => "\"",
                    '\u{2013}' | '\u{2014}' => "-",
                    '\u{2026}' => "...",
                    '\u{A0}' | '\u{202F}' => " ",
                    _ => "",
                }));
                continue;
            }
        };
        if let (Some(&dead), Some(&base)) = (table.get(dead), table.get(&parts[0].to_string())) {
            presses.extend([dead, base]);
        }
    }
    presses
}

/// Whoever sits at this computer may create input devices, from now on. 60 comes before the system's own rule 73,
/// which gives out the access; static_node keeps the device there after a restart, before the driver is loaded.
const RULE: &str = r#"KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput""#;
const RULE_FILE: &str = "/etc/udev/rules.d/60-commander-uinput.rules";

/// Ask for the administrator's password and set that rule.
pub fn ask() -> bool {
    let script = format!("echo '{RULE}' > {RULE_FILE} && udevadm control --reload; modprobe uinput; \
                          udevadm trigger --settle --sysname-match=uinput");
    run(&["pkexec", "sh", "-c", &script], 300).is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn types_with_the_layout_of_the_host() {
        let Some(spanish) = key_table("es", "", None) else { return eprintln!("skipped: no libxkbcommon") };
        assert_eq!(spanish["ñ"], (39, &[][..]));
        assert_eq!(spanish["@"], (3, &[100][..]));
        assert_eq!(keystrokes(&spanish, "á").len(), 2); // dead key, then a
        assert!(keystrokes(&spanish, "\u{1F600}").is_empty());
        assert_eq!(keystrokes(&spanish, "^"), [spanish["dead_circumflex"], spanish[" "]]);
        assert_eq!(keystrokes(&spanish, "–…"), keystrokes(&spanish, "-..."));
    }

    #[test]
    fn asks_a_wayland_desktop() {
        let Some(keymap) = wayland_keymap() else { return eprintln!("skipped: no Wayland desktop") };
        let table = key_table("us", "", Some(keymap)).unwrap();
        eprintln!("ñ: {:?}, z: {:?}", table.get("ñ"), table.get("z"));
        assert!(table.contains_key("1") && table.contains_key(" "));
    }

    #[test]
    fn a_light_touch_counts() {
        let ink = Ink { x: 0.5, y: 1.0, pressure: 0.01, tilt: (-90, 30), down: true, side: false };
        let force = |ink| strokes(ink).iter().find(|event| event.1 == PRESSURE).unwrap().2;
        assert_eq!([Some(ink), Some(Ink { down: false, ..ink }), Some(Ink { pressure: 1.0, ..ink }), None].map(force), [3932, 0, 65535, 0]);
    }

    #[test]
    fn writes_what_the_kernel_reads() {
        let path = std::env::temp_dir().join(format!("commander-{}", std::process::id()));
        emit(&File::create(&path).unwrap(), &touches(&[(3, 0.5, 1.0)], 3, Phase::Down, 7));
        let written = std::fs::read(&path).unwrap();
        std::fs::remove_file(&path).unwrap();
        let events: Vec<Event> = written.chunks(8 + 2 * size_of::<c_long>()).map(|event| {
            let event = &event[2 * size_of::<c_long>()..];
            (u16::from_ne_bytes([event[0], event[1]]), u16::from_ne_bytes([event[2], event[3]]), i32::from_ne_bytes(event[4..].try_into().unwrap()))
        }).collect();
        assert_eq!(events, [(3, 0x2F, 3), (3, 0x39, 7), (3, 0x35, 32768), (3, 0x36, 65535), (1, 0x14A, 1), (3, 0, 32768), (3, 1, 65535), (0, 0, 0)]);
    }
}
