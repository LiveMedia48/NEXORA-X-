#!/usr/bin/env bash
set -euo pipefail

OUT="${1:-secrets/mtls}"
[[ -d "$OUT" ]] || { echo "PKI directory not found: $OUT" >&2; exit 2; }
[[ "$(id -u)" -eq 0 ]] || {
  echo "Run this command with sudo; the API container runs as UID:GID 10001:10001." >&2
  exit 3
}

# The API process needs only its upstream server key and its dedicated
# healthcheck client key. The gateway and CA signing keys remain root-only.
chown root:10001 "$OUT"
chmod 0750 "$OUT"

for file in api-server.key healthcheck-client.key; do
  [[ -f "$OUT/$file" ]] || { echo "Missing required key: $OUT/$file" >&2; exit 4; }
  chown 10001:10001 "$OUT/$file"
  chmod 0400 "$OUT/$file"
done

for file in gateway-server.key gateway-client.key; do
  [[ -f "$OUT/$file" ]] || { echo "Missing required key: $OUT/$file" >&2; exit 4; }
  chown root:root "$OUT/$file"
  chmod 0400 "$OUT/$file"
done

if [[ -d "$OUT/private" ]]; then
  chown -R root:root "$OUT/private"
  chmod 0700 "$OUT/private"
  find "$OUT/private" -type f -name '*.key' -exec chmod 0400 {} +
fi

for file in "$OUT"/*.crt; do
  [[ -f "$file" ]] || continue
  chown root:10001 "$file"
  chmod 0640 "$file"
done

echo "mTLS file permissions prepared for API UID:GID 10001:10001 and root-run Caddy."
echo "Device private keys under $OUT/devices were not changed or mounted into containers."
