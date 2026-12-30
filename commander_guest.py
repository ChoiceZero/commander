#!/usr/bin/env python3
"""The entry point of the standalone guest app. From source, run guest.py instead."""
import sys

import commander

if __name__ == "__main__":
    sys.guest_only = True  # for prefs.py: this file cannot start a server
    if sys.argv[1:2] not in (["guest"], ["--check"]):
        sys.argv.insert(1, "guest")
    commander.main()
