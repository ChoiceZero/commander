//! Windows: SendInput, InjectTouchInput and a synthetic pen.
use super::{Device, Finger, INPUT, Ink, Input, Key, Phase};
use crate::system::lock;
use std::io;
use std::time::Duration;
use windows_sys::Win32::Foundation::POINT;
use windows_sys::Win32::System::LibraryLoader::{GetModuleHandleW, GetProcAddress};
use windows_sys::Win32::UI::Controls::POINTER_TYPE_INFO;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    INPUT as Event, INPUT_0, INPUT_KEYBOARD, INPUT_MOUSE, KEYBDINPUT, MOUSEINPUT, MapVirtualKeyW, SendInput, VkKeyScanW,
};
use windows_sys::Win32::UI::Input::Pointer::{InitializeTouchInjection, InjectTouchInput, POINTER_INFO, POINTER_PEN_INFO, POINTER_TOUCH_INFO};
use windows_sys::Win32::UI::WindowsAndMessaging::{GetSystemMetrics, SetProcessDPIAware};

const TOUCH: i32 = 2;
const PEN: i32 = 3;
const BUTTONS: [(u32, u32); 3] = [(0x02, 0x04), (0x20, 0x40), (0x08, 0x10)]; // (down, up) for left, middle, right
const SCAN: u32 = 0x08;
const RELEASE: u32 = 0x02;
const EXTENDED: u32 = 0x01;
const UNICODE: u32 = 0x04;

type Create = unsafe extern "system" fn(i32, u32, i32) -> isize;
type Inject = unsafe extern "system" fn(isize, *const POINTER_TYPE_INFO, u32) -> i32;

pub struct Windows {
    stylus: Option<(isize, Inject)>,
    modifiers: Vec<u16>, // Linux codes of Ctrl, Alt and the Windows key while they are down
    keeper: std::thread::Thread,
}

#[allow(clippy::missing_transmute_annotations)] // Create and Inject say what they are
pub fn open() -> io::Result<Windows> {
    // SAFETY: the two functions have these signatures, and are looked up because Windows has them since version 1809 only.
    let stylus = unsafe {
        SetProcessDPIAware(); // touches are placed in real pixels
        InitializeTouchInjection(10, 1);
        let name: Vec<u16> = "user32.dll\0".encode_utf16().collect();
        let library = GetModuleHandleW(name.as_ptr());
        let create = GetProcAddress(library, c"CreateSyntheticPointerDevice".as_ptr().cast());
        let inject = GetProcAddress(library, c"InjectSyntheticPointerInput".as_ptr().cast());
        create.zip(inject).map(|(create, inject)| {
            (std::mem::transmute::<_, Create>(create)(PEN, 1, 1), std::mem::transmute::<_, Inject>(inject))
        })
    };
    // Windows drops a contact that is not repeated, so a finger or pen held still has to be.
    let keeper = std::thread::spawn(|| loop {
        std::thread::sleep(Duration::from_millis(50));
        match lock(&INPUT).as_mut() {
            Some(Input { device, fingers, ink, .. }) if !fingers.is_empty() || ink.is_some() => {
                device.repeat(fingers, *ink);
                continue;
            }
            _ => {}
        }
        std::thread::park(); // until touch() or pen()
    });
    let keeper = keeper.thread().clone();
    Ok(Windows { stylus: stylus.filter(|(device, _)| *device != 0), modifiers: Vec::new(), keeper })
}

fn mouse(flags: u32, x: i32, y: i32, data: i32) {
    let mi = MOUSEINPUT { dx: x, dy: y, mouseData: data as _, dwFlags: flags, time: 0, dwExtraInfo: 0 };
    let event = Event { r#type: INPUT_MOUSE, Anonymous: INPUT_0 { mi } };
    // SAFETY: one event of the size given.
    unsafe { SendInput(1, &event, size_of::<Event>() as i32) };
}

fn keyboard(scan: u16, flags: u32) {
    let ki = KEYBDINPUT { wVk: 0, wScan: scan, dwFlags: flags, time: 0, dwExtraInfo: 0 };
    let event = Event { r#type: INPUT_KEYBOARD, Anonymous: INPUT_0 { ki } };
    // SAFETY: one event of the size given.
    unsafe { SendInput(1, &event, size_of::<Event>() as i32) };
}

/// The pixel, over all monitors together.
fn pixel(x: f64, y: f64) -> POINT {
    // SAFETY: it only takes a number.
    let [left, top, width, height] = [76, 77, 78, 79].map(|number| unsafe { GetSystemMetrics(number) });
    POINT { x: left + (x * (width - 1) as f64).round() as i32, y: top + (y * (height - 1) as f64).round() as i32 }
}

fn contact(kind: i32, id: u32, flags: u32, at: POINT) -> POINTER_INFO {
    // SAFETY: zero is what every field that is not set should be.
    let mut info: POINTER_INFO = unsafe { std::mem::zeroed() };
    (info.pointerType, info.pointerId, info.pointerFlags, info.ptPixelLocation) = (kind, id, flags, at);
    info
}

/// One frame holds every finger that is down, with what happened to each.
fn frame(fingers: &[Finger], changed: Option<(u8, Phase)>) {
    let contacts: Vec<POINTER_TOUCH_INFO> = fingers.iter().map(|&(slot, x, y)| {
        let flags = match changed { // event, in range, in contact
            Some((other, Phase::Down)) if other == slot => 0x10006,
            Some((other, Phase::Up)) if other == slot => 0x40000,
            _ => 0x20006,
        };
        // SAFETY: as above.
        let mut info: POINTER_TOUCH_INFO = unsafe { std::mem::zeroed() };
        info.pointerInfo = contact(TOUCH, slot as u32, flags, pixel(x, y));
        info
    }).collect();
    // SAFETY: as many contacts as said.
    unsafe { InjectTouchInput(contacts.len() as u32, contacts.as_ptr()) };
}

impl Windows {
    fn ink(&self, ink: Option<Ink>, before: Option<Ink>) {
        let (Some((device, inject)), Some(at)) = (self.stylus, ink.or(before)) else { return };
        let (was, near) = (before.is_some_and(|ink| ink.down), ink.is_some());
        let down = at.down && near;
        let flags = match (was, down) { (false, true) => 0x10000, (true, false) => 0x40000, _ => 0x20000 } // down, up, update
            | if near { 2 } else { 0 } | if down { 4 } else { 0 }; // in range, in contact
        // SAFETY: zero is what every field that is not set should be, and `kind` says which member of the union counts.
        unsafe {
            let mut pen: POINTER_PEN_INFO = std::mem::zeroed();
            pen.pointerInfo = contact(PEN, 0, flags, pixel(at.x, at.y));
            pen.penFlags = at.side as u32;
            pen.penMask = 13; // pressure and both tilts
            pen.pressure = if down { (at.pressure * 1024.0).round() as u32 } else { 0 };
            (pen.tiltX, pen.tiltY) = at.tilt;
            let mut info: POINTER_TYPE_INFO = std::mem::zeroed();
            info.r#type = PEN;
            info.Anonymous.penInfo = pen;
            inject(device, &info, 1);
        }
    }
}

impl Device for Windows {
    fn pointer(&mut self, x: f64, y: f64) {
        let whole = |share: f64| (share * 65535.0).round() as i32;
        mouse(0x0001 | 0x8000 | 0x4000, whole(x), whole(y), 0); // move, absolute, over all monitors
    }

    fn button(&mut self, button: u8, down: bool) {
        let (press, lift) = BUTTONS[button as usize];
        mouse(if down { press } else { lift }, 0, 0, 0);
    }

    fn scroll(&mut self, dx: i32, dy: i32) {
        if dy != 0 {
            mouse(0x0800, 0, 0, dy * 120);
        }
        if dx != 0 {
            mouse(0x1000, 0, 0, dx * 120);
        }
    }

    fn key(&mut self, key: Key, down: bool) {
        keyboard(key.scan, SCAN | if key.extended { EXTENDED } else { 0 } | if down { 0 } else { RELEASE });
        if [29, 56, 97, 100, 125, 126].contains(&key.linux) { // Ctrl, Alt and the Windows key, left and right
            self.modifiers.retain(|other| *other != key.linux);
            if down {
                self.modifiers.push(key.linux);
            }
        }
    }

    fn text(&mut self, text: &str) {
        for unit in text.replace('\n', "\r").encode_utf16() {
            // Shortcuts such as Ctrl+C need the real key: programs ignore a modifier held over a unicode event.
            // SAFETY: both only take and return numbers.
            let key = if self.modifiers.is_empty() { -1 } else { unsafe { VkKeyScanW(unit) } };
            if (0..0x200).contains(&key) { // no modifier (0) or Shift (1) in the high byte; -1 if the layout lacks it
                let scan = unsafe { MapVirtualKeyW(key as u32 & 0xFF, 0) } as u16;
                let shift = key & 0x100 != 0;
                if shift {
                    keyboard(0x2A, SCAN);
                }
                keyboard(scan, SCAN);
                keyboard(scan, SCAN | RELEASE);
                if shift {
                    keyboard(0x2A, SCAN | RELEASE);
                }
            } else {
                keyboard(unit, UNICODE);
                keyboard(unit, UNICODE | RELEASE);
            }
        }
    }

    fn touch(&mut self, fingers: &[Finger], slot: u8, phase: Phase) {
        if phase == Phase::Up {
            frame(fingers, None); // Windows rejects a lift anywhere but where the finger was last
        }
        frame(fingers, Some((slot, phase)));
        self.keeper.unpark();
    }

    fn pen(&mut self, ink: Option<Ink>, before: Option<Ink>) {
        if self.stylus.is_some() {
            self.keeper.unpark();
            return self.ink(ink, before);
        }
        if let Some(ink) = ink { // then it is a mouse
            self.pointer(ink.x, ink.y);
        }
        let [was, now] = [before, ink].map(|ink| ink.is_some_and(|ink| ink.down));
        if was != now {
            self.button(0, now);
        }
    }

    fn repeat(&mut self, fingers: &[Finger], ink: Option<Ink>) {
        if !fingers.is_empty() {
            frame(fingers, None);
        }
        if ink.is_some() {
            self.ink(ink, ink);
        }
    }
}
