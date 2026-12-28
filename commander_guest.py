#!/usr/bin/env python3
"""The entry point of the standalone guest app. From source, run guest.py instead."""
import sys
import traceback

import commander

if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:  # for the build: is everything the window needs in the file?
        commander.prepare()
        try:
            import tkinter

            import bundle
            import guest  # noqa: F401
            tkinter.Tcl()  # Tcl is in; no display needed
            bundle.page()
        except Exception:  # caught, as a windowed build would show a dialog and wait for a click
            traceback.print_exc()
            sys.exit(1)
        sys.exit(0)
    sys.guest_only = True  # for prefs.py: this file cannot start a server
    if sys.argv[1:2] != ["guest"]:
        sys.argv.insert(1, "guest")
    commander.main()
