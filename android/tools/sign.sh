#!/bin/bash
# Create the upload key once and build the signed bundle for Google Play.
# The password is typed here and stays on this computer.
set -euo pipefail
cd "$(dirname "$0")/.."
export JAVA_HOME="${JAVA_HOME:-/Applications/Android Studio.app/Contents/jbr/Contents/Home}"
store="${HASSCAST_KEYSTORE:-$HOME/.android/hasscast-upload.jks}"

if [ ! -f keystore.properties ]; then
  if [ -f "$store" ]; then
    echo "The key already exists in $store. Enter its password."
  else
    echo "Choose a password for the upload key, 8 characters or more, and keep it in your password manager."
  fi
  read -rsp "Password: " KEY_PASSWORD; echo
  if [ ! -f "$store" ]; then
    read -rsp "Repeat the password: " again; echo
    [ "$KEY_PASSWORD" = "$again" ] || { echo "The passwords do not match."; exit 1; }
    [ "${#KEY_PASSWORD}" -ge 8 ] || { echo "Use 8 characters or more."; exit 1; }
  fi
  [[ "$KEY_PASSWORD" =~ ^[[:graph:]]+$ && "$KEY_PASSWORD" != *\\* ]] ||
    { echo "Use letters, numbers and symbols, without spaces or backslashes."; exit 1; }
  export KEY_PASSWORD
  if [ -f "$store" ]; then
    "$JAVA_HOME/bin/keytool" -list -keystore "$store" -storepass:env KEY_PASSWORD -alias upload >/dev/null ||
      { echo "The password does not open the key."; exit 1; }
  else
    mkdir -p "$(dirname "$store")"
    "$JAVA_HOME/bin/keytool" -genkeypair -keystore "$store" -storetype PKCS12 -alias upload \
      -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=HassCast" -storepass:env KEY_PASSWORD
    chmod 600 "$store"
  fi
  (
    umask 077
    printf 'storeFile=%s\nstorePassword=%s\nkeyAlias=upload\nkeyPassword=%s\n' \
      "$store" "$KEY_PASSWORD" "$KEY_PASSWORD" >keystore.properties
  )
  unset KEY_PASSWORD
fi

./gradlew --quiet bundleRelease
bundle=app/build/outputs/bundle/release/app-release.aab
"$JAVA_HOME/bin/jarsigner" -verify "$bundle" | grep -q "jar verified" || { echo "The bundle is not signed."; exit 1; }
echo "Ready: $PWD/$bundle"
echo "Keep a copy of $store in a safe place."
