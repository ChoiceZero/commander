#!/usr/bin/env python3
"""Wrap the built guest app in its system's setup installer.

  python .github/scripts/installers.py dist/Commander-Guest.exe OUT-setup.exe   (Windows, needs Inno Setup 6)
  python .github/scripts/installers.py dist/Commander-Guest.app OUT-setup.pkg   (macOS)
"""
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = json.loads((ROOT / "app.json").read_text(encoding="utf-8"))  # package.py has stamped the version
NUMBERS = APP["version"].split("-")[0]  # both installers take digits only
IDENTIFIER = "io.github.choicezero.commander.guest"  # never change: it is how an update finds the app


def windows(source, target):
    iscc = shutil.which("iscc") or Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6" / "ISCC.exe"
    values = {"Version": APP["version"], "Numbers": NUMBERS, "Repository": APP["repository"], "Root": ROOT,
              "Source": source, "OutputDir": target.parent, "OutputName": target.stem,
              "Arch": "arm64" if platform.machine().lower() == "arm64" else "x64compatible"}
    subprocess.run([str(iscc), *(f"/D{name}={value}" for name, value in values.items()),
                    str(Path(__file__).with_name("guest.iss"))], check=True)


def mac(source, target):
    with tempfile.TemporaryDirectory() as folder:
        stage, components = Path(folder) / "root", Path(folder) / "components.plist"
        subprocess.run(["ditto", str(source), str(stage / source.name)], check=True)
        subprocess.run(["pkgbuild", "--analyze", "--root", str(stage), str(components)], check=True)
        # Otherwise the installer updates a copy it finds elsewhere, instead of installing to Applications.
        bundles = plistlib.loads(components.read_bytes())
        for bundle in bundles:
            bundle["BundleIsRelocatable"] = False
        components.write_bytes(plistlib.dumps(bundles))
        subprocess.run(["pkgbuild", "--root", str(stage), "--component-plist", str(components),
                        "--identifier", IDENTIFIER, "--version", NUMBERS,
                        "--install-location", "/Applications", str(target)], check=True)


if __name__ == "__main__":
    source, target = (Path(argument).resolve() for argument in sys.argv[1:])
    {".exe": windows, ".pkg": mac}[target.suffix](source, target)
