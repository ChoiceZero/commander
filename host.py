#!/usr/bin/env python3
"""Commander server control: start and stop the server. Extra arguments go to server.py."""
import http.client
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter
from tkinter import ttk
from urllib.parse import parse_qs, urlsplit

import prefs
import ui
from prefs import t

from server import autostart, command, native, native_environment, open_app


PATIENCE = 15000  # ms for the server to end by itself: removing a virtual monitor takes Windows a second each


def call(url, path, data=None):
    """Ask the server what the host page would. `url` is the page's. Not urllib, which may go through a proxy."""
    link = http.client.HTTPConnection("127.0.0.1", urlsplit(url).port, timeout=30)
    try:
        link.request("POST" if data else "GET", path, data and json.dumps(data),
                     {"X-Key": parse_qs(urlsplit(url).query)["key"][0]})
        return json.load(link.getresponse())
    finally:
        link.close()


def follow(url, tell):
    """Call `tell` with what the server says at every change, and with None once it is gone."""
    version = -1
    while True:
        try:
            news = call(url, f"/devices?since={version}")
        except (OSError, ValueError, http.client.HTTPException):
            break
        if news["stopping"]:
            break
        version = news["version"]
        tell(news)
    tell(None)


def ask(window, name, answer):
    """A window of its own for one new device. `answer` gets "accept" or "reject"."""
    popup = tkinter.Toplevel(window, bg=ui.BG, padx=24, pady=20)
    popup.title("Commander")
    popup.resizable(False, False)
    popup.attributes("-topmost", True)
    ttk.Frame(popup, width=360).pack()
    ttk.Label(popup, text=t("tk.ask"), style="Headline.TLabel").pack(anchor="w")
    # The other device chose this name: no line breaks, so it cannot add text of its own.
    ttk.Label(popup, text=" ".join(name.split()), wraplength=360).pack(anchor="w", pady=(8, 20))
    row = ttk.Frame(popup)
    row.pack(fill="x")
    shown = time.monotonic()

    def accept():
        # A click meant for whatever was here a moment ago must not let a device in.
        if time.monotonic() - shown > 0.5:
            answer("accept")

    ttk.Button(row, text=t("action.accept"), style="Primary.TButton", command=accept).pack(
        side="left", fill="x", expand=True)
    ttk.Button(row, text=t("action.reject"), style="Light.TButton", command=lambda: answer("reject")).pack(
        side="left", padx=(8, 0))
    popup.protocol("WM_DELETE_WINDOW", lambda: answer("reject"))
    return popup


def main():
    saved = prefs.read("host")
    process, url, output = None, "", queue.Queue()
    on = True  # False: the server runs, but was stopped from the host app
    starting = False  # it was asked to go on again, which takes seconds if it adds monitors
    python = "--python" in sys.argv  # which server: the one written in Python, or in Rust where that runs
    waiting, popups = queue.Queue(), {}  # popups: device id -> its window

    def launch(encrypted):
        nonlocal process
        # Straight to the one in Rust, if possible: server.py would start that too, but takes a while to load.
        path = None if python else native()
        options = [*(["--encrypt"] if encrypted else []), *(["--python"] if python else [])]
        # --managed: the server stops when this pipe closes, so it never outlives this window.
        process = subprocess.Popen(
            [*([path] if path else command("server")), *sys.argv[1:], "--managed", *options],
            env={**(native_environment() if path else os.environ), "PYTHONUNBUFFERED": "1"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if path else 0)
        threading.Thread(target=lambda stream: [output.put(line) for line in stream],
                         args=(process.stdout,), daemon=True).start()

    launch(saved.get("encrypt", True))  # before the window, which takes longer
    window = ui.window(t("tk.server"))

    ui.header(window, t("tk.server"))
    status = ttk.Label(window, text=t("tk.stopped"), compound="left", style="Muted.TLabel")
    status.pack(anchor="w", pady=(0, 8))
    encrypt = tkinter.BooleanVar(value=saved.get("encrypt", True))
    boot = tkinter.BooleanVar(value=saved.get("boot", False))

    def at_login():
        # The name `server.py --autostart` uses too, so only one server ever starts at login.
        on = boot.get()
        boot.set(not on)  # what it stays at if the next line fails
        autostart("commander-host", [*command("host")[1:], *sys.argv[1:]], on)
        boot.set(on)
        prefs.save("host", boot=on)

    ui.switches(window, [(t("tk.encrypted"), encrypt, lambda: prefs.save("host", encrypt=encrypt.get())), (t("tk.boot"), boot, at_login)])
    buttons = ttk.Frame(window)
    buttons.pack(fill="x", pady=(12, 0))
    ttk.Label(window, text=t("tk.output"), style="Section.TLabel").pack(anchor="w", padx=4, pady=(20, 8))
    log = ui.flat(tkinter.Text, ui.card(window), width=54, height=10, state="disabled", wrap="char",
                  font=window.fonts["mono"])
    log.pack(fill="x")

    def write(line):
        log["state"] = "normal"
        log.insert("end", line)
        log.see("end")
        log["state"] = "disabled"

    def start():
        nonlocal url, starting
        if process:
            def wait():
                nonlocal starting
                send("/admin", {"action": "start"})
                starting = False

            starting = True
            start_button["state"] = "disabled"
            return threading.Thread(target=wait, daemon=True).start()
        url = ""
        log["state"] = "normal"
        log.delete("1.0", "end")
        log["state"] = "disabled"
        launch(encrypt.get())

    def stop():
        if process and not process.stdin.closed:
            process.stdin.close()
            window.after(PATIENCE, lambda stopping=process: stopping.poll() is None and stopping.kill())

    start_button = ttk.Button(buttons, text=t("tk.start"), style="Primary.TButton", command=start)
    stop_button = ttk.Button(buttons, text=t("tk.stop"), command=stop)
    app_button = ttk.Button(buttons, text=t("tk.open"), command=lambda: url and open_app(url))
    for button in (start_button, stop_button, app_button):
        button.pack(side="left", fill="x", expand=True, padx=(0 if button is start_button else 8, 0))

    def tell(news):
        """From the thread that follows the server. The event wakes the window at once."""
        waiting.put(news)
        try:
            window.event_generate("<<Devices>>")
        except (RuntimeError, tkinter.TclError):
            pass  # the window is closing

    def show(_event):
        nonlocal on
        while not waiting.empty():
            news = waiting.get()
            devices = {d["id"]: d["name"] for d in news["devices"] if d["state"] == "pending"} if news else {}
            on = not news or news["running"]
            if news:  # the host app has the same switches
                encrypt.set(news["encrypt"])
                boot.set(news["boot"])
            for device in [d for d in popups if d not in devices]:
                popups.pop(device).destroy()  # answered in the host app, or the guest gave up
            for device in [d for d in devices if d not in popups]:
                popups[device] = ask(window, devices[device], lambda action, device=device: reply(action, device))

    def reply(action, device):
        popups[device].destroy()  # it stays in `popups` until the server has the answer
        send("/control", {"action": action, "id": device})

    def send(path, data):
        try:
            call(url, path, data)
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            pass  # the server just stopped, or has not said yet where it is

    window.bind("<<Devices>>", show)

    def watch():
        nonlocal process, url, python
        while not output.empty():
            line = output.get()
            if line.startswith("Host app URL"):
                url = line.split()[-1]
                threading.Thread(target=follow, args=(url, tell), daemon=True).start()
            elif line == "Show window\n":
                window.deiconify()
                # Systems refuse to raise a window that asks for it, but not one that is briefly above all others.
                window.attributes("-topmost", True)
                window.after(300, lambda: window.attributes("-topmost", False))
                window.focus_force()
            else:
                write(line)
        if process and process.poll() is not None and output.empty():
            # 0 to 2 are ends that it chose. Any other one is a crash, unless this window closed the pipe.
            crashed = process.returncode not in (0, 1, 2) and not process.stdin.closed and not python
            process = None
            if crashed:
                python = True
                start()
                write("The Rust server broke off. This is the Python one.\n")
        running = process and on
        status["text"] = t("tk.running" if running else "tk.stopped")
        status["image"] = window.dot_on if running else window.dot_off
        start_button["state"] = "disabled" if running or starting else "normal"
        stop_button["state"] = "normal" if running else "disabled"
        app_button["state"] = "normal" if process else "disabled"
        window.after(200, watch)

    def close():
        if process:
            stop()
            window.withdraw()  # it cannot react meanwhile
            window.update_idletasks()
            try:
                process.wait(PATIENCE / 1000)
            except subprocess.TimeoutExpired:
                process.kill()
        window.destroy()

    footer = ttk.Frame(window)
    footer.pack(fill="x", pady=(16, 0))
    # The built app is one file: this is how its guest window is reached.
    ttk.Button(footer, text=t("tk.guest"), command=lambda: subprocess.Popen(command("guest"))).pack(side="left")
    ui.settings(window, footer, close).pack(side="right")
    window.protocol("WM_DELETE_WINDOW", close)
    watch()
    window.mainloop()


if __name__ == "__main__":
    main()
