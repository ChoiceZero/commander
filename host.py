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

from server import DATA, command, open_app, private_write

SAVED = DATA / "host.json"


def main():
    try:
        saved = json.loads(SAVED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    window = ui.window(t("tk.server"))
    process, url, output = None, "", queue.Queue()

    status = ttk.Label(ui.header(window, t("tk.server")), text=t("tk.stopped"), compound="left", style="Muted.TLabel")
    status.pack(side="right", padx=(24, 0))
    controls = ui.card(window)
    encrypt = tkinter.BooleanVar(value=saved.get("encrypt", True))
    ttk.Checkbutton(controls, text=t("tk.encrypted"), variable=encrypt,
                    style="Card.Switch.TCheckbutton",
                    command=lambda: private_write(SAVED, json.dumps({"encrypt": encrypt.get()}))).pack(anchor="w")
    buttons = tkinter.Frame(controls, bg=ui.CARD)
    buttons.pack(anchor="w", pady=(8, 0))
    ttk.Label(window, text=t("tk.output"), style="Muted.TLabel").pack(anchor="w", pady=(10, 4))
    log = ui.flat(tkinter.Text, ui.card(window), width=72, height=8, state="disabled", wrap="char",
                  font=window.fonts["mono"])
    log.pack()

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

    start_button = ttk.Button(buttons, text=t("tk.start"), style="Card.Primary.TButton", command=start)
    stop_button = ttk.Button(buttons, text=t("tk.stop"), style="Card.TButton", command=stop)
    app_button = ttk.Button(buttons, text=t("tk.open"), style="Card.TButton", command=lambda: url and open_app(url))
    for button in (start_button, stop_button, app_button):
        button.pack(side="left", padx=(0, 8))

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
    footer.pack(fill="x", pady=(10, 0))
    # The built app is one file: this is how its guest window is reached.
    ttk.Button(footer, text=t("tk.guest"), command=lambda: subprocess.Popen(command("guest"))).pack(side="left")
    ui.settings(window, footer, close).pack(side="right")
    window.protocol("WM_DELETE_WINDOW", close)
    watch()
    start()
    window.mainloop()


if __name__ == "__main__":
    main()
