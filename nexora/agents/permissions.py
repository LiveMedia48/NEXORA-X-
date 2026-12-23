"""Explicit permission checks for agent tool execution."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolPermission:
    tool_name: str
    allowed: bool
    requires_approval: bool = True
    description: str = ""


class PermissionDenied(PermissionError):
    pass


class PermissionManager:
    def __init__(self) -> None:
        self._permissions: dict[str, ToolPermission] = {}

    def register(self, permission: ToolPermission) -> None:
        self._permissions[permission.tool_name] = permission

    def check(self, tool_name: str, approved: bool = False) -> ToolPermission:
        permission = self._permissions.get(tool_name)
        if permission is None or not permission.allowed:
            raise PermissionDenied(f"Tool '{tool_name}' is not permitted.")
        if permission.requires_approval and not approved:
            raise PermissionDenied(f"Tool '{tool_name}' requires explicit operator approval.")
        return permission

    def list_permissions(self) -> list[dict[str, object]]:
        return [
            {"tool_name": p.tool_name, "allowed": p.allowed,
             "requires_approval": p.requires_approval, "description": p.description}
            for p in self._permissions.values()
        ]


default_permissions = PermissionManager()
default_permissions.register(ToolPermission(
    tool_name="read_capabilities", allowed=True, requires_approval=False,
    description="Read the public capability catalog."
))

default_permissions.register(ToolPermission(
    tool_name="energy_balance", allowed=True, requires_approval=True,
    description="Run a bounded local energy-balance simulation."
))
