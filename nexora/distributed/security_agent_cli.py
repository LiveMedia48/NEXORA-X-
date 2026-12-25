"""Command-line entry point for the NEXORA-X security monitoring agent."""
from __future__ import annotations
import argparse, os, signal, threading
from nexora.distributed.security_forwarder import SecurityEventForwarder, SecurityMonitorAgent
from nexora.security.agents.os_adapters import current_os_adapter

def main() -> None:
    parser = argparse.ArgumentParser(description="NEXORA-X endpoint security log forwarder")
    parser.add_argument("--server", default=os.getenv("NEXORA_SERVER_URL"))
    parser.add_argument("--token", default=os.getenv("NEXORA_NODE_TOKEN"))
    parser.add_argument("--cert", default=os.getenv("NEXORA_CLIENT_CERT"))
    parser.add_argument("--key", default=os.getenv("NEXORA_CLIENT_KEY"))
    parser.add_argument("--ca", default=os.getenv("NEXORA_CA_BUNDLE"))
    parser.add_argument("--spool", default=os.getenv("NEXORA_SECURITY_SPOOL", "data/security-spool.db"))
    parser.add_argument("--spool-key", default=os.getenv("NEXORA_SECURITY_SPOOL_KEY"))
    parser.add_argument("--interval", type=float, default=15.0)
    args = parser.parse_args()
    if not all((args.server,args.token,args.cert,args.key,args.spool_key)):
        parser.error("Configure NEXORA_SERVER_URL, NEXORA_NODE_TOKEN, NEXORA_CLIENT_CERT, NEXORA_CLIENT_KEY and NEXORA_SECURITY_SPOOL_KEY")
    try:
        spool_key = bytes.fromhex(args.spool_key)
    except ValueError:
        parser.error("NEXORA_SECURITY_SPOOL_KEY must be 64 hex characters")
    sender = SecurityEventForwarder(args.server,args.token,(args.cert,args.key),
        verify=args.ca or True,spool_path=args.spool,spool_encryption_key=spool_key)
    agent = SecurityMonitorAgent(sender,current_os_adapter(),interval=args.interval)
    stop = threading.Event()
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    if hasattr(signal,"SIGTERM"):
        signal.signal(signal.SIGTERM,lambda *_:stop.set())
    try:
        agent.run(stop)
    finally:
        sender.close()

if __name__ == "__main__":
    main()
