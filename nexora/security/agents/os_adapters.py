"""Best-effort read-only OS security log adapters.

Adapters return only records exposed by the host OS and current user privileges.
They never claim comprehensive EDR, firmware or network inspection.
"""
from __future__ import annotations
import json, platform, subprocess, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

class AdapterUnavailable(RuntimeError):
    pass

class BaseOSAdapter:
    source = "os-log"
    def _run(self, args: list[str], timeout: int = 15) -> str:
        try:
            result = subprocess.run(args, capture_output=True, text=True,
                                    timeout=timeout, check=False, shell=False)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise AdapterUnavailable(str(exc)) from exc
        if result.returncode != 0:
            raise AdapterUnavailable(result.stderr.strip()[:300] or "OS log provider rejected query")
        return result.stdout

    @staticmethod
    def _timestamp(value: str | None) -> str | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return None
            return parsed.astimezone(timezone.utc).isoformat()
        except ValueError:
            return None

    def collect(self, limit: int = 100) -> list[dict[str, Any]]:
        raise NotImplementedError

class LinuxJournalAdapter(BaseOSAdapter):
    source = "linux-journald"
    _security_processes = {"sshd","sudo","su","login","systemd-logind","audit","polkitd"}

    def collect(self, limit: int = 100) -> list[dict[str, Any]]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        output = self._run(["journalctl","--since=-5min","--output=json",
                            "--lines",str(limit),"--no-pager"])
        events = []
        for line in output.splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            process = str(row.get("SYSLOG_IDENTIFIER") or row.get("_COMM") or "")
            if process.casefold() not in self._security_processes:
                continue
            raw_time = row.get("__REALTIME_TIMESTAMP")
            try:
                occurred = datetime.fromtimestamp(int(raw_time)/1_000_000,timezone.utc).isoformat()
            except (TypeError,ValueError,OverflowError):
                continue
            priority = str(row.get("PRIORITY","6"))
            severity = "critical" if priority in {"0","1"} else "high" if priority=="2" else "medium" if priority=="3" else "low"
            events.append({"occurred_at":occurred,"category":"authentication",
                "severity":severity,"event_type":"journal_"+process[:80],
                "source":self.source,"details":{"message":str(row.get("MESSAGE",""))[:4000],
                "unit":str(row.get("_SYSTEMD_UNIT",""))[:128]}})
        return events

class MacOSUnifiedLogAdapter(BaseOSAdapter):
    source = "macos-unified-log"
    def collect(self, limit: int = 100) -> list[dict[str, Any]]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        predicate = 'process == "authd" OR process == "loginwindow" OR process == "sudo" OR eventMessage CONTAINS[c] "authentication"'
        output = self._run(["log","show","--last","5m","--style","json",
                            "--predicate",predicate,"--info","--debug"])
        try:
            rows = json.loads(output)
        except json.JSONDecodeError as exc:
            raise AdapterUnavailable("macOS log output was not valid JSON") from exc
        events = []
        for row in rows[-limit:]:
            timestamp = self._timestamp(row.get("timestamp"))
            if not timestamp:
                continue
            process = str(row.get("process","unknown"))[:80]
            events.append({"occurred_at":timestamp,"category":"authentication",
                "severity":"medium","event_type":"unified_log_"+process,
                "source":self.source,"details":{"message":str(row.get("eventMessage",""))[:4000],
                "process":process}})
        return events

class WindowsSecurityLogAdapter(BaseOSAdapter):
    source = "windows-security-eventlog"
    _event_types = {"4624":"login_success","4625":"login_failed",
                    "4672":"special_privileges_assigned","4688":"process_created",
                    "4697":"service_installed","4720":"account_created",
                    "4728":"group_member_added","1102":"security_log_cleared"}

    def collect(self, limit: int = 100) -> list[dict[str, Any]]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        output = self._run(["wevtutil","qe","Security","/rd:true",
                            "/f:RenderedXml","/c:"+str(limit)])
        try:
            root = ET.fromstring(output)
        except ET.ParseError as exc:
            raise AdapterUnavailable("Windows Event Log output was not valid XML") from exc
        events = []
        for item in root.iter():
            if item.tag.rsplit("}",1)[-1] != "Event":
                continue
            system = next((x for x in item if x.tag.rsplit("}",1)[-1]=="System"),None)
            if system is None:
                continue
            event_id = next((x.text for x in system if x.tag.rsplit("}",1)[-1]=="EventID"),None)
            event_type = self._event_types.get(str(event_id))
            if not event_type:
                continue
            time_node = next((x for x in system.iter() if x.tag.rsplit("}",1)[-1]=="TimeCreated"),None)
            timestamp = self._timestamp(time_node.attrib.get("SystemTime") if time_node is not None else None)
            if not timestamp:
                continue
            events.append({"occurred_at":timestamp,"category":"authentication" if str(event_id) in {"4624","4625","4672"} else "system",
                "severity":"high" if str(event_id) in {"4625","1102"} else "medium",
                "event_type":event_type,"source":self.source,
                "details":{"event_id":str(event_id)}})
        return events

def current_os_adapter() -> BaseOSAdapter:
    system = platform.system().lower()
    if system == "windows":
        return WindowsSecurityLogAdapter()
    if system == "linux":
        return LinuxJournalAdapter()
    if system == "darwin":
        return MacOSUnifiedLogAdapter()
    raise AdapterUnavailable("No security event adapter is registered for this operating system")
