# NEXORA-X Network Connectivity

Ethernet, switched LAN and Wi-Fi are equivalent at the application layer when the client can route to the server. The node agent uses HTTPS with certificate verification. Plain HTTP is accepted only for loopback development. Remote access must use a TLS reverse proxy or private VPN. Do not publish PostgreSQL, Redis or internal worker ports.

When Internet access is unavailable but LAN remains available, clients can continue to reach the server by its private LAN address. Offline write synchronization is not implemented in this release. QUIC, satellite and future 6G/7G links are future transport adapters, not currently implemented integrations.
