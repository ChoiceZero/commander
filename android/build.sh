#!/bin/sh
# Builds commander-guest.apk. Needs a JDK (17 or newer), zip, and ANDROID_HOME
# pointing to an Android SDK with build-tools and one platform.
set -eu
cd "$(dirname "$0")"
sdk="${ANDROID_HOME:?set ANDROID_HOME to your Android SDK}"
tools=$(ls -d "$sdk"/build-tools/* | sort -V | tail -1)
jar=$(ls "$sdk"/platforms/android-*/android.jar | sort -V | tail -1)
rm -rf build && mkdir -p build/classes

javac --release 11 -classpath "$jar" -d build/classes src/dev/commander/guest/*.java
"$tools/d8" --min-api 26 --lib "$jar" --output build $(find build/classes -name '*.class')
"$tools/aapt2" compile --dir res -o build/res.zip
"$tools/aapt2" link -o build/unsigned.apk -I "$jar" --manifest AndroidManifest.xml build/res.zip
(cd build && zip -q unsigned.apk classes.dex)
"$tools/zipalign" -f 4 build/unsigned.apk build/aligned.apk

# A local signing key, made once. Android only updates an app signed with the same key.
key="${KEYSTORE:-$HOME/.commander/android.keystore}"
if [ ! -f "$key" ]; then
    mkdir -p "$(dirname "$key")"
    keytool -genkeypair -keystore "$key" -storepass commander -alias commander \
        -keyalg RSA -keysize 2048 -validity 10000 -dname CN=Commander
fi
"$tools/apksigner" sign --ks "$key" --ks-pass pass:commander --out commander-guest.apk build/aligned.apk
echo "Built $(pwd)/commander-guest.apk"
