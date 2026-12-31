## Connect a device
1. On the computer, start Commander and click **Share a screen**.
2. On the other device, scan the code in the host app, or open the guest address it shows and type the PIN.
3. Click **Accept** in the window that appears on the computer, or in the host app. A paired device connects without asking next time. **Allow once**, in the host app, lets it in until it disconnects.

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
- With several monitors on KDE, touch goes to the one you share. If two have the same size, choose it under **Touch lands on**, after **List screens**.
- On other Wayland desktops with several monitors, set which monitor the touch screen covers in the system's display settings, or choose **mouse**.

## Picture is slow or blurry
- Use a USB cable or 5 GHz Wi-Fi close to the router.
- Lower **Resolution** or **Frame rate** in **Menu**, or raise **Quality** if the network allows.
- **Resolution** is normally **as this screen**: it sends no more pixels than the device can show.
- **Frame rate** goes from 5 to 240. **As this screen** follows the device. In the host app, **Frame rate** under **Screen** sets the most for all devices, and each device has a highest frame rate and quality of its own. If the picture stutters, choose 60 or less.

## Compress on the graphics chip
On Linux with KDE, GNOME or another Wayland desktop, the graphics chip can compress the picture. The processor then has far less to do, and the picture is sharper. The delay stays about the same.

It needs a chip that encodes VP8, VP9 or AV1:

- **Intel:** processors from the 7th generation on, and Arc.
- **AMD:** Radeon RX 7000 and newer, and processors with such graphics.
- **NVIDIA and all others:** not by itself, see **Where to get H.264, H.265 and NVENC**. The processor compresses, and everything else works the same.

On Ubuntu 26.04, install this on any computer. Only Intel needs the last package:
`sudo apt install python3-gi gstreamer1.0-pipewire gstreamer1.0-nice gstreamer1.0-plugins-bad gir1.2-gst-plugins-bad-1.0 intel-media-va-driver-non-free`

Start Commander again. If it works, **Encoder** under **Screen** says **Automatic**, and the chip is in use from the next time you share. There is no preview then. Commander’s own encoders only make VP8, VP9 and AV1, whose makers ask no royalties. The Intel driver costs nothing, but parts of it are not open source. If anything is missing, the browser compresses as before.

## Use your own encoder
On the same Linux desktops, you can choose what compresses the picture under **Screen**, **Encoder**, and add encoders of your own. **Add your own…** opens the folder `~/.commander/encoders`. Each file there that ends in `.json` describes one encoder from GStreamer:
```
{
 "name": "VP9 (libvpx)",
 "codec": "VP9",
 "encoder": "vp9enc name=encoder deadline=1 cpu-used=9 row-mt=true lag-in-frames=0 end-usage=cbr keyframe-max-dist=1024",
 "format": "I420",
 "bitrate": "target-bitrate",
 "unit": 1
}
```

- `codec`: `VP8`, `VP9`, `AV1`, `H264` or `H265`.
- `encoder`: the GStreamer elements, as `gst-launch-1.0` takes them. The one that compresses needs `name=encoder`. A list of several means: the first that works. Set it to a constant bitrate and no delay, with as few whole pictures as possible.
- `format`: the kind of picture it takes. Without it, `NV12`.
- `bitrate`: the setting that Commander changes to suit the network. Without it, `bitrate`. `unit` is how many bits per second it counts in. Without it, 1000.
- `max_mbps`: never ask it for more than this. `buffer`: a setting that should hold an eighth of a second of the bitrate.
- `graphics_memory`: `true` if it takes pictures in VA-API graphics memory. `plain_format`: what to use instead of `format` for pictures that are not in graphics memory.

Come back to the host app: it tries new files at once, and says what is wrong if one does not work. You can swap encoders while sharing. A device that cannot show the format gets VP8 instead. A file with the same name as one of Commander’s own, such as `intel-vp8.json`, replaces it.

**VP8 (Commander, experimental)** in the same list is an encoder written for Commander, for desktops: what stands still costs next to nothing, and what scrolls or is dragged stays sharp at a low bitrate. It works on the processor, so it needs no special chip, but it uses more of the processor than a graphics chip does. For film and games, the chip is the better choice. Automatic never picks it.

An encoder file can do anything that GStreamer can, including reading and writing your files, so only use files that you trust. H.264 and H.265 can cost license fees. Commander brings no encoder for them: whether you may use yours is up to you to check.

## Where to get H.264, H.265 and NVENC
Commander brings none of these. The **Setup** page has an **Add** button for each: it writes a small file in the folder above and chooses it, as Automatic never does. What you need for them:

- **NVENC (H.264 and H.265 on NVIDIA, alone or beside another graphics chip):** it is part of NVIDIA’s own driver. On Ubuntu that is `libnvidia-encode-` and the number of your driver, on Fedora `xorg-x11-drv-nvidia-cuda` from [RPM Fusion](https://rpmfusion.org/Howto/NVIDIA), on Arch `nvidia-utils`. [NVIDIA’s list](https://developer.nvidia.com/video-encode-decode-support-matrix) says which cards have it.
- **H.264 and H.265 on Intel and AMD graphics:** on Ubuntu `intel-media-va-driver-non-free` for Intel and `mesa-va-drivers` for AMD, on Fedora `intel-media-driver` and `mesa-va-drivers-freeworld` from [RPM Fusion](https://rpmfusion.org/Howto/Multimedia).
- **H.264 on the processor (x264):** `gstreamer1.0-plugins-ugly` on Ubuntu, `gst-plugins-ugly` on Arch.

All of them also need the packages listed under **Compress on the graphics chip**. Start Commander again after you installed something. Few browsers show H.265, and those that do not get VP8 if this computer has a working encoder for it.

## Extend instead of mirror
Turn on **Its own monitor** beside the device. The computer gains a monitor of that device's size, which comes when it connects and goes when it leaves. Turn it off to mirror again. On KDE, tick **Allow restoring** when the desktop asks, and it asks only once. If the browser films the screen, it asks each time which monitor to show: click **Start its monitor**. That monitor waits five minutes for a device that left.

To add a monitor yourself instead: click **Add virtual monitor** in the host app, then share that monitor.
- **KDE:** install `krfb` first.
- **GNOME, Sway and Hyprland:** nothing to install on most systems.
- **Windows:** the first time, click **Set up virtual monitors**. It downloads the Virtual Display Driver project's setup program from GitHub and opens it. Install the driver there, then go back to the host app.
- **Mac and other desktops:** add a monitor with your system or a virtual display program.

## Where your data is
The computer keeps paired devices and settings in the `.commander` folder of your home folder. Each browser or app keeps its own pairing. **Settings** can delete them, and export and import the settings. Pairings are never exported.
