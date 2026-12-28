#!/bin/sh
# Builds the iPhone and iPad app. Needs a Mac with Xcode, and Python 3.
#   ./ios/build.sh             Commander.ipa, unsigned: sign it with your own Apple ID to install it
#   ./ios/build.sh simulator   build/Commander.app, for the simulator
set -eu
cd "$(dirname "$0")"
sdk=iphoneos target=arm64-apple-ios16.0
if [ "${1:-}" = simulator ]; then sdk=iphonesimulator target="$(uname -m)-apple-ios16.0-simulator"; fi
app=build/Payload/Commander.app
rm -rf build && mkdir -p "$app"
version="${VERSION:-0.0.0}"

xcrun -sdk "$sdk" swiftc -swift-version 5 -parse-as-library -O -target "$target" -o "$app/Commander" App.swift
cp Info.plist "$app/"
plutil -replace CFBundleShortVersionString -string "${version%%-*}" "$app/Info.plist"  # Apple allows digits only
python3 ../bundle.py --ios "$app"
sips -z 120 120 ../assets/icon-512.png --out "$app/AppIcon60x60@2x.png" >/dev/null
sips -z 180 180 ../assets/icon-512.png --out "$app/AppIcon60x60@3x.png" >/dev/null
sips -z 152 152 ../assets/icon-512.png --out "$app/AppIcon76x76@2x~ipad.png" >/dev/null

if [ "$sdk" = iphonesimulator ]; then
    mv "$app" build/ && echo "Built $(pwd)/build/Commander.app"
else
    (cd build && zip -qr ../Commander.ipa Payload) && echo "Built $(pwd)/Commander.ipa"
fi
