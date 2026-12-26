# Main Server host and network isolation

The Compose mTLS overlay enforces certificate identity at the application edge
and separates the app-ingress network from protected-data services. It cannot
configure the host firewall, physical switches, VLANs, VPN, cloud security
groups or out-of-band management network. Those controls must be applied by
the infrastructure administrator.

## Minimum host firewall policy

Use a dedicated management VPN/subnet. Replace the example subnet before
running commands. On a remote server, first confirm the SSH allow rule matches
your actual management source; do not enable a default-deny policy until that
rule has been verified from a second management session.

Example UFW policy:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from <ADMIN_VPN_CIDR> to any port 22 proto tcp
sudo ufw allow 443/tcp
sudo ufw deny 8000/tcp
sudo ufw deny 6379/tcp
sudo ufw deny 5432/tcp
sudo ufw status numbered
```

Enable UFW only after validating the management allow rule. Do not expose SSH
to all internet sources. Prefer VPN or a separate bastion for management.

Docker-published ports may be processed by Docker's forwarding/NAT rules rather
than the host INPUT chain. In the mTLS overlay, only Caddy publishes TCP 443
on all interfaces; the API's 8000 mapping remains bound to loopback, and Redis
and PostgreSQL have no published host ports. Verify actual bindings:

```bash
docker compose -f docker-compose.yml -f docker-compose.mtls.yml ps
docker port nexora-x
docker port nexora-redis
docker port nexora-postgres-queue
```

The Redis and PostgreSQL port commands should return no published bindings.
The API should show only a loopback host binding for 8000. If your deployment
adds ports, worker replicas or another gateway, update firewall and network
policy before deployment.

## Required segmentation

| Segment | Permitted traffic |
|---|---|
| Client access | TCP 443 to the mTLS gateway only |
| Application ingress | Caddy to API; only explicitly required application services |
| Protected data | API/worker to Redis and PostgreSQL; no client or Caddy ingress |
| Management | VPN/bastion to approved host administration endpoints |
| Backup | Main Server to backup target over a separate restricted path; no client ingress |
| Audit export | Application/audit forwarder to remote append-only/WORM collector |

Do not bridge client, management and backup VLANs. Restrict inter-VLAN flows
with default-deny ACLs on the router/firewall. Do not expose Docker Engine,
containerd, SSH/RDP, metrics, Redis, PostgreSQL, database files or backup
credentials to client devices. Docker group membership is effectively host
root and must be treated as privileged administration.

## Qualification checklist

- [ ] Only TCP 443 is reachable from client VLANs.
- [ ] Host SSH/RDP is reachable only from the management VPN/bastion.
- [ ] API 8000 is loopback-only and requires the gateway client certificate.
- [ ] Redis and PostgreSQL have no host-published ports.
- [ ] Caddy is not attached to the protected-data network.
- [ ] API and worker have only required protected-data connectivity.
- [ ] Backup credentials and backup network are independent of client credentials.
- [ ] Audit records are exported to an independently administered append-only/WORM system.
- [ ] A restore drill and a client-compromise lateral-movement exercise are recorded.

Do not apply firewall rules from an unverified template on a production host.
Validate routes, management access and Docker forwarding behaviour in a
maintenance window and keep out-of-band recovery access available.
