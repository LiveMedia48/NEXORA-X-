"""Heartbeat-only remote node agent with TLS and bounded reconnection."""
from __future__ import annotations
import argparse,os,signal,threading
from pathlib import Path
import httpx
class NodeAgent:
    def __init__(self,server_url,node_token,*,interval=20.0,timeout=5.0,verify_tls=True):
        if not server_url.startswith("https://") and not server_url.startswith(("http://127.0.0.1","http://localhost")):raise ValueError("Remote node connections require HTTPS; HTTP is allowed only for loopback testing")
        if not node_token or len(node_token)<32:raise ValueError("A valid node token is required")
        if not 5<=interval<=300 or not 1<=timeout<=30:raise ValueError("Invalid interval or timeout")
        self.url=server_url.rstrip("/")+"/api/v1/distributed/nodes/heartbeat"; self.interval=interval
        self.client=httpx.Client(timeout=timeout,verify=verify_tls,headers={"Authorization":f"Bearer {node_token}"}); self.stop_event=threading.Event()
    @staticmethod
    def telemetry():
        data={"cpu_percent":None,"memory_percent":None,"storage_free_bytes":None,"network_rx_bytes":None,"network_tx_bytes":None}
        try:
            import psutil
            data.update(cpu_percent=psutil.cpu_percent(interval=None),memory_percent=psutil.virtual_memory().percent,network_rx_bytes=psutil.net_io_counters().bytes_recv,network_tx_bytes=psutil.net_io_counters().bytes_sent)
        except ImportError:pass
        try:data["storage_free_bytes"]=__import__("shutil").disk_usage(Path.cwd()).free
        except OSError:pass
        return data
    def run(self):
        delay=1.0
        while not self.stop_event.is_set():
            try:self.client.post(self.url,json=self.telemetry()).raise_for_status(); delay=1.0; self.stop_event.wait(self.interval)
            except (httpx.HTTPError,OSError):self.stop_event.wait(delay); delay=min(delay*2,60.0)
    def stop(self):self.stop_event.set(); self.client.close()
def main():
    parser=argparse.ArgumentParser(description="NEXORA-X remote node heartbeat agent"); parser.add_argument("--server",default=os.getenv("NEXORA_SERVER_URL")); parser.add_argument("--token",default=os.getenv("NEXORA_NODE_TOKEN")); parser.add_argument("--interval",type=float,default=20.0); args=parser.parse_args()
    if not args.server or not args.token:parser.error("Set NEXORA_SERVER_URL and NEXORA_NODE_TOKEN or pass --server and --token")
    agent=NodeAgent(args.server,args.token,interval=args.interval); signal.signal(signal.SIGINT,lambda *_:agent.stop())
    if hasattr(signal,"SIGTERM"):signal.signal(signal.SIGTERM,lambda *_:agent.stop())
    try:agent.run()
    finally:agent.stop()
if __name__=="__main__":main()
