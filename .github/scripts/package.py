#!/usr/bin/env python3
"""Build the standalone desktop app for the system this runs on, into dist/. Needs PyInstaller, and Rust for the server.
Without Rust the app still works, with the server that is written in Python.

  python3 .github/scripts/package.py          (a release sets VERSION, which goes into app.json)
"""
import importlib.metadata
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import sysconfig
from ast import literal_eval
from pathlib import Path

from installers import IDENTIFIER

ROOT = Path(__file__).resolve().parents[2]
BUILD, DIST = ROOT / "build", ROOT / "dist"
SERVER = ROOT / "rust" / "target" / "release" / ("commander-server.exe" if sys.platform == "win32" else "commander-server")
ENCODER = SERVER.with_name("libcommander_vp8.so")  # for sender.py, so only for Linux
DATA = ["view.html", "host.html", "pages.html", "theme.css", "common.js", "gnome_monitor.py", "portal.py", "sender.py", "app.json", "LICENSE", "PRIVACY.md",
        "THIRD_PARTY.txt", "assets", "encoders", "i18n", "docs"]


def icon():
    """An .ico or .icns around the 128px PNG: both formats may hold a PNG as it is."""
    png = (ROOT / "assets" / "icon-128.png").read_bytes()
    if sys.platform == "win32":
        path = BUILD / "icon.ico"
        path.write_bytes(struct.pack("<3H4B2H2I", 0, 1, 1, 128, 128, 0, 0, 1, 32, len(png), 22) + png)
    else:
        path = BUILD / "icon.icns"
        path.write_bytes(struct.pack(">4sI4sI", b"icns", len(png) + 16, b"ic07", len(png) + 8) + png)
    return path


def windows_details():
    """Product name and version in the .exe's properties, which SignPath requires to sign it."""
    version = json.loads((ROOT / "app.json").read_text(encoding="utf-8"))["version"]
    numbers = tuple(int(n) for n in version.split("-")[0].split(".")) + (0,)
    words = {"CompanyName": "ChoiceZero", "FileDescription": "Commander", "ProductName": "Commander",
             "ProductVersion": version, "FileVersion": version}
    strings = ", ".join(f"StringStruct({name!r}, {value!r})" for name, value in words.items())
    path = BUILD / "version.txt"
    path.write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}),\n"
                    f"  kids=[StringFileInfo([StringTable('040904B0', [{strings}])]),\n"
                    "        VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n", encoding="utf-8")
    return path


def system_packages():
    """Linux: the licenses of the distribution's libraries that went into the app."""
    contents = BUILD / "Commander" / "Analysis-00.toc"
    if sys.platform != "linux" or not contents.exists() or not shutil.which("dpkg"):
        return []
    found, toc = set(), literal_eval(contents.read_text(encoding="utf-8"))
    for table in (part for part in toc if isinstance(part, list)):
        for entry in table:
            if isinstance(entry, tuple) and len(entry) == 3 and entry[2] in ("BINARY", "EXTENSION"):
                owner = subprocess.run(["dpkg", "-S", os.path.realpath(entry[1])], capture_output=True, text=True)
                if owner.returncode == 0:
                    found.add(owner.stdout.split(":")[0])
    return [(f"Library package {name}", Path("/usr/share/doc") / name / "copyright") for name in sorted(found)]


def rust_server():
    """Builds the server in Rust. Returns the license files of what is in it, or None if this computer cannot build it."""
    folder = ROOT / "rust"
    try:
        subprocess.run(["cargo", "build", "--release", "--locked", "--target-dir", str(folder / "target")], cwd=folder, check=True)
        listed = subprocess.run(["cargo", "metadata", "--format-version", "1", "--locked"], cwd=folder, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"::warning::This app has only the Python server, as the one in Rust did not build: {error}")
        return None
    files = [("Rust standard library (Apache License 2.0)", ROOT / "licenses" / "Apache-2.0.txt"),
             ("Tables of the VP8 format, from RFC 6386", ROOT / "licenses" / "RFC-6386.txt")]
    for package in json.loads(listed.stdout)["packages"]:
        if package["source"]:  # not the server itself
            found = [path for path in Path(package["manifest_path"]).parent.iterdir()
                     if path.name.upper().startswith(("LICENSE", "COPYING", "COPYRIGHT", "NOTICE"))]
            assert found, f"{package['name']} has no license file"
            files += [(f"Rust package {package['name']}", path) for path in sorted(found)]
    return files


def notices(rust):
    """THIRD_PARTY.txt, from the license files of what the app carries with it."""
    pyinstaller = next(path for path in importlib.metadata.files("pyinstaller") if path.name == "COPYING.txt")
    python = next(path for path in (Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt")
                  if path.exists())
    parts = [(f"Python {platform.python_version()}", python),
             ("Tcl", ROOT / "licenses" / "tcl-license.terms"), ("Tk", ROOT / "licenses" / "tk-license.terms"),
             ("OpenSSL (Apache License 2.0)", ROOT / "licenses" / "Apache-2.0.txt"),
             ("PyInstaller bootloader", pyinstaller.locate()), *system_packages(), *(rust or [])]
    texts = {}  # many Rust packages have the same one
    for name, path in parts:
        names = texts.setdefault(Path(path).read_text(encoding="utf-8", errors="replace").strip(), [])
        if name not in names:
            names.append(name)
    (ROOT / "THIRD_PARTY.txt").write_text("\n\n".join(
        f"==== {', '.join(names)} ====\n\n{text}" for text, names in texts.items()) + "\n", encoding="utf-8")


def build(name="Commander", script="commander.py", rust=None):
    mac = sys.platform == "darwin"
    options = ["--noconfirm", "--clean", "--name", name, "--paths", str(ROOT), "--specpath", str(BUILD),
               "--workpath", str(BUILD), "--distpath", str(DIST), "--onedir" if mac else "--onefile"]
    if mac or sys.platform == "win32":
        options += ["--windowed", "--icon", str(icon())]
    if sys.platform == "win32":
        options += ["--version-file", str(windows_details())]
    if mac and name == "Commander-Guest":
        options += ["--osx-bundle-identifier", IDENTIFIER]  # its .pkg installer is known by it
    if rust:
        options += ["--add-binary", f"{SERVER}{os.pathsep}."]
        if sys.platform == "linux":
            options += ["--add-binary", f"{ENCODER}{os.pathsep}."]
    for name in DATA:
        options += ["--add-data", f"{ROOT / name}{os.pathsep}{name if (ROOT / name).is_dir() else '.'}"]
    subprocess.run([sys.executable, "-m", "PyInstaller", *options, str(ROOT / script)], check=True)


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    if os.environ.get("VERSION"):
        info = json.loads((ROOT / "app.json").read_text(encoding="utf-8"))
        info["version"] = os.environ["VERSION"]
        (ROOT / "app.json").write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    rust = rust_server()
    notices(rust)
    build(rust=rust)
    if sys.platform == "linux":  # now that the build says which libraries it took
        notices(rust)
        build(rust=rust)
    build("Commander-Guest", "commander_guest.py")  # the same libraries, so the same notices
