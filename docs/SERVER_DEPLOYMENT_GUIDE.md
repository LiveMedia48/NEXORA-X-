# NEXORA-X Server Deployment

Run FastAPI on a host reachable over the private LAN. Configure API_ACCESS_TOKEN and production identity settings as documented in DEPLOYMENT.md. Bind to a private interface or place the service behind a TLS reverse proxy. For Internet access, publish only the TLS proxy or use a private VPN. Never publish database or broker ports.

For horizontal task execution, configure POSTGRES_QUEUE_URL and deploy additional nexora-worker processes. PostgreSQL application and identity cutover remains staged work in PR #79.
