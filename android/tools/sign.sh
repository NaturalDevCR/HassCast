#!/bin/bash
# Create the upload key once and build the signed bundle for Google Play.
# The password is typed here and stays on this computer.
set -euo pipefail
cd "$(dirname "$0")/.."
export JAVA_HOME="${JAVA_HOME:-/Applications/Android Studio.app/Contents/jbr/Contents/Home}"
store="${HASSCAST_KEYSTORE:-$HOME/.android/hasscast-upload.jks}"

if [ ! -f keystore.properties ]; then
  if [ -f "$store" ]; then
    echo "La clave ya existe en $store. Escribe su contraseña."
  else
    echo "Elige una contraseña para la clave de subida, de 8 caracteres o más, y guárdala en tu gestor."
  fi
  read -rsp "Contraseña: " KEY_PASSWORD; echo
  if [ ! -f "$store" ]; then
    read -rsp "Repite la contraseña: " again; echo
    [ "$KEY_PASSWORD" = "$again" ] || { echo "Las contraseñas no coinciden."; exit 1; }
    [ "${#KEY_PASSWORD}" -ge 8 ] || { echo "Usa 8 caracteres o más."; exit 1; }
  fi
  [[ "$KEY_PASSWORD" =~ ^[[:graph:]]+$ && "$KEY_PASSWORD" != *\\* ]] ||
    { echo "Usa letras, números y símbolos, sin espacios ni barra invertida."; exit 1; }
  export KEY_PASSWORD
  if [ -f "$store" ]; then
    "$JAVA_HOME/bin/keytool" -list -keystore "$store" -storepass:env KEY_PASSWORD -alias upload >/dev/null ||
      { echo "La contraseña no abre la clave."; exit 1; }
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
"$JAVA_HOME/bin/jarsigner" -verify "$bundle" | grep -q "jar verified" || { echo "El paquete no está firmado."; exit 1; }
echo "Listo: $PWD/$bundle"
echo "Guarda una copia de $store en un lugar seguro."
