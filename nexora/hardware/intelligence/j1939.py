"""Read-only SAE J1939 CAN telemetry decoder using an operator-supplied DBC."""
from __future__ import annotations
import argparse
import json
import math
import time
from datetime import datetime,timezone
from pathlib import Path
from typing import Any


def decode_j1939_signals(*,channel:str,dbc_path:str,signal_allowlist:list[str],
                         interface:str="socketcan",timeout_seconds:float=2.0,
                         max_frames:int=250)->dict[str,Any]:
    if not isinstance(channel,str) or not channel.strip() or len(channel)>128:
        raise ValueError("CAN channel is required")
    if interface not in {"socketcan","pcan","vector","kvaser","ixxat","virtual"}:
        raise ValueError("unsupported CAN interface")
    if not 0.1<=float(timeout_seconds)<=10:
        raise ValueError("timeout_seconds must be between 0.1 and 10")
    if not 1<=int(max_frames)<=1000:
        raise ValueError("max_frames must be between 1 and 1000")
    if not isinstance(signal_allowlist,list) or not 1<=len(signal_allowlist)<=128:
        raise ValueError("signal_allowlist must contain 1 to 128 signal names")
    if any(not isinstance(x,str) or not x.strip() or len(x)>128 for x in signal_allowlist):
        raise ValueError("invalid signal name")
    if len(set(signal_allowlist))!=len(signal_allowlist):
        raise ValueError("duplicate signal names are not allowed")
    path=Path(dbc_path)
    if not path.is_file() or path.stat().st_size>10*1024*1024:
        raise ValueError("DBC must be an existing file no larger than 10 MiB")
    try:
        import can
        import cantools
    except ImportError as exc:
        raise RuntimeError("Install NEXORA-X hardware extras including python-can and cantools") from exc
    database=cantools.database.load_file(str(path),strict=True)
    bus=can.Bus(interface=interface,channel=channel,receive_own_messages=False)
    started=time.monotonic()
    deadline=started+float(timeout_seconds)
    frames=0
    decoded={}
    try:
        while frames<max_frames and time.monotonic()<deadline:
            message=bus.recv(timeout=max(0.01,min(0.25,deadline-time.monotonic())))
            if message is None: continue
            frames+=1
            if not bool(getattr(message,"is_extended_id",False)):
                continue
            try:
                signals=database.decode_message(int(message.arbitration_id),bytes(message.data),
                                                 decode_choices=False)
            except (KeyError,ValueError,TypeError):
                continue
            for name,value in signals.items():
                if name not in signal_allowlist or isinstance(value,bool):
                    continue
                if isinstance(value,(int,float)) and math.isfinite(float(value)):
                    decoded[name]=float(value)
    finally:
        bus.shutdown()
    return {"protocol":"SAE J1939/DBC","read_only":True,"frames_received":frames,
            "metrics":decoded,"timestamp":datetime.now(timezone.utc).isoformat(),
            "dbc_file_name":path.name,"interface":interface,"channel":channel,
            "note":"Only allow-listed numeric DBC signals from received extended CAN frames are returned; no frames were transmitted."}


def main():
    parser=argparse.ArgumentParser(description="Decode allow-listed SAE J1939 signals from read-only CAN frames")
    parser.add_argument("--channel",required=True)
    parser.add_argument("--dbc",required=True)
    parser.add_argument("--profile-id",required=True)
    parser.add_argument("--signals",required=True,help="comma-separated DBC signal names")
    parser.add_argument("--interface",default="socketcan")
    parser.add_argument("--timeout",type=float,default=2.0)
    parser.add_argument("--max-frames",type=int,default=250)
    parser.add_argument("--output",default="telemetry.json")
    args=parser.parse_args()
    result=decode_j1939_signals(channel=args.channel,dbc_path=args.dbc,
        signal_allowlist=[x.strip() for x in args.signals.split(",") if x.strip()],
        interface=args.interface,timeout_seconds=args.timeout,max_frames=args.max_frames)
    if not result["metrics"]:
        parser.error("No allow-listed signals were decoded; check the DBC, signal names and CAN traffic.")
    sample={"profile_id":args.profile_id,"timestamp":result["timestamp"],"metrics":result["metrics"]}
    target=Path(args.output)
    existing=[]
    if target.exists():
        if target.stat().st_size>512*1024: parser.error("output telemetry file exceeds 512 KiB")
        try: existing=json.loads(target.read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError): parser.error("existing output must be a valid JSON list")
        if not isinstance(existing,list): parser.error("existing output must be a JSON list")
    existing=[sample]
    target.write_text(json.dumps(existing,ensure_ascii=False,allow_nan=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"read_only":True,"frames_received":result["frames_received"],
                      "metrics":result["metrics"],"output":str(target)}))


if __name__=="__main__":
    main()
