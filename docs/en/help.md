## Connect a device
1. On the computer, start Commander and click **Share a screen**.
2. On the other device, scan the code in the host app, or open the guest address it shows and type the PIN.
3. Click **Accept** in the host app. A paired device connects without asking next time. **Allow once** lets it in until it disconnects.

## Control by touch
With **Touch** set to **touchscreen** (in **Menu**), your fingers act as a touch screen on the computer: up to ten, so pinch and the desktop's own gestures work.

With **mouse** or **trackpad**: drag moves the pointer, tap clicks, hold then lift right-clicks, hold then drag drags, two fingers scroll, two-finger tap opens the keyboard.

While the on-screen keyboard is open, a bar at the top has Esc, Tab, Ctrl, Alt, Win, the arrows and F1 to F12. Ctrl, Alt and Win stay down until the next key, so Ctrl then `c` copies.

`Alt+Shift` hands the keyboard and mouse back to your device, and again to the computer.

**Menu** also has: **Turn to fill the screen**, for a wide picture on an upright phone. **Keys to stop control**, to choose the keys. **Mouse works as**, to send a real mouse as a finger. **Pen**, where **pen with pressure** sends pressure and tilt to drawing programs.

## The device cannot connect
- Both devices must be on the same network. On a cable instead, see **Use a USB cable**.
- No shared network: click **Wi-Fi hotspot** in the host app, turn the hotspot on and connect the device to it.
- With **Encrypted**, pair with the address ending in `.local`: it stays the same on Wi-Fi, cable and hotspot, so you pair once. Some older devices cannot find such names.
- Allow TCP port 8080 and UDP port 47811 through the computer's firewall.
- After several wrong PINs, press **New PIN** in the host app.
- **Let devices connect** is off in the host app: no device can connect until it is on again.

## Use a USB cable
- **Android:** turn on **USB debugging** in the phone's developer options. In the host app turn on **USB cable (Android)**, plug in the phone and allow this computer on it. The Commander app opens by itself, or the browser if the app is not installed.
- The computer needs `adb`: `sudo apt install adb` on Debian and Ubuntu, elsewhere Google's Android platform tools.
- Keep Wi-Fi or mobile data on at the phone and the computer on some network. They need not be on the same one, and the picture still goes through the cable. With no network at all, use USB tethering.
- A phone with USB debugging on obeys the computers you allowed. Turn it off when you no longer need it.
- **iPhone and iPad:** turn on **Personal Hotspot** and plug in the cable.

## Touch, mouse or typing does nothing
- Check **Allow mouse and touch** and **Allow typing** for the device in the host app.
- Typing needs **Encrypted** (`--encrypt`).
- On Linux, click **Allow remote control** in the host app and enter the administrator password. Once is enough. From then on any program you run can fake input. To undo it, delete `/etc/udev/rules.d/60-commander-uinput.rules` and restart.
- On Wayland with several monitors, set which monitor the touch screen covers in the system's display settings, or choose **mouse**.

## Picture is slow or blurry
- Use a USB cable or 5 GHz Wi-Fi close to the router.
- Lower **Resolution** or **Frame rate** in **Menu**, or raise **Quality** if the network allows.
- **as this screen** under **Resolution** sends no more pixels than the device can show.
- **Frame rate** goes up to 120, as far as the browser and both screens manage it. The host app can set a highest frame rate and quality for each device.

## Extend instead of mirror
Click **Add virtual monitor** in the host app, then share that monitor.
- **KDE:** install `krfb` first.
- **GNOME, Sway and Hyprland:** nothing to install on most systems.
- **Windows:** the first time, click **Set up virtual monitors**. It downloads the Virtual Display Driver project's setup program from GitHub and opens it. Install the driver there, then go back to the host app.
- **Mac and other desktops:** add a monitor with your system or a virtual display program.

## Where your data is
The computer keeps paired devices and settings in the `.commander` folder of your home folder. Each browser or app keeps its own pairing. **Settings** can delete them, and export and import the settings. Pairings are never exported.
