#!/usr/bin/env bash
set -euo pipefail

DEVICE_ID="${1:-}"
OUT="${2:-secrets/mtls}"
OUTPUT_SUFFIX="${3:-}"
[[ "$DEVICE_ID" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] \
  && [[ "$OUTPUT_SUFFIX" =~ ^[A-Za-z0-9._-]{0,32}$ ]] || {
  echo "Usage: bash scripts/issue-device-certificate.sh <device-id> [pki-directory] [output-suffix]" >&2
  exit 2
}
CA_KEY="$OUT/private/device-ca.key"
CA_CERT="$OUT/device-ca.crt"
[[ -f "$CA_KEY" && -f "$CA_CERT" ]] || {
  echo "Device CA not found; run scripts/bootstrap-mtls-pki.sh first" >&2
  exit 3
}
command -v openssl >/dev/null 2>&1 || { echo "openssl is required" >&2; exit 1; }
DEVICE_DIR="$OUT/devices/${DEVICE_ID}${OUTPUT_SUFFIX}"
if [[ -e "$DEVICE_DIR" ]]; then
  echo "Refusing to overwrite existing device material: $DEVICE_DIR" >&2
  exit 4
fi
umask 077
mkdir -p "$DEVICE_DIR"
chmod 700 "$DEVICE_DIR"
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 \
  -out "$DEVICE_DIR/device.key"
openssl req -new -key "$DEVICE_DIR/device.key" -subj "/CN=$DEVICE_ID" \
  -out "$DEVICE_DIR/device.csr"
cat > "$DEVICE_DIR/device.ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=clientAuth
subjectAltName=URI:urn:nexora:device:$DEVICE_ID
EOF
openssl x509 -req -in "$DEVICE_DIR/device.csr" -CA "$CA_CERT" \
  -CAkey "$CA_KEY" -CAcreateserial -days 90 -sha384 \
  -extfile "$DEVICE_DIR/device.ext" -out "$DEVICE_DIR/device.crt"
rm -f "$DEVICE_DIR/device.csr" "$DEVICE_DIR/device.ext"
chmod 600 "$DEVICE_DIR/device.key"
chmod 644 "$DEVICE_DIR/device.crt"
echo "Device certificate created: $DEVICE_DIR/device.crt"
echo "Keep the private key on that device only; never copy it to the Main Server."
echo "Enroll locally: nexora-zero-trust enroll --device-id '$DEVICE_ID' --tenant-id '<workspace-id>' --certificate '$DEVICE_DIR/device.crt' --ca-certificate '$CA_CERT'"
