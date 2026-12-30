#!/usr/bin/env python3
"""Does the built app start its servers, serve its pages and stop when told? smoke.py path/to/Commander
With RUST set, the server in Rust has to be in it."""
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request



def check(*options):
    """Runs a server, and returns how it calls itself."""
    home = tempfile.mkdtemp()
    server = subprocess.Popen([os.path.abspath(sys.argv[1]), "server", "--managed", "--no-app", "--port", "8791", *options],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", errors="replace",
                              env={**os.environ, "HOME": home, "USERPROFILE": home})
    watchdog = threading.Timer(90, server.kill)
    watchdog.start()
    url = next((line.split()[-1] for line in server.stdout if line.startswith("Host app URL")), None)
    assert url, "the server never said where the host app is"
    base = url.split("/host")[0].replace("localhost", "127.0.0.1")
    for path, expected in (("/", "<title>Commander</title>"), ("/pages", "GNU GENERAL PUBLIC LICENSE"),
                           ("/common.js", "const APP"), ("/icon.svg", "<svg")):
        with urllib.request.urlopen(base + path, timeout=10) as response:
            assert expected in response.read().decode(), path
            name = response.headers["Server"]
    server.stdin.close()
    assert server.wait(20) == 0, "the server did not stop cleanly"
    watchdog.cancel()
    return name


# the windows, or at least that Tk is there: a build machine may have no screen
subprocess.run([os.path.abspath(sys.argv[1]), "--check"], check=True, timeout=60)
assert "Python" in check("--python")
usual = check()
assert usual == "Commander" or not os.environ.get("RUST"), "the server in Rust did not run"
print("smoke ok,", usual)
