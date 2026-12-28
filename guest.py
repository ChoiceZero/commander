#!/usr/bin/env python3
"""Commander guest app for Windows and Linux: finds hosts and opens one in its own window."""
import base64
import hashlib
import json
import platform
import re
import socket
import ssl
import subprocess
import sys
import time
import tkinter
from tkinter import messagebox, ttk
from urllib.parse import quote

import prefs
import ui
from prefs import t

from server import DATA, DISCOVERY_PORT, autostart, command, find_browser, lan_addresses, private_write

SAVED = DATA / "guest.json"


def parse(address):
    """'192.168.1.5' or 'pc.local:9000' -> (host, port), or None if it is not an address."""
    match = re.fullmatch(r"(?:https?://)?([A-Za-z0-9][A-Za-z0-9.-]*)(?::(\d{1,5}))?/?", address.strip())
    return match and (match[1], int(match[2] or 8080))


def discover(targets=None, wait=1.0):
    """Ask the local networks who is hosting. Returns {address: name}."""
    found = {}
    if targets is None:
        # One broadcast per network too: the default one misses USB tethering.
        targets = ["255.255.255.255"] + [a.rsplit(".", 1)[0] + ".255" for a in lan_addresses()]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in targets:
            try:
                sock.sendto(b"commander?", (target, DISCOVERY_PORT))
            except OSError:
                pass
        end = time.monotonic() + wait
        while (left := end - time.monotonic()) > 0:
            sock.settimeout(left)
            try:
                data, (ip, _) = sock.recvfrom(512)
                reply = json.loads(data)
                if reply["commander"] == 1:
                    found[f"{ip}:{int(reply['port'])}"] = str(reply["name"])[:40]
            except (OSError, ValueError, KeyError, TypeError):
                pass
    return found


def certificate(host, port):
    """The host's certificate as DER, or None if it does not use encryption."""
    try:
        return ssl.PEM_cert_to_DER_cert(ssl.get_server_certificate((host, port), timeout=3))
    except (OSError, ValueError):
        return None


def spki_hash(der):
    """Base64 SHA-256 of the certificate's public key, the form Chrome's pinning flag takes."""
    def end(i):  # (content start, end) of the DER element at i
        start, length = i + 2, der[i + 1]
        if length & 0x80:
            start += length & 0x7F
            length = int.from_bytes(der[i + 2:start], "big")
        return start, start + length

    i = end(end(0)[0])[0]  # into Certificate, then into TBSCertificate
    if der[i] == 0xA0:  # version
        i = end(i)[1]
    for _ in range(5):  # serial, signature algorithm, issuer, validity, subject
        i = end(i)[1]
    return base64.b64encode(hashlib.sha256(der[i:end(i)[1]]).digest()).decode()


def load():
    try:
        return json.loads(SAVED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main():
    saved = load()
    pins = saved.setdefault("pins", {})  # "host:port" -> certificate fingerprint
    window = ui.window(t("tk.guest"))
    process, hosts = None, {}

    ui.header(window, "Commander")
    ttk.Label(window, text=t("tk.found"), style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
    listed = ui.flat(tkinter.Listbox, ui.card(window), width=46, height=3, activestyle="none", font=window.fonts["body"])
    listed.pack(fill="x")
    ttk.Label(window, text=t("tk.address"), style="Muted.TLabel").pack(anchor="w", pady=(10, 4))
    entry = ttk.Entry(window, font=window.fonts["body"])
    entry.pack(fill="x", pady=(0, 10))
    entry.insert(0, saved.get("address", ""))
    options = {}
    switches = ui.card(window)
    for name in ("auto", "full", "boot", "background"):
        options[name] = tkinter.BooleanVar(value=saved.get(name, False))
        ttk.Checkbutton(switches, text=t("tk." + name), variable=options[name], style="Card.Switch.TCheckbutton",
                        command=lambda: remember()).pack(anchor="w")
    status = ttk.Label(window, text=t("tk.notConnected"), style="Muted.TLabel", wraplength=300)

    def remember():
        saved.update({name: value.get() for name, value in options.items()}, address=entry.get().strip())
        private_write(SAVED, json.dumps(saved))
        autostart("commander-guest", command("guest")[1:], saved["boot"])

    def search():
        status["text"] = t("tk.searching")
        window.update_idletasks()
        hosts.clear()
        hosts.update(discover())
        listed.delete(0, "end")
        for address, name in hosts.items():
            listed.insert("end", f"{name}  ({address})")
        status["text"] = t("tk.notConnected" if hosts else "tk.noHost")

    def pick(_):
        for index in listed.curselection():
            entry.delete(0, "end")
            entry.insert(0, list(hosts)[index])

    def trusted(key, der):
        """Trust on first use: ask once per certificate, and again if it changes."""
        fingerprint = hashlib.sha256(der).hexdigest().upper()
        if pins.get(key) == fingerprint:
            return True
        warning = t("tk.changed") + "\n\n" if key in pins else ""
        shown = ":".join(fingerprint[i:i + 2] for i in range(0, 64, 2))
        if not messagebox.askyesno(t("tk.trustTitle"), f"{warning}{t('tk.compare')}\n\n{shown}", default="no"):
            return False
        pins[key] = fingerprint
        return True

    def connect(*_):
        nonlocal process
        if process:
            return
        target, browser = parse(entry.get()), find_browser()
        if not target:
            status["text"] = t("tk.typeAddress")
            return
        if not browser:
            status["text"] = t("tk.needBrowser")
            return
        host, port = target
        der = certificate(host, port)
        key = f"{host}:{port}"
        if not der and key in pins:
            status["text"] = t("tk.wasEncrypted")
            return
        if der and not trusted(key, der):
            status["text"] = t("tk.notConnected")
            return
        remember()
        url = (f"{'https' if der else 'http'}://{host}:{port}/?name={quote(platform.node() or 'Computer')}"
               f"&lang={prefs.language()}&theme={prefs.read('settings').get('theme', '')}")
        # A profile of its own, so Disconnect closes exactly this window.
        command = [browser, f"--app={url}", f"--user-data-dir={DATA / 'guest-profile'}", "--no-first-run",
                   "--start-fullscreen" if options["full"].get() else "--start-maximized"]
        if der:
            command.append(f"--ignore-certificate-errors-spki-list={spki_hash(der)}")
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def disconnect():
        if process:
            process.terminate()

    buttons = ttk.Frame(window)
    buttons.pack(fill="x", pady=(12, 8))
    connect_button = ttk.Button(buttons, text=t("connect"), style="Primary.TButton", command=connect)
    connect_button.pack(side="left", padx=(0, 8))
    disconnect_button = ttk.Button(buttons, text=t("disconnect"), command=disconnect)
    disconnect_button.pack(side="left")
    ttk.Button(buttons, text=t("search"), command=search).pack(side="right")
    status.pack(anchor="w")
    listed.bind("<<ListboxSelect>>", pick)
    entry.bind("<Return>", connect)
    entry.focus_set()

    def watch():
        nonlocal process
        if process and process.poll() is not None:
            process = None
            status["text"] = t("tk.notConnected")
        if process:
            status["text"] = t("tk.windowOpen")
        connect_button["state"] = "disabled" if process else "normal"
        disconnect_button["state"] = "normal" if process else "disabled"
        window.after(500, watch)

    def start():
        search()
        if saved.get("auto") and entry.get():
            connect()

    def close():
        remember()
        if process and options["background"].get():
            window.iconify()  # keeps the connection; Disconnect first to really close
        else:
            window.destroy()

    ui.settings(window, window, window.destroy).pack(anchor="e", pady=(10, 0))
    window.protocol("WM_DELETE_WINDOW", close)
    watch()
    window.after(200, start)
    window.mainloop()
    disconnect()


if __name__ == "__main__":
    sys.exit(main())
