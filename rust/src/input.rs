//! Mouse, keyboard, multi-touch and pen. What a guest sends is checked here, then linux.rs or windows.rs injects it.
use crate::system::lock;
use serde_json::Value;
use std::collections::HashMap;
use std::sync::Mutex;

#[cfg(target_os = "linux")]
pub mod linux;
#[cfg(target_os = "linux")]
use linux as os;
#[cfg(windows)]
mod windows;
#[cfg(windows)]
use windows as os;

/// KeyboardEvent.code names, in Linux keycode order starting at 1. Keys up to 88 have the same
/// number as their Windows scan code.
const MAIN: &str = "Escape Digit1 Digit2 Digit3 Digit4 Digit5 Digit6 Digit7 Digit8 Digit9 Digit0 Minus Equal \
    Backspace Tab KeyQ KeyW KeyE KeyR KeyT KeyY KeyU KeyI KeyO KeyP BracketLeft BracketRight \
    Enter ControlLeft KeyA KeyS KeyD KeyF KeyG KeyH KeyJ KeyK KeyL Semicolon Quote Backquote \
    ShiftLeft Backslash KeyZ KeyX KeyC KeyV KeyB KeyN KeyM Comma Period Slash ShiftRight \
    NumpadMultiply AltLeft Space CapsLock F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 NumLock ScrollLock \
    Numpad7 Numpad8 Numpad9 NumpadSubtract Numpad4 Numpad5 Numpad6 NumpadAdd Numpad1 Numpad2 \
    Numpad3 Numpad0 NumpadDecimal";
/// Name, Linux keycode, Windows scan code. These need the "extended key" flag on Windows.
const EXTENDED: [(&str, u16, u16); 18] = [
    ("NumpadEnter", 96, 0x1C), ("ControlRight", 97, 0x1D), ("NumpadDivide", 98, 0x35), ("PrintScreen", 99, 0x37),
    ("AltRight", 100, 0x38), ("Home", 102, 0x47), ("ArrowUp", 103, 0x48), ("PageUp", 104, 0x49), ("ArrowLeft", 105, 0x4B),
    ("ArrowRight", 106, 0x4D), ("End", 107, 0x4F), ("ArrowDown", 108, 0x50), ("PageDown", 109, 0x51), ("Insert", 110, 0x52),
    ("Delete", 111, 0x53), ("MetaLeft", 125, 0x5B), ("MetaRight", 126, 0x5C), ("ContextMenu", 127, 0x5D)];

#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Key {
    pub linux: u16,
    pub scan: u16,
    pub extended: bool,
}

fn key(name: &str) -> Option<Key> {
    if let Some(&(_, linux, scan)) = EXTENDED.iter().find(|key| key.0 == name) {
        return Some(Key { linux, scan, extended: true });
    }
    let others = [("IntlBackslash", 86), ("F11", 87), ("F12", 88)];
    let code = others.iter().find(|key| key.0 == name).map(|key| key.1)
        .or_else(|| MAIN.split(' ').position(|main| main == name).map(|at| at as u16 + 1))?;
    Some(Key { linux: code, scan: code, extended: false })
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Phase {
    Down,
    Move,
    Up,
}

/// A finger: its slot, x and y.
pub type Finger = (u8, f64, f64);

#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Ink {
    pub x: f64,
    pub y: f64,
    pub pressure: f64, // 0..1
    pub tilt: (i32, i32), // degrees
    pub down: bool,
    pub side: bool, // the button on the side
}

/// What an operating system can do. Positions are 0..1. A guest's own touchscreen only has the last ones.
pub trait Device: Send {
    fn pointer(&mut self, _x: f64, _y: f64) {}
    /// The number is the browser's: left, middle, right.
    fn button(&mut self, _button: u8, _down: bool) {}
    fn scroll(&mut self, _dx: i32, _dy: i32) {}
    fn key(&mut self, _key: Key, _down: bool) {}
    fn text(&mut self, _text: &str) {}
    /// `fingers` are all that are down, with the one that changed.
    fn touch(&mut self, fingers: &[Finger], slot: u8, phase: Phase);
    /// None: the pen is out of range.
    fn pen(&mut self, ink: Option<Ink>, before: Option<Ink>);
    /// Windows wants held fingers and pens repeated.
    #[cfg_attr(not(windows), allow(dead_code))]
    fn repeat(&mut self, _fingers: &[Finger], _ink: Option<Ink>) {}
}

pub struct Input {
    device: Box<dyn Device>,
    fingers: Vec<Finger>,
    ink: Option<Ink>,
    screens: HashMap<String, Input>, // the name of a guest's own monitor -> what touches only that
}

/// None: this computer only shows its screen, unless the user allows it later.
pub static INPUT: Mutex<Option<Input>> = Mutex::new(None);

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Held {
    Key(Key),
    Button(u8),
}

impl Input {
    #[cfg_attr(not(any(target_os = "linux", windows)), allow(dead_code))]
    pub fn new(device: Box<dyn Device>) -> Self {
        Self { device, fingers: Vec::new(), ink: None, screens: HashMap::new() }
    }

    /// `down`: Some(true) to press, Some(false) to lift, None to slide a finger that is already down.
    fn touch(&mut self, slot: u8, x: f64, y: f64, down: Option<bool>) {
        let at = self.fingers.iter().position(|finger| finger.0 == slot);
        let phase = match (at, down) {
            (None, Some(true)) => Phase::Down,
            (None, _) => return, // a move that arrived before its press or after its lift
            (Some(_), Some(false)) => Phase::Up,
            (Some(_), _) => Phase::Move,
        };
        let at = at.unwrap_or_else(|| {
            self.fingers.push((slot, x, y));
            self.fingers.len() - 1
        });
        self.fingers[at] = (slot, x, y);
        self.device.touch(&self.fingers, slot, phase);
        if phase == Phase::Up {
            self.fingers.remove(at);
        }
    }

    fn pen(&mut self, ink: Option<Ink>) {
        let before = std::mem::replace(&mut self.ink, ink);
        if ink.is_some() || before.is_some() {
            self.device.pen(ink, before);
        }
    }

    fn press(&mut self, what: Held, down: bool, held: &mut Vec<Held>) {
        match what {
            Held::Key(key) => self.device.key(key, down),
            Held::Button(button) => self.device.button(button, down),
        }
        held.retain(|other| *other != what);
        if down {
            held.push(what);
        }
    }

    /// Nothing stays down after the host app is gone, however it went.
    pub fn release(&mut self, held: &mut Vec<Held>) {
        for what in std::mem::take(held) {
            self.press(what, false, held);
        }
        for (slot, x, y) in self.fingers.clone() {
            self.touch(slot, x, y, Some(false));
        }
        self.pen(None);
        self.screens.values_mut().for_each(|screen| screen.release(&mut Vec::new()));
    }

    /// Check one event from a guest, then inject it. Keys are accepted only if `keyboard` is true.
    /// `held` collects what is down, for release(). None: the event is not a proper one.
    pub fn apply(&mut self, event: &Value, keyboard: bool, held: &mut Vec<Held>) -> Option<()> {
        let share = |name: &str| event[name].as_f64().map(|n| n.clamp(0.0, 1.0));
        let whole = |name: &str, most: i32| event[name].as_f64().map(|n| n.clamp(-most as f64, most as f64) as i32);
        let is = |name: &str| event[name].as_bool();
        if let Some(name) = event["screen"].as_str().filter(|name| !name.is_empty()) {
            let mut event = event.clone();
            event["screen"].take();
            return self.screens.get_mut(name)?.apply(&event, false, &mut Vec::new());
        }
        match event["t"].as_str()? {
            "scroll" => self.device.scroll(whole("dx", 20)?, whole("dy", 20)?),
            "key" if keyboard => self.press(Held::Key(key(event["code"].as_str()?)?), is("down")?, held),
            "text" if keyboard => self.device.text(&event["text"].as_str()?.chars().take(1000).collect::<String>()),
            "key" | "text" => {}
            kind @ ("touch" | "slide") => {
                let slot = event["i"].as_u64().filter(|slot| *slot < 10)? as u8;
                let down = if kind == "touch" { Some(is("down")?) } else { None };
                self.touch(slot, share("x")?, share("y")?, down);
            }
            kind @ ("pen" | "stroke") => {
                // A stroke leaves the tip as it is.
                let down = if kind == "pen" { is("down")? } else { self.ink.is_some_and(|ink| ink.down) };
                self.pen(Some(Ink { x: share("x")?, y: share("y")?, pressure: share("p")?,
                                    tilt: (whole("tx", 90)?, whole("ty", 90)?), down, side: is("side")? }));
            }
            "penaway" => self.pen(None),
            kind => {
                self.device.pointer(share("x")?, share("y")?);
                if kind == "down" || kind == "up" {
                    let button = event["b"].as_u64().filter(|button| *button < 3)? as u8;
                    self.press(Held::Button(button), kind == "down", held);
                }
            }
        }
        Some(())
    }
}

/// What the desktop can do, for INPUT, and the message for the host app.
pub fn open() -> (Option<Input>, String) {
    #[cfg(any(target_os = "linux", windows))]
    return match os::open() {
        Ok(device) => (Some(Input::new(Box::new(device))), "Remote control: on".into()),
        Err(error) => {
            let error = error.to_string();
            let reason = error.split(" (os error").next().unwrap_or_default(); // the number says nothing new
            (None, format!("View only: cannot open /dev/uinput ({reason}). See README."))
        }
    };
    #[cfg(not(any(target_os = "linux", windows)))]
    (None, "View only: remote control is not supported on this OS".into())
}

/// KDE: a touchscreen and a pen that only touch this monitor. Whether that worked.
pub fn own_screen(monitor: &str, on: bool) -> bool {
    if let Some(input) = lock(&INPUT).as_mut()
        && let Some(mut old) = input.screens.remove(monitor) {
        old.release(&mut Vec::new());
    }
    #[cfg(target_os = "linux")]
    if on && lock(&INPUT).is_some() { // not while it is locked: KDE takes a moment
        match os::own_screen(monitor) {
            Ok(device) => if let Some(input) = lock(&INPUT).as_mut() {
                input.screens.insert(monitor.into(), Input::new(Box::new(device)));
            },
            Err(error) => crate::system::say(&format!("Could not add a touchscreen: {error}")),
        }
    }
    !on || lock(&INPUT).as_ref().is_some_and(|input| input.screens.contains_key(monitor))
}

/// Linux: ask for the administrator's password once. Whether it is allowed now.
pub fn allow() -> bool {
    #[cfg(target_os = "linux")]
    if lock(&INPUT).is_none() && os::ask() {
        for _ in 0..10 { // the access arrives a moment later
            if let (Some(input), _) = open() {
                *lock(&INPUT) = Some(input);
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(300));
        }
    }
    lock(&INPUT).is_some()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::sync::Arc;

    #[derive(Clone, Default)]
    struct Fake(Arc<Mutex<Vec<String>>>);

    impl Fake {
        fn note(&self, text: String) {
            lock(&self.0).push(text);
        }
    }

    impl Device for Fake {
        fn pointer(&mut self, x: f64, y: f64) { self.note(format!("move {x} {y}")) }
        fn button(&mut self, button: u8, down: bool) { self.note(format!("button {button} {down}")) }
        fn scroll(&mut self, dx: i32, dy: i32) { self.note(format!("scroll {dx} {dy}")) }
        fn key(&mut self, key: Key, down: bool) { self.note(format!("key {} {down}", key.linux)) }
        fn text(&mut self, text: &str) { self.note(format!("text {}", text.len())) }
        fn touch(&mut self, fingers: &[Finger], slot: u8, phase: Phase) { self.note(format!("touch {slot} {phase:?} {}", fingers.len())) }
        fn pen(&mut self, ink: Option<Ink>, before: Option<Ink>) {
            let tip = |ink: Option<Ink>| ink.map(|ink| (ink.y, ink.tilt.0, ink.down));
            self.note(format!("pen {:?} {:?}", tip(ink), tip(before)));
        }
    }

    /// What reaches the device when these events come and then the host app goes.
    fn seen(keyboard: bool, events: &[Value]) -> Vec<String> {
        let (fake, mut held) = (Fake::default(), Vec::new());
        let mut input = Input::new(Box::new(fake.clone()));
        for event in events {
            input.apply(event, keyboard, &mut held);
        }
        input.release(&mut held);
        assert!(held.is_empty() && input.fingers.is_empty() && input.ink.is_none());
        lock(&fake.0).clone()
    }

    #[test]
    fn checks_and_releases() {
        // The same cases as in test.py: values are clamped, a bad event is skipped, the button comes up at the end.
        assert_eq!(seen(false, &[json!({"t": "scroll"}), json!({"t": "scroll", "dx": 0, "dy": 99}), json!({"t": "down", "b": 0, "x": 2, "y": -1})]),
                   ["scroll 0 20", "move 1 0", "button 0 true", "button 0 false"]);
        let typing = [json!({"t": "key", "code": "KeyA", "down": true}), json!({"t": "text", "text": "x".repeat(2000)}),
                      json!({"t": "key", "code": "Nothing", "down": true}), json!([]), json!({"t": 1})];
        assert!(seen(false, &typing).is_empty());
        assert_eq!(seen(true, &typing), ["key 30 true", "text 1000", "key 30 false"]);
    }

    #[test]
    fn fingers() {
        let touch = |t: &str, i: i32, down: bool| json!({"t": t, "i": i, "x": 2, "y": 0.5, "down": down});
        assert_eq!(seen(false, &[touch("slide", 0, true), touch("touch", 0, false), touch("touch", 0, true), touch("touch", 1, true),
                                 touch("slide", 0, true), touch("touch", 0, false), touch("slide", 0, true), touch("touch", 10, true), touch("touch", -1, true)]),
                   ["touch 0 Down 1", "touch 1 Down 2", "touch 0 Move 2", "touch 0 Up 2", "touch 1 Up 1"]);
    }

    #[test]
    fn a_monitor_of_its_own() {
        let (main, own, mut held) = (Fake::default(), Fake::default(), Vec::new());
        let mut input = Input::new(Box::new(main.clone()));
        input.screens.insert("two".into(), Input::new(Box::new(own.clone())));
        for screen in [json!("two"), json!("gone"), json!(null)] {
            input.apply(&json!({"t": "touch", "i": 0, "x": 0, "y": 0, "down": true, "screen": screen}), false, &mut held);
        }
        input.release(&mut held);
        assert_eq!(*lock(&own.0), ["touch 0 Down 1", "touch 0 Up 1"]);
        assert_eq!(*lock(&main.0), ["touch 0 Down 1", "touch 0 Up 1"]);
    }

    #[test]
    fn pen() {
        let stroke = |t: &str, down: bool| json!({"t": t, "x": 0.5, "y": 2, "p": 0, "tx": -200, "ty": 30, "side": false, "down": down});
        assert_eq!(seen(false, &[stroke("stroke", true), stroke("pen", true), stroke("stroke", false)]),
                   ["pen Some((1.0, -90, false)) None", "pen Some((1.0, -90, true)) Some((1.0, -90, false))",
                    "pen Some((1.0, -90, true)) Some((1.0, -90, true))", "pen None Some((1.0, -90, true))"]);
    }

    #[test]
    fn keys() {
        let codes = ["Escape", "KeyA", "NumpadDecimal", "IntlBackslash", "F12"].map(|name| key(name).unwrap().linux);
        assert_eq!(codes, [1, 30, 83, 86, 88]);
        assert_eq!(key("ArrowUp"), Some(Key { linux: 103, scan: 0x48, extended: true }));
        assert_eq!(key(""), None);
    }
}
