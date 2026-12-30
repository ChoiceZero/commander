"""Language, theme and the data the Tk windows keep. No Tk here, so the tests can use it."""
import functools
import json
import locale
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from urllib.parse import quote

import bundle

from server import DATA, autostart, command, private_write

STRINGS = bundle.strings()
# name -> (file, {key: type}): the only things exported, imported or cleared. Never pins or PINs.
FILES = {"settings": ("settings.json", {"lang": str, "theme": str}),
         "host": ("host.json", {"encrypt": bool, "boot": bool}),
         "guest": ("guest.json", {"address": str, "auto": bool, "full": bool, "boot": bool, "background": bool})}


def read(name):
    try:
        data = json.loads((DATA / FILES[name][0]).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(name, **changes):
    private_write(DATA / FILES[name][0], json.dumps({**read(name), **changes}))


def output(*command_line):
    try:
        return subprocess.run(command_line, capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


@functools.lru_cache(None)  # asked for every text, and on macOS it runs a program
def system_language():
    if sys.platform == "win32":
        import ctypes
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    if sys.platform == "darwin":  # apps started from Finder have no LANG
        return (output("defaults", "read", "-g", "AppleLanguages").split('"') + ["", ""])[1]
    return os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG", "")


def language():
    for ask in (lambda: read("settings").get("lang"), system_language):
        code = str(ask() or "")[:2].lower()
        if code in STRINGS:
            return code
    return "en"


def t(key, **values):
    text = STRINGS[language()].get(key) or STRINGS["en"].get(key, key)
    for name, value in values.items():
        text = text.replace("{%s}" % name, str(value))
    return text


def dark():
    """The chosen theme, else the system's, else dark."""
    choice = read("settings").get("theme")
    if choice in ("light", "dark"):
        return choice == "dark"
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except OSError:
            return True
    if sys.platform == "darwin":
        return "Dark" in output("defaults", "read", "-g", "AppleInterfaceStyle")
    scheme = output("gsettings", "get", "org.gnome.desktop.interface", "color-scheme")
    return "dark" in scheme if scheme else True


def bug_link(kind=""):
    info = bundle.app()
    body = f"Version: {info['version']}\nSystem: {platform.system()}\n" + (f"Error: {kind}\n" if kind else "")
    return f"{info['repository']}/issues/new?labels=bug&body=" + quote(body + "\nSteps to reproduce:\n")


def help_page():
    """Write the pages where a browser can open them, and return the file to open."""
    private_write(DATA / "pages.html", bundle.page())
    theme = read("settings").get("theme", "")
    redirect = DATA / "help.html"  # systems drop "#about" from a file address they are asked to open
    private_write(redirect, f'<meta http-equiv="refresh" content="0;url=pages.html?lang={language()}&theme='
                            f'{theme if theme in ("light", "dark") else ""}#about">')
    return redirect


def export_text():
    data = {name: {key: value for key, value in read(name).items() if key in keys} for name, (_, keys) in FILES.items()}
    return json.dumps({"app": "commander", "formatVersion": 1,
                       "exportedAt": datetime.now(timezone.utc).isoformat(), "desktop": data}, indent=2)


def parse_import(text):
    """The settings, or the key of the message saying why not. Everything is checked before anything changes."""
    try:
        data = json.loads(text) if len(text) <= 100_000 else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or data.get("app") != "commander" or type(data.get("formatVersion")) is not int:
        return "data.invalid"
    if data["formatVersion"] > 1:
        return "data.newer"
    desktop = data.get("desktop")
    if not isinstance(desktop, dict) or not all(
            name in FILES and isinstance(values, dict) and all(
                key in FILES[name][1] and type(value) is FILES[name][1][key] and len(str(value)) <= 300  # the longest address
                for key, value in values.items())
            for name, values in desktop.items()):
        return "data.invalid"
    return desktop


def apply_import(desktop, replace):
    if getattr(sys, "guest_only", False):  # it has no server to start at login
        desktop = {name: values for name, values in desktop.items() if name != "host"}
    # Replacing drops the settings, not what is never exported (the trusted certificates).
    after = {name: {**{key: value for key, value in read(name).items() if not (replace and key in keys)},
                    **desktop.get(name, {})} for name, (_, keys) in FILES.items()}
    # First, so that a login entry that cannot be changed is not saved as if it had been.
    for role in ("guest", "host"):
        boots = bool(after[role].get("boot"))
        if boots != bool(read(role).get("boot")):  # the same: keep its entry, and the options it starts with
            autostart(f"commander-{role}", command(role)[1:], boots)
    for name, (file, _) in FILES.items():
        private_write(DATA / file, json.dumps(after[name]))


def clear():
    """True if everything is gone. A guest window that is still open can keep its files on Windows."""
    autostart("commander-guest", command("guest")[1:], False)
    if read("host").get("boot"):
        autostart("commander-host", command("host")[1:], False)
    for file, _ in FILES.values():
        (DATA / file).unlink(missing_ok=True)
    profile = DATA / "guest-profile"  # the guest window's pairing
    shutil.rmtree(profile, ignore_errors=True)
    return not profile.exists()
