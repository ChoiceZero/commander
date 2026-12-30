#!/usr/bin/env python3
"""Wrap the built guest app as .tar.gz, .deb, .rpm and AppImage.

  python3 .github/scripts/linux_packages.py OUTPUT_DIR      (after package.py; VERSION as for that)

Needs dpkg-deb and rpmbuild. Downloads appimagetool and checks it against the sums below.
"""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "linux"
# machine: (name in file names, deb, rpm, appimagetool sum, AppImage runtime sum)
ARCHITECTURES = {
    "x86_64": ("x64", "amd64", "x86_64",
               "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
               "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"),
    "aarch64": ("arm64", "arm64", "aarch64",
                "f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158",
                "00cbdfcf917cc6c0ff6d3347d59e0ca1f7f45a6df1a428a0d6d8a78664d87444"),
}
SUMMARY = "Use this computer as a second screen"
DESCRIPTION = "Finds a computer running Commander on the local network and shows its screen here."
DESKTOP = f"""[Desktop Entry]
Type=Application
Name=Commander Guest
Comment={SUMMARY}
Exec=commander-guest
Icon=commander-guest
Categories=Network;RemoteAccess;
Terminal=false
"""


def put(source, target, mode=0o644):
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(source, str):
        target.write_text(source, encoding="utf-8")
    else:
        shutil.copyfile(source, target)
    target.chmod(mode)


def install_tree(folder):
    """The files as an installed system has them. Returns their paths."""
    share = folder / "usr" / "share"
    put(ROOT / "dist" / "Commander-Guest", folder / "usr" / "bin" / "commander-guest", 0o755)
    put(DESKTOP, share / "applications" / "commander-guest.desktop")
    put(ROOT / "assets" / "icon-128.png", share / "icons" / "hicolor" / "128x128" / "apps" / "commander-guest.png")
    put(ROOT / "LICENSE", share / "doc" / "commander-guest" / "copyright")
    put(ROOT / "THIRD_PARTY.txt", share / "doc" / "commander-guest" / "THIRD_PARTY.txt")
    for path in [folder, *folder.rglob("*")]:
        if path.is_dir():
            path.chmod(0o755)
    return sorted("/" + str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def tar(out, name):
    with tarfile.open(out / f"{name}.tar.gz", "w:gz") as archive:
        for source, target in ((ROOT / "dist" / "Commander-Guest", "commander-guest"), (ROOT / "LICENSE", "LICENSE"),
                               (ROOT / "THIRD_PARTY.txt", "THIRD_PARTY.txt")):
            archive.add(source, target)


def deb(out, name, version, architecture, info):
    folder = BUILD / "deb"
    install_tree(folder)
    put(f"""Package: commander-guest
Version: {version}
Architecture: {architecture}
Maintainer: ChoiceZero <{info['repository']}>
Section: net
Priority: optional
Homepage: {info['repository']}
Depends: libc6
Recommends: chromium | chromium-browser | google-chrome-stable | microsoft-edge-stable
Description: {SUMMARY}
 {DESCRIPTION}
""", folder / "DEBIAN" / "control")
    (folder / "DEBIAN").chmod(0o755)
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(folder), str(out / f"{name}.deb")], check=True)


def rpm(out, name, version, architecture, info):
    folder = BUILD / "rpm"
    files = install_tree(folder / "root")
    # rpmbuild strips programs by default, which would cut off the app that PyInstaller appended to this one.
    put(f"""%global debug_package %{{nil}}
%global __os_install_post %{{nil}}
%global _build_id_links none
Name: commander-guest
Version: {version}
Release: 1
Summary: {SUMMARY}
License: {info['license']}
URL: {info['repository']}
AutoReqProv: no
Recommends: (chromium or google-chrome-stable or microsoft-edge-stable)

%description
{DESCRIPTION}

%install
cp -a {folder}/root/. %{{buildroot}}/

%files
""" + "\n".join(files) + "\n", folder / "commander-guest.spec")
    subprocess.run(["rpmbuild", "-bb", "--target", architecture, "--define", f"_topdir {folder / 'work'}",
                    str(folder / "commander-guest.spec")], check=True)
    built = next((folder / "work" / "RPMS").rglob("*.rpm"))
    shutil.copyfile(built, out / f"{name}.rpm")


def download(url, checksum, target):
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != checksum:
        sys.exit(f"{url} does not match its checksum")
    target.write_bytes(data)
    target.chmod(0o755)


def appimage(out, name, machine, tool_sum, runtime_sum):
    folder = BUILD / "AppDir"
    install_tree(folder)
    put(DESKTOP, folder / "commander-guest.desktop")
    put(ROOT / "assets" / "icon-128.png", folder / "commander-guest.png")
    (folder / "AppRun").symlink_to("usr/bin/commander-guest")
    tool, runtime = BUILD / "appimagetool", BUILD / "runtime"
    download(f"https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-{machine}.AppImage",
             tool_sum, tool)
    download(f"https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-{machine}",
             runtime_sum, runtime)
    subprocess.run([str(tool), "--runtime-file", str(runtime), str(folder), str(out / f"{name}.AppImage")],
                   check=True, env={**os.environ, "ARCH": machine, "APPIMAGE_EXTRACT_AND_RUN": "1"})


def main():
    machine = platform.machine()
    short, deb_architecture, rpm_architecture, tool_sum, runtime_sum = ARCHITECTURES[machine]
    info = json.loads((ROOT / "app.json").read_text(encoding="utf-8"))
    release = os.environ.get("VERSION") or info["version"]
    version = release.replace("-", "~")  # so that 0.0.2~nightly.1 sorts before 0.0.2
    name = f"Commander-Guest-{release}-linux-{short}"
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir(parents=True)
    tar(out, name)
    deb(out, name, version, deb_architecture, info)
    rpm(out, name, version, rpm_architecture, info)
    appimage(out, name, machine, tool_sum, runtime_sum)


if __name__ == "__main__":
    main()
