"""Explicit API compatibility policy for core and extension contracts."""
from dataclasses import dataclass

@dataclass(frozen=True, order=True, slots=True)
class ApiVersion:
    major: int
    minor: int = 0
    @classmethod
    def parse(cls, value: str) -> "ApiVersion":
        if not isinstance(value, str): raise ValueError("API version must be a string")
        parts = value.split(".")
        if len(parts) not in (1, 2) or any(not part.isdigit() for part in parts): raise ValueError("API version must use MAJOR or MAJOR.MINOR notation")
        major, minor = int(parts[0]), int(parts[1]) if len(parts) == 2 else 0
        if major < 1: raise ValueError("API major version must be at least 1")
        return cls(major, minor)

def is_compatible(client_version: str, server_version: str) -> bool:
    client, server = ApiVersion.parse(client_version), ApiVersion.parse(server_version)
    return client.major == server.major and client.minor <= server.minor
