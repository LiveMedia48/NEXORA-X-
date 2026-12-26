"""HMAC authentication for enrolled remote hardware agents."""
from __future__ import annotations
import hashlib
import hmac
import json
import os
import re


def get_agent_config(agent_id: str) -> dict | None:
    if not isinstance(agent_id,str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}",agent_id):
        return None
    raw=os.environ.get("NEXORA_HARDWARE_AGENT_KEYS","")
    if not raw or len(raw)>65536:
        return None
    try:
        data=json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data,dict):
        return None
    item=data.get(agent_id)
    if not isinstance(item,dict):
        return None
    secret=item.get("secret")
    workspace=item.get("workspace_id","default")
    if not isinstance(secret,str) or len(secret)<32 or len(secret)>512:
        return None
    if not isinstance(workspace,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",workspace):
        return None
    return {"secret":secret,"workspace_id":workspace}


def sign_agent_request(secret: str,timestamp: str,nonce: str,body: bytes) -> str:
    material=timestamp.encode("ascii")+b"."+nonce.encode("ascii")+b"."+body
    return hmac.new(secret.encode("utf-8"),material,hashlib.sha256).hexdigest()


def verify_agent_signature(secret: str,timestamp: str,nonce: str,body: bytes,signature: str) -> bool:
    if not isinstance(timestamp,str) or not timestamp.isdigit() or len(timestamp)>12:
        return False
    if not isinstance(nonce,str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}",nonce):
        return False
    if not isinstance(signature,str) or not re.fullmatch(r"[0-9a-f]{64}",signature):
        return False
    expected=sign_agent_request(secret,timestamp,nonce,body)
    return hmac.compare_digest(expected,signature)
