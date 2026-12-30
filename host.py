#!/usr/bin/env python3
"""Commander server control: start and stop the server. Extra arguments go to server.py."""
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter
from tkinter import ttk

import ui
from prefs import t

from server import DATA, autostart, command, open_app, private_write

SAVED = DATA / "host.json"


def main():
    try:
        saved = json.loads(SAVED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    window = ui.window(t("tk.server"))
    process, url, output = None, "", queue.Queue()

    ui.header(window, t("tk.server"))
    status = ttk.Label(window, text=t("tk.stopped"), compound="left", style="Muted.TLabel")
    status.pack(anchor="w", pady=(0, 8))
    encrypt = tkinter.BooleanVar(value=saved.get("encrypt", True))
    boot = tkinter.BooleanVar(value=saved.get("boot", False))

    def remember():
        private_write(SAVED, json.dumps({"encrypt": encrypt.get(), "boot": boot.get()}))

    def at_login():
        remember()
        # The name `server.py --autostart` uses too, so only one server ever starts at login.
        autostart("commander-host", [*command("host")[1:], *sys.argv[1:]], boot.get())

    ui.switches(window, [(t("tk.encrypted"), encrypt, remember), (t("tk.boot"), boot, at_login)])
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
        nonlocal process, url
        if process:
            return
        url = ""
        log["state"] = "normal"
        log.delete("1.0", "end")
        log["state"] = "disabled"
        options = ["--encrypt"] if encrypt.get() else []
        # --managed: the server stops when this pipe closes, so it never outlives this window.
        process = subprocess.Popen(
            [*command("server"), "--managed", *options, *sys.argv[1:]],
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace")
        threading.Thread(target=lambda stream: [output.put(line) for line in stream],
                         args=(process.stdout,), daemon=True).start()

    def stop():
        if process and not process.stdin.closed:
            process.stdin.close()
            window.after(3000, lambda stopping=process: stopping.poll() is None and stopping.kill())

    start_button = ttk.Button(buttons, text=t("tk.start"), style="Primary.TButton", command=start)
    stop_button = ttk.Button(buttons, text=t("tk.stop"), command=stop)
    app_button = ttk.Button(buttons, text=t("tk.open"), command=lambda: url and open_app(url))
    for button in (start_button, stop_button, app_button):
        button.pack(side="left", fill="x", expand=True, padx=(0 if button is start_button else 8, 0))

    def watch():
        nonlocal process, url
        while not output.empty():
            line = output.get()
            if line.startswith("Host app URL"):
                url = line.split()[-1]
            else:
                write(line)
        if process and process.poll() is not None and output.empty():
            process = None
        status["text"] = t("tk.running" if process else "tk.stopped")
        status["image"] = window.dot_on if process else window.dot_off
        start_button["state"] = "disabled" if process else "normal"
        stop_button["state"] = app_button["state"] = "normal" if process else "disabled"
        window.after(200, watch)

    def close():
        if process:
            stop()
            try:
                process.wait(3)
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
    start()
    window.mainloop()


if __name__ == "__main__":
    main()
