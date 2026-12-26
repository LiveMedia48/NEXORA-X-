"""Least-privilege remote hardware inventory agent.

The agent only submits local OS inventory. It does not expose a shell, accept
commands from the server, pair devices, or perform hardware writes.
"""
from __future__ import annotations
import argparse
import hashlib
import hmac
import json
import os
import secrets
import socket
import time
import urllib.request
from pathlib import Path
from .discovery import discover


def _inventory(report):
    groups=("usb_devices","pci_devices","usb_hid_devices","serial_ports",
            "audio_devices","bluetooth_le_devices","video_capture_devices","network_interfaces")
    rows=[]
    for group in groups:
        for item in report.get(group,[])[:256]:
            if not isinstance(item,dict): continue
            safe={k:v for k,v in item.items() if k not in {"address","addresses","serial","serial_number","serial_number_present"}}
            rows.append({"category":group,"observation":safe})
            if len(rows)>=512: return rows
    return rows


def send_report(server_url,agent_id,secret,host_id,timeout=10,telemetry=None):
    report=discover()
    payload={"host_id":host_id,"inventory":_inventory(report),"telemetry":telemetry or []}
    body=json.dumps(payload,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
    timestamp=str(int(time.time()))
    nonce=secrets.token_urlsafe(24)
    material=timestamp.encode("ascii")+b"."+nonce.encode("ascii")+b"."+body
    signature=hmac.new(secret.encode("utf-8"),material,hashlib.sha256).hexdigest()
    url=server_url.rstrip("/")+"/api/v1/hardware-intelligence/agents/ingest"
    request=urllib.request.Request(url,data=body,method="POST",headers={
        "Content-Type":"application/json","X-Nexora-Agent":agent_id,
        "X-Nexora-Timestamp":timestamp,"X-Nexora-Nonce":nonce,
        "X-Nexora-Signature":signature})
    with urllib.request.urlopen(request,timeout=timeout) as response:
        if response.status!=200: raise RuntimeError("server rejected hardware inventory report")
        return json.loads(response.read(65536).decode("utf-8"))


def main():
    parser=argparse.ArgumentParser(description="NEXORA-X restricted remote hardware inventory agent")
    parser.add_argument("--interval",type=int,default=0,help="repeat inventory sync every N seconds (minimum 30); default is once")
    parser.add_argument("--telemetry-file",help="optional JSON file containing a list of {profile_id,timestamp,metrics} samples from a local vendor adapter")
    args=parser.parse_args()
    if args.interval and args.interval<30: parser.error("--interval must be 0 or at least 30 seconds")
    server=os.environ.get("NEXORA_SERVER_URL","").strip()
    agent=os.environ.get("NEXORA_HARDWARE_AGENT_ID","").strip()
    secret=os.environ.get("NEXORA_HARDWARE_AGENT_SECRET","")
    host=os.environ.get("NEXORA_HARDWARE_HOST_ID",socket.gethostname()).strip()
    if not server.startswith(("https://","http://127.0.0.1","http://localhost")):
        parser.error("NEXORA_SERVER_URL must use HTTPS (HTTP is allowed only for localhost)")
    if not agent or len(agent)>96 or len(secret)<32 or not host:
        parser.error("Set NEXORA_HARDWARE_AGENT_ID, a 32+ character NEXORA_HARDWARE_AGENT_SECRET and NEXORA_HARDWARE_HOST_ID")
    telemetry=[]
    if args.telemetry_file:
        path=Path(args.telemetry_file)
        if path.stat().st_size>512*1024: parser.error("telemetry file exceeds 512 KiB")
        try: telemetry=json.loads(path.read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError): parser.error("telemetry file must be valid UTF-8 JSON")
        if not isinstance(telemetry,list) or len(telemetry)>256: parser.error("telemetry file must contain a JSON list of at most 256 samples")
    while True:
        result=send_report(server,agent,secret,host,telemetry=telemetry)
        print(json.dumps({"accepted":result.get("accepted"),"inventory_items":result.get("inventory_items"),
                          "received_at":result.get("received_at")}))
        if not args.interval: break
        time.sleep(args.interval)


if __name__=="__main__":
    main()
