<img src="assets/icon.svg" width="64" height="64" alt="">

# Commander

Use a phone, tablet or laptop as a second screen for your computer, over your local network. A free alternative to Spacedesk.

## Host

Needs Python 3 and Chrome, Chromium or Edge.

```sh
python3 host.py                  # Windows: python host.py
```

This opens the server control window: **Start**, **Stop**, **Open host app** and the server's output. Closing it stops the server. It needs Tk (Debian/Ubuntu: `python3-tk`). Without a window, run `python3 server.py --encrypt` instead. The options below work with both, for example `python3 host.py --extend 1920x1080`.

![Server control window](screenshots/server-control.png)

The host app opens in its own window. Click **Share a screen** and pick a screen.

| Option | Effect |
|-|-|
| `--encrypt` | HTTPS for guests. Required for typing from a guest. Needs the `openssl` program (on Windows it comes with Git). |
| `--extend 1920x1080` | adds a virtual monitor (KDE only), repeat for more |
| `--port 8080` | guest port |
| `--close-delay 35` | seconds a guest that stopped responding is kept |
| `--autostart on` / `off` | start at login with the other options given. Sharing a screen still needs a click. |
| `--no-app` | print a link instead of opening the window |

If guests cannot connect, allow TCP port 8080 and UDP port 47811 (discovery) through the firewall.

### Host app

| Control | Effect |
|-|-|
| Accept / Reject | pairs a new device, or refuses it |
| Disconnect / Connect | stops or resumes streaming; the device stays paired |
| Forget | unpairs; the device needs the PIN and Accept again |
| New PIN | replaces the PIN and lifts wrong-PIN lockouts |
| Send sound | also sends what the computer plays (set before sharing) |
| Touch lands on | the monitor you shared; click **List screens** first |
| Display settings | your system's dialog for extend, duplicate, arrangement and primary display |
| Add virtual monitor | a new monitor to extend onto (KDE only) |
| Stop server | stops the server and closes this window; guests reconnect when it starts again |

Each paired device also has its own **Display settings**:

- **Share another screen with it**, so several devices act as separate monitors.
- **Allow control**, and which monitor its touch lands on.
- **Video wall**: the part of the picture it shows (left, top, width, height in %), rotation, flip, brightness and contrast. For a 2×2 wall give four devices 50 × 50 at (0,0), (50,0), (0,50) and (50,50).

## Guest

Pick a found host, or type the guest address shown in the host app. The first time, enter the PIN and accept the request on the host. After that the device connects without either.

**Or scan the QR code** in the host app, which holds the address and PIN; you still accept the request on the host. A phone's camera app opens it in the browser (with `--encrypt` the browser first warns about the host's own certificate). The Material 3 Android app has its own **Scan** button: the code also carries the certificate fingerprint, so it connects without asking you to compare it. The classic Android app and `guest.py` cannot scan.

- **Android:** install `android/commander-guest.apk` (see below). Android asks you to allow installing from this source. Keep Android System WebView up to date: with a very old one (version 83 on Android 11) the app connects but shows no picture.
- **Windows and Linux:** `python3 guest.py`. Needs this folder, Tk (Debian/Ubuntu: `python3-tk`) and Chrome, Chromium or Edge.
- **Anything else, including iOS:** open `http://<guest address>` in a browser. With `--encrypt` the browser warns about the host's own certificate; compare its fingerprint with the host app before accepting.

| Pairing | Connected | Menu |
|-|-|-|
| ![Pairing](screenshots/guest-web-pair.png) | ![Live](screenshots/guest-web-live.png) | ![Menu](screenshots/guest-web-menu.png) |

### Background connection

A guest that is hidden or minimized stays connected. The host pauses its video, sound keeps playing, and the picture returns at once.

- **Android:** **Stay connected in background** (on by default) shows a notification with a **Disconnect** button. Swiping the app away disconnects.
- **Windows and Linux:** with **Stay connected in background** ticked, closing the guest control window only minimizes it.

Both guest apps can connect automatically and remember the host's certificate the first time, warning if it changes.

### Controls

A touch screen on the guest works as a touch screen on the host: up to ten fingers, so pinch, rotate and the desktop's own gestures work. Long-press and edge gestures do whatever the host does with a real touch screen. Open the keyboard from **Menu**.

With **Touch** set to **mouse** or **trackpad** in the menu, fingers drive the pointer instead:

| On the guest | On the host |
|-|-|
| drag | move the pointer |
| tap | left click |
| hold, then lift | right click |
| hold, then drag | drag (move a window) |
| two fingers | scroll |
| two-finger tap, or **Keyboard** | on-screen keyboard |
| real mouse, pen, keyboard | the same, pen as a pointer |
| Alt+Shift | stop or resume control |

**Menu** (top right) has sound, full screen, disconnect, touchscreen, mouse or trackpad touch, frame rate, quality, resolution, encoding, and switches for touch and mouse, pen and keyboard.

### Lowest latency

- Connect by USB tethering, or 5 GHz Wi-Fi close to the router.
- Run the host with `--encrypt`: browsers only deliver input immediately over HTTPS, otherwise once per screen refresh.
- The Android app keeps the Wi-Fi radio out of power saving while connected (Android 10+).
- On slow devices lower **Resolution**, keep **Encoding** automatic.

### USB cable

Turn on **USB tethering** on the phone (or Personal Hotspot with a cable on iPhone). The host gets a new address, shown in the host app after reopening it, and discovery finds it.

### Build the Android app

Needs a JDK 17 or newer, `zip`, and an Android SDK with build-tools and one platform.

```sh
ANDROID_HOME=~/Android/Sdk ./android/build.sh
```

The APK is signed with a key created in `~/.commander/android.keystore`. Keep it: Android refuses updates signed with another one.

#### Material 3 Expressive variant

`android-modern/` is the same app built with Gradle and Material 3 Expressive: it targets Android 15, draws edge to edge, and asks about a host's certificate in a bottom sheet with the fingerprint laid out for comparing. It installs beside the classic app as "Commander M3" and pairs separately. It is about 1.6 MB, the classic app well under 0.1 MB.

```sh
cd android-modern
ANDROID_HOME=~/Android/Sdk ./gradlew assembleRelease   # needs a JDK 17 or newer
```

The APK is `build/outputs/apk/release/commander-guest-m3-release.apk`. The first build downloads Gradle, the libraries and SDK platform 36, and it signs with the classic app's key, so build that one once first (without the key the APK is unsigned).

## Extend instead of mirror

Sharing an existing screen mirrors it. To extend, add a virtual monitor and share that one.

- **KDE Plasma (Wayland):** install `krfb`, then use `--extend` or **Add virtual monitor**.
- **Windows:** install [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver), then arrange the new screen in Display settings.
- **Sway:** `swaymsg create_output`
- **Hyprland:** `hyprctl output create headless`

## Remote control on Linux

Linux only lets root create input devices. To allow your user until the next reboot:

```sh
sudo setfacl -m u:$USER:rw /dev/uinput
```

This lets any program running as you fake mouse and keyboard input. Without it, Commander is view only.

## Compared with Spacedesk

Not matched:

| Spacedesk | Commander |
|-|-|
| its own display driver on Windows and macOS | virtual monitors come from KDE or third-party tools |
| a new display appears by itself at the viewer's size and orientation | you add the monitor and pick it in the share dialog |
| macOS host | view only, untested |
| native iOS app | browser |
| touch lands on the right monitor by itself | with several monitors on Wayland, the desktop decides which one the touch screen covers: set it in the display settings, or use **mouse** |
| pen input | pen moves and clicks; no pressure or tilt |
| direct USB cable connection | USB tethering |
| app store releases (Google, Apple, Microsoft, Amazon) | you build or sideload |

## Security

Use it on a network you trust.

- **Without `--encrypt`** the video is encrypted, but the PIN and the token a paired device logs in with travel over plain HTTP. Someone who can read your network traffic could copy the token and connect later without your approval, see the screen and control the mouse.
- **With `--encrypt`** that traffic is encrypted too. It protects you only if you compare the fingerprint the first time.
- A paired device connects without asking. With `--encrypt` it can type on your computer, which amounts to full control of it. **Forget** devices you no longer use.
- The host answers discovery requests with its name.

Paired devices are stored in `~/.commander/devices.json`.

## Test

```sh
python3 test.py
```
