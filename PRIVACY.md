# Privacy

Commander has no accounts, no ads and no telemetry. The developers receive nothing from it.

## What travels on your network
The picture, sound, touches and typing go directly between your computer and your devices. No server outside your computer is used.

When a device searches for hosts, the computer answers with its name, port and whether it uses encryption. The computer sees the device's name and network address.

Without encryption (`--encrypt`), the PIN and the pairing token cross your network unencrypted.

## What is stored
- **Computer:** paired devices (name and a hash of each token), the encryption certificate and key, and window settings, in the `.commander` folder of your home folder. The host app keeps display settings in its browser.
- **Guest browser:** the pairing token, the device name and your settings.
- **Android apps:** the last host address, trusted certificate fingerprints, your settings and the pairing. Nothing is backed up to the cloud.

## Connections to the internet
These happen only if you ask for them:
- **Update check** (off unless you turn it on, or press the button) and the **Changelog** page ask GitHub for the list of releases. GitHub sees your network address.
- **Set up virtual monitors** (Windows) downloads the Virtual Display Driver setup program from GitHub. GitHub sees your network address.
- **Report a bug** opens a prefilled GitHub issue with the version, the kind of system and the kind of error. Nothing is sent until you submit it.
- Links to the repository, developers and support pages open those sites.

## Permissions
- **Screen capture** (computer): the browser asks each time you share.
- **Microphone** (Linux, only with **Send sound**): used to capture what the speakers play, not your microphone. To find that source, the browser opens the default microphone for a moment and closes it unused.
- **Camera** (Android): only while you scan a pairing code.
- **Notifications** (Android): shows that a connection stays open in the background.
- Android also lets the apps use the network, keep the processor awake and run that connection in the background.

## Deleting it
**Settings**, then **Clear data**, deletes what a browser or app keeps. Stop the server first. Removing the `.commander` folder deletes what the computer keeps. **Forget** in the host app ends a device's pairing.
