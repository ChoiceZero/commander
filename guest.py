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
from tkinter import ttk
from urllib.parse import quote

import prefs
import ui
from prefs import t

from server import DATA, DISCOVERY_PORT, autostart, command, find_browser, lan_addresses


def parse(address):
    """'192.168.1.5' or 'https://PC.local:9000' -> (host, port, whether it says https), or None if it is not an address.
    Always spelled the same way, because the trusted certificates are looked up by it."""
    match = re.fullmatch(r"(?:http(s)?://)?([A-Za-z0-9][A-Za-z0-9.-]{0,252})(?::(\d{1,5}))?/?", address.strip())
    port = int(match[3] or 8080) if match else 0
    return (match[2].lower(), port, bool(match[1])) if 0 < port < 65536 else None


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


def grid(fingerprint):
    """64 hex digits as four lines of eight pairs, like the Android app shows them."""
    pairs = [fingerprint[i:i + 2] for i in range(0, len(fingerprint), 2)]
    return "\n".join(f"{' '.join(pairs[i:i + 4])}   {' '.join(pairs[i + 4:i + 8])}" for i in range(0, len(pairs), 8))


def ask(window, fingerprint, changed):
    """The trust dialog. After a certificate change, refusing is the filled button."""
    dialog = tkinter.Toplevel(window, bg=ui.BG, padx=24, pady=20)
    dialog.title("Commander")
    dialog.resizable(False, False)
    dialog.transient(window)
    title, body = ("android.changed_title", "android.changed_body") if changed else \
        ("android.trust_title", "android.trust_body")
    ttk.Label(dialog, text=t(title), style="Headline.TLabel", wraplength=360).pack(anchor="w")
    ttk.Label(dialog, text=t(body), wraplength=360).pack(anchor="w", pady=(8, 12))
    ttk.Label(ui.card(dialog), text=grid(fingerprint), style="Fingerprint.TLabel").pack()
    answer = tkinter.BooleanVar(dialog, False)

    def done(trust):
        answer.set(trust)
        dialog.destroy()

    row = ttk.Frame(dialog)
    row.pack(fill="x", pady=(16, 0))
    trust = ttk.Button(row, text=t("android.trust_new" if changed else "android.trust"),
                       style="Text.TButton" if changed else "Primary.TButton", command=lambda: done(True))
    cancel = ttk.Button(row, text=t("android.cancel"), style="Primary.TButton" if changed else "Text.TButton",
                        command=lambda: done(False))
    for button in (cancel, trust) if changed else (trust, cancel):
        button.pack(side="right", padx=(8, 0))
    dialog.bind("<Escape>", lambda _: done(False))
    cancel.focus_set()
    dialog.wait_visibility()
    dialog.grab_set()
    window.wait_window(dialog)
    return answer.get()


def main():
    saved = prefs.read("guest")
    window = ui.window(t("tk.guest"))
    process, hosts = None, {}

    ui.header(window, "Commander")
    ttk.Label(window, text=t("android.address"), style="Muted.TLabel").pack(anchor="w", padx=16, pady=(0, 4))
    entry = ttk.Entry(window, font=window.fonts["body"])
    entry.pack(fill="x")
    entry.insert(0, saved.get("address", ""))
    ttk.Label(window, text=t("android.shown_in_host"), style="Muted.TLabel").pack(anchor="w", padx=16, pady=(4, 0))
    buttons = ttk.Frame(window)
    buttons.pack(fill="x", pady=(12, 16))
    options = {name: tkinter.BooleanVar(value=saved.get(name, False)) for name in ("auto", "full", "boot", "background")}
    ui.switches(window, [(t("tk." + name), value, lambda name=name: remember(name))
                         for name, value in options.items()])
    searched = ttk.Frame(window)
    searched.pack(fill="x", pady=(12, 8))
    again = ttk.Button(searched, text=t("android.search_again"), style="Text.TButton", command=lambda: search())
    again.pack(side="right")
    status = ttk.Label(searched, text=t("tk.notConnected"), image=window.dot_off, compound="left",
                       style="Muted.TLabel", wraplength=220)
    status.pack(side="left")
    # The hosts found, scrolling once there are more than fit.
    area = tkinter.Canvas(window, bg=ui.BG, highlightthickness=0, width=ui.WIDTH, yscrollincrement=18)
    rows = ttk.Frame(area)
    area.create_window(0, 0, window=rows, anchor="nw", width=ui.WIDTH)

    def wheel(event):
        if rows.winfo_reqheight() > int(area["height"]):
            area.yview_scroll(-2 if event.num == 4 or event.delta > 0 else 2, "units")

    for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        window.bind(event, wheel)

    def say(text, on=False):
        status["text"], status["image"] = text, window.dot_on if on else window.dot_off

    # Only what was just changed is written: the server window may have cleared or imported the rest meanwhile.
    def remember(name):
        on = options[name].get()
        if name == "boot":
            options[name].set(not on)  # what it stays at if the next line fails
            autostart("commander-guest", command("guest")[1:], on)
            options[name].set(on)
        prefs.save("guest", **{name: on})

    def pick(address):
        if not process:
            entry.delete(0, "end")
            entry.insert(0, address)
            connect()

    def show():
        for row in rows.winfo_children():
            row.destroy()
        for (address, name), position in zip(hosts.items(), ui.positions(len(hosts))):
            row = ttk.Button(rows, text=f"{name}\n{address}", image=window.dot_on, compound="left",
                             style=position + ".Row.TButton", command=lambda address=address: pick(address))
            row.pack(fill="x", pady=1)
            row.bind("<FocusIn>", lambda event: area.yview_moveto(event.widget.winfo_y() / rows.winfo_reqheight()))
        window.update_idletasks()
        height = rows.winfo_reqheight()
        area.pack_forget()
        if hosts:
            # Three and a half rows at most (the half says there are more), fewer where the screen is short,
            # leaving 80 px for the title bar and taskbar.
            room = window.winfo_screenheight() - 80 - window.winfo_reqheight()
            area.configure(height=min(height, 196, max(room, 81)), scrollregion=(0, 0, ui.WIDTH, height))
            area.yview_moveto(0)
            area.pack(fill="x", after=searched)

    def search():
        say(t("tk.searching"))
        window.update_idletasks()
        hosts.clear()
        hosts.update(discover())
        show()
        if not hosts:
            say(t("tk.noHost"))
        else:
            say(t("android.one_host") if len(hosts) == 1 else t("android.hosts") % len(hosts), True)

    def trusted(pins, key, der):
        """Trust on first use: ask once per certificate, and again if it changes."""
        fingerprint = hashlib.sha256(der).hexdigest().upper()
        if pins.get(key) == fingerprint:
            return True
        if not ask(window, fingerprint, key in pins):
            return False
        prefs.save("guest", pins={**pins, key: fingerprint})
        return True

    def connect(*_):
        nonlocal process
        if process:
            return
        target, browser = parse(entry.get()), find_browser()
        if not target:
            say(t("tk.typeAddress"))
            return
        if not browser:
            say(t("tk.needBrowser"))
            return
        host, port, https = target
        der = certificate(host, port)
        key = f"{host}:{port}"
        # "host:port" -> certificate fingerprint. Older versions kept the capitals that were typed.
        pins = {name.lower(): pin for name, pin in prefs.read("guest").get("pins", {}).items()}
        if not der and key in pins:
            say(t("tk.wasEncrypted"))
            return
        if not der and https:
            say(t("tk.noEncryption"))
            return
        if der and not trusted(pins, key, der):
            say(t("tk.notConnected"))
            return
        prefs.save("guest", address=entry.get().strip())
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

    def closed():
        """Before its files are deleted: the browser would write them again."""
        disconnect()
        if process:
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()

    connect_button = ttk.Button(buttons, text=t("connect"), style="Primary.TButton", command=connect)
    connect_button.pack(side="left", fill="x", expand=True, padx=(0, 8))
    disconnect_button = ttk.Button(buttons, text=t("disconnect"), command=disconnect)
    disconnect_button.pack(side="left")
    entry.bind("<Return>", connect)
    entry.focus_set()

    def watch():
        nonlocal process
        if process and process.poll() is not None:
            process = None
            say(t("tk.notConnected"))
        if process:
            say(t("tk.windowOpen"), True)
        connect_button["state"] = "disabled" if process else "normal"
        disconnect_button["state"] = "normal" if process else "disabled"
        window.after(500, watch)

    def start():
        search()
        if saved.get("auto") and entry.get():
            connect()

    def close():
        if process and options["background"].get():
            window.iconify()  # keeps the connection; Disconnect first to really close
        else:
            window.destroy()

    footer = ttk.Frame(window)
    footer.pack(fill="x", pady=(12, 0))
    ttk.Button(footer, text=t("help.about"), style="Text.TButton", command=ui.open_help).pack(side="left")
    ui.settings(window, footer, window.destroy, closed).pack(side="right")
    window.protocol("WM_DELETE_WINDOW", close)
    watch()
    window.after(200, start)
    window.mainloop()
    disconnect()


if __name__ == "__main__":
    sys.exit(main())
