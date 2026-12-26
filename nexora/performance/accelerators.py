"""Optional accelerator telemetry with evidence-labelled capability states."""
from __future__ import annotations
from threading import RLock
from typing import Any, Callable
Probe = Callable[[], dict[str, Any]]
_lock = RLock()
_probes: dict[str, Probe] = {}
def register_accelerator_probe(name: str, probe: Probe) -> None:
    key=name.strip().lower()
    if not key or len(key)>64 or not callable(probe): raise ValueError("A probe name and callable are required")
    with _lock: _probes[key]=probe
def unregister_accelerator_probe(name: str) -> bool:
    with _lock: return _probes.pop(name.strip().lower(),None) is not None
def _nvidia_probe() -> dict[str, Any]:
    try: import pynvml
    except ImportError:
        return {"vendor":"NVIDIA","device_type":"GPU","state":"Unknown","reason":"NVML Python binding is not installed; no GPU identity is asserted."}
    initialized=False
    try:
        pynvml.nvmlInit(); initialized=True
        devices=[]
        for index in range(pynvml.nvmlDeviceGetCount()):
            handle=pynvml.nvmlDeviceGetHandleByIndex(index)
            name=pynvml.nvmlDeviceGetName(handle); memory=pynvml.nvmlDeviceGetMemoryInfo(handle)
            try: utilization=int(pynvml.nvmlDeviceGetUtilizationRates(handle).gpu)
            except Exception: utilization=None
            devices.append({"index":index,"name":name.decode("utf-8","replace") if isinstance(name,bytes) else str(name),
                "memory_total_bytes":int(memory.total),"memory_used_bytes":int(memory.used),
                "memory_free_bytes":int(memory.free),"utilization_percent":utilization})
        return {"vendor":"NVIDIA","device_type":"GPU","state":"Verified" if devices else "Unknown","evidence":["NVML runtime query"],"devices":devices}
    except Exception as exc:
        return {"vendor":"NVIDIA","device_type":"GPU","state":"Partial","reason":f"NVML probe failed: {type(exc).__name__}"}
    finally:
        if initialized:
            try: pynvml.nvmlShutdown()
            except Exception: pass
def accelerator_snapshot() -> dict[str, Any]:
    with _lock: probes=dict(_probes)
    probes.setdefault("nvidia_nvml",_nvidia_probe)
    results=[]
    for name,probe in probes.items():
        try:
            result=probe()
            if not isinstance(result,dict): raise TypeError("probe must return a dictionary")
            results.append({"adapter":name,**result})
        except Exception as exc:
            results.append({"adapter":name,"state":"Partial","reason":f"Adapter failed: {type(exc).__name__}"})
    if not any(item.get("device_type","").upper()=="NPU" for item in results):
        results.append({"adapter":"generic_npu","device_type":"NPU","state":"Unknown","reason":"No compatible vendor NPU adapter is installed or registered."})
    return {"items":results,"count":len(results)}
