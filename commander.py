#!/usr/bin/env python3
"""The entry point of the built app: `commander` is the host window, `commander server` and
`commander guest` are the others. From source, run host.py, server.py or guest.py instead."""
import os
import sys
import traceback


def prepare():
    # A windowed build starts without streams, but the server reads and writes pipes from host.py.
    for name, number, mode in (("stdin", 0, "r"), ("stdout", 1, "w"), ("stderr", 2, "w")):
        if getattr(sys, name) is None:
            try:
                stream = open(number, mode, encoding="utf-8", errors="replace", closefd=False)
            except OSError:
                stream = open(os.devnull, mode, encoding="utf-8")
            setattr(sys, name, stream)
    # The bundle's libraries must not leak into the browser and the system tools we start.
    if sys.platform == "linux" and getattr(sys, "frozen", False):
        original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if original is not None:
            os.environ["LD_LIBRARY_PATH"] = original


def check():
    """For the build: is everything the windows need in the file?"""
    try:
        import tkinter

        import bundle
        import guest  # noqa: F401
        tkinter.Tcl()  # Tcl is in; no display needed
        bundle.page()
    except Exception:  # caught, as a windowed build would show a dialog and wait for a click
        traceback.print_exc()
        sys.exit(1)


def main():
    prepare()
    if sys.argv[1:] == ["--check"]:
        return check()
    # The role goes: host.py hands what is left to the server.
    role = sys.argv.pop(1) if sys.argv[1:] and sys.argv[1] in ("host", "server", "guest") else "host"
    if role == "server":
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
        import server
        server.main()
    elif role == "guest":
        import guest
        guest.main()
    else:
        import host
        host.main()


if __name__ == "__main__":
    main()
