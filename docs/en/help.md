## Connect a device
1. On the computer, start Commander and click **Share a screen**.
2. On the other device, scan the code in the host app, or open the guest address it shows and type the PIN.
3. Click **Accept** in the host app. A paired device connects without asking next time.

## Control by touch
With **Touch** set to **touchscreen** (in **Menu**), your fingers act as a touch screen on the computer: up to ten, so pinch and the desktop's own gestures work.

With **mouse** or **trackpad**: drag moves the pointer, tap clicks, hold then lift right-clicks, hold then drag drags, two fingers scroll, two-finger tap opens the keyboard.

`Alt+Shift` hands the keyboard and mouse back to your device, and again to the computer.

## The device cannot connect
- Both devices must be on the same network. A USB cable works with USB tethering.
- Allow TCP port 8080 and UDP port 47811 through the computer's firewall.
- After several wrong PINs, press **New PIN** in the host app.

## Touch, mouse or typing does nothing
- Check **Allow control** for the device in the host app.
- Typing needs **Encrypted** (`--encrypt`).
- On Linux, input needs access to `/dev/uinput`. Until the next restart: `sudo setfacl -m u:$USER:rw /dev/uinput`. This lets any program you run fake input.
- On Wayland with several monitors, set which monitor the touch screen covers in the system's display settings, or choose **mouse**.

## Picture is slow or blurry
- Use a USB cable or 5 GHz Wi-Fi close to the router.
- Lower **Resolution** or **Frame rate** in **Menu**, or raise **Quality** if the network allows.

## Extend instead of mirror
On KDE, click **Add virtual monitor** in the host app, then share that monitor. Elsewhere, add one with your system or a virtual display driver.

## Where your data is
The computer keeps paired devices and settings in the `.commander` folder of your home folder. Each browser or app keeps its own pairing. **Settings** can export, import and delete them.
