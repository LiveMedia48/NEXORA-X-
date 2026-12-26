# NEXORA-X mTLS Gateway Deployment

This overlay adds a concrete Caddy edge gateway and mutually authenticated TLS
between Caddy and the FastAPI application. It is opt-in; the base Compose file
remains unchanged for local development.

## 1. Create the private PKI

Run from the repository root on the Main Server:

```bash
bash scripts/bootstrap-mtls-pki.sh nexora.example.internal
```

Replace the example domain with the DNS name clients will use. The script
creates a service CA, a separate device-client CA, a gateway server certificate,
an API upstream server certificate and a gateway-to-API client certificate.
It refuses to overwrite existing PKI material.

The generated service CA is private. Install `secrets/mtls/service-ca.crt` in
the client devices' trusted root store if using the generated gateway server
certificate. For a public DNS name, you may replace only the gateway server
certificate/key with a publicly trusted certificate while retaining the
`client_auth` policy in the Caddyfile.

Keep `secrets/mtls/private/*.key` offline after signing. Back up CA private
keys separately from the server. The device CA private key is needed only for
issuing and rotating device certificates; never mount it into Docker services.
The Compose overlay mounts individual leaf certificates and only the private
keys required by each service. It does not mount either CA signing key, any
client device private key, or the Caddy gateway private key into the API
container. A separate healthcheck client identity is used for the API's
internal health probe.

## 2. Configure the proxy secret

Generate a unique secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set these values in a protected `.env` file (permissions `0600`):

```dotenv
NEXORA_DOMAIN=nexora.example.internal
NEXORA_MTLS_PROXY_TOKEN=<generated-random-secret>
```

Do not commit `.env` or anything under `secrets/`.

## 3. Issue and enroll each client device

Issue a unique client certificate for each client:

```bash
bash scripts/issue-device-certificate.sh workstation-01
```

Transfer `secrets/mtls/devices/workstation-01/device.crt` and its matching
private key securely to that device. Do not copy the private key to the Main
Server or another client. Enroll the certificate on the Main Server:

```bash
nexora-zero-trust enroll \
  --device-id workstation-01 \
  --tenant-id default \
  --certificate secrets/mtls/devices/workstation-01/device.crt \
  --ca-certificate secrets/mtls/device-ca.crt
```

Prepare least-privilege ownership for the non-root API container:

```bash
sudo bash scripts/prepare-mtls-file-permissions.sh
```

The API runs as UID:GID `10001:10001`; only its upstream server key and a
separate healthcheck client key are readable by that identity. Caddy retains
the gateway private keys as root. CA signing keys remain root-only and are
never mounted into either container.

The CLI validates issuer, CA constraints, validity period, digital-signature
key usage, clientAuth EKU and the CA signature before enrollment. Repeat with
a unique device ID and workspace ID for each client. Device certificates
expire after 90 days. For renewal, issue a replacement with the same device
identity and a distinct output suffix, transfer its private key securely, then
rotate the existing enrollment on the Main Server:

```bash
bash scripts/issue-device-certificate.sh workstation-01 secrets/mtls -renewal-2027
nexora-zero-trust rotate \
  --device-id workstation-01 \
  --certificate secrets/mtls/devices/workstation-01-renewal-2027/device.crt \
  --ca-certificate secrets/mtls/device-ca.crt
```

Rotation replaces the stored fingerprint and immediately revokes all active
sessions for that device. The device must authenticate again using the new
certificate. Revoke the device entirely if it is lost or compromised.

## 4. Start the strict deployment

Ensure the Docker host firewall allows inbound TCP 443 only from the required
client networks, and does not expose 8000, Docker, Redis, PostgreSQL, SSH or
management ports to client networks.

```bash
docker compose -f docker-compose.yml -f docker-compose.mtls.yml config
docker compose -f docker-compose.yml -f docker-compose.mtls.yml up -d --build
```

The overlay:
- Requires client certificates signed by the device CA at Caddy.
- Derives the SHA-256 fingerprint from the TLS-verified certificate; it does
  not trust client-supplied identity headers.
- Uses a gateway client certificate to connect to the API over HTTPS.
- Makes Uvicorn require that gateway client certificate.
- Restricts the API's trusted proxy identity to Caddy's static container IP.
- Keeps the API's existing host port bound to loopback; direct requests are
  rejected by strict proxy identity checks.
- Keeps Caddy off the protected-data network; Redis and PostgreSQL remain
  isolated there.

The overlay reserves `172.31.240.0/24` for `app_ingress`. Change the subnet,
Caddy static address and `TRUSTED_PROXY_IPS` together if this conflicts with
an existing Docker or LAN route. Do not broaden the trusted proxy CIDR to an
entire LAN.

## 5. Verify

From an enrolled client, verify the server certificate and present the device
certificate/private key:

```bash
curl --cacert service-ca.crt \
  --cert device.crt --key device.key \
  https://nexora.example.internal/ready
```

A client without a trusted device certificate must fail the TLS handshake.
A trusted-but-not-enrolled certificate may complete TLS but must receive 403
for protected API requests. A revoked or expired device must not gain access.

Run `nexora-zero-trust list --tenant-id default` on the Main Server to inspect
enrollment state. Revoke a compromised device immediately:

```bash
nexora-zero-trust revoke --device-id workstation-01
```

## Operational caveats

- The included PKI scripts are a bootstrap for a controlled deployment, not a
  replacement for a managed enterprise CA, automated renewal, CRL/OCSP, HSM,
  certificate inventory or formal key ceremony.
- App-level device revocation is enforced on every protected API request;
  certificate revocation at the TLS edge still requires an operational CRL or
  OCSP policy if the CA's revocation process requires it.
- The generated CA root keys are highly sensitive. Move them offline and
  establish tested rotation and recovery procedures.
- The Compose network is container segmentation, not host firewall/VLAN
  isolation. Host firewall and cloud/network ACLs must be configured separately.
- Do not treat a successful `docker compose config` or `/ready` response as a
  penetration test or proof of full zero-trust compliance.
