#!/usr/bin/env bash
set -euo pipefail

DOMAIN="${1:-${NEXORA_DOMAIN:-nexora.example.internal}}"
OUT="${2:-secrets/mtls}"
command -v openssl >/dev/null 2>&1 || { echo "openssl is required" >&2; exit 1; }
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Invalid DNS domain" >&2; exit 2; }
if [[ -e "$OUT/service-ca.crt" || -e "$OUT/device-ca.crt" ]]; then
  echo "Refusing to overwrite existing PKI material in $OUT" >&2
  exit 3
fi

umask 077
mkdir -p "$OUT/private"
chmod 700 "$OUT" "$OUT/private"

make_ca() {
  local name="$1" subject="$2"
  openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-384 \
    -out "$OUT/private/$name.key"
  openssl req -x509 -new -sha384 -key "$OUT/private/$name.key" \
    -days 3650 -subj "$subject" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -out "$OUT/$name.crt"
}

issue_service_cert() {
  local name="$1" cn="$2" san="$3" eku="$4"
  openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 \
    -out "$OUT/$name.key"
  openssl req -new -key "$OUT/$name.key" -subj "/CN=$cn" \
    -out "$OUT/$name.csr"
  cat > "$OUT/$name.ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyAgreement
extendedKeyUsage=$eku
subjectAltName=$san
EOF
  openssl x509 -req -in "$OUT/$name.csr" \
    -CA "$OUT/service-ca.crt" -CAkey "$OUT/private/service-ca.key" \
    -CAcreateserial -days 397 -sha384 -extfile "$OUT/$name.ext" \
    -out "$OUT/$name.crt"
  rm -f "$OUT/$name.csr" "$OUT/$name.ext"
}

make_ca service-ca "/CN=NEXORA-X Service CA"
make_ca device-ca "/CN=NEXORA-X Device CA"
issue_service_cert gateway-server "$DOMAIN" "DNS:$DOMAIN" "serverAuth"
issue_service_cert api-server "nexora" "DNS:nexora" "serverAuth"
issue_service_cert gateway-client "nexora-mtls-gateway" "URI:urn:nexora:service:mtls-gateway" "clientAuth"
issue_service_cert healthcheck-client "nexora-healthcheck" "URI:urn:nexora:service:healthcheck" "clientAuth"

chmod 600 "$OUT"/private/*.key "$OUT"/*.key
chmod 644 "$OUT"/*.crt
echo "PKI created in $OUT"
echo "Import $OUT/service-ca.crt into client trust stores for $DOMAIN."
echo "Keep $OUT/private/*.key offline; they are CA signing keys."
echo "Issue individual device certificates with: bash scripts/issue-device-certificate.sh <device-id> [$OUT]"
