#!/bin/sh
# Builds commander-guest.apk. Needs a JDK (17 or newer), zip, and ANDROID_HOME
# pointing to an Android SDK with build-tools and one platform, and Python 3.
# A release sets VERSION, VERSION_CODE, KEYSTORE, KEYSTORE_PASSWORD, KEY_ALIAS and KEY_PASSWORD.
set -eu
cd "$(dirname "$0")"
sdk="${ANDROID_HOME:?set ANDROID_HOME to your Android SDK}"
tools=$(ls -d "$sdk"/build-tools/* | sort -V | tail -1)
jar=$(ls "$sdk"/platforms/android-*/android.jar | sort -V | tail -1)
rm -rf build && mkdir -p build/classes build/java
version="${VERSION:-0.0.0-dev}"

# The pages, and the strings in every language, come from the same files as the desktop's.
python3 ../bundle.py --out build/shared --version "$version"
"$tools/aapt2" compile --dir res -o build/res.zip
"$tools/aapt2" compile --dir build/shared/res -o build/strings.zip
"$tools/aapt2" link -o build/unsigned.apk -I "$jar" --manifest AndroidManifest.xml -A build/shared/assets \
    --java build/java --replace-version --version-code "${VERSION_CODE:-1}" --version-name "$version" \
    build/res.zip build/strings.zip

javac --release 11 -classpath "$jar" -d build/classes src/dev/commander/guest/*.java \
    shared/dev/commander/guest/*.java build/java/dev/commander/guest/R.java
"$tools/d8" --min-api 26 --lib "$jar" --output build $(find build/classes -name '*.class')
(cd build && zip -q unsigned.apk classes.dex)
"$tools/zipalign" -f 4 build/unsigned.apk build/aligned.apk

# A local signing key, made once. Android only updates an app signed with the same key.
# Without KEYSTORE this is a throwaway password for that local key; a release passes its own.
key="${KEYSTORE:-$HOME/.commander/android.keystore}"
export KEYSTORE_PASSWORD="${KEYSTORE_PASSWORD:-commander}"
export KEY_PASSWORD="${KEY_PASSWORD:-$KEYSTORE_PASSWORD}"
alias_name="${KEY_ALIAS:-commander}"
if [ ! -f "$key" ]; then
    mkdir -p "$(dirname "$key")"
    keytool -genkeypair -keystore "$key" -storepass "$KEYSTORE_PASSWORD" -alias "$alias_name" \
        -keyalg RSA -keysize 2048 -validity 10000 -dname CN=Commander
fi
"$tools/apksigner" sign --ks "$key" --ks-pass env:KEYSTORE_PASSWORD --ks-key-alias "$alias_name" \
    --key-pass env:KEY_PASSWORD --out commander-guest.apk build/aligned.apk
echo "Built $(pwd)/commander-guest.apk"
