"""Request-scoped workspace selection for tenant-isolated application storage."""
from __future__ import annotations

from contextvars import ContextVar, Token
import re

_WORKSPACE_ID = ContextVar("nexora_workspace_id", default="default")
_VALID_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def set_current_workspace(workspace_id: str) -> Token:
    if not isinstance(workspace_id, str) or not _VALID_ID.fullmatch(workspace_id):
        raise ValueError("Invalid workspace identifier")
    return _WORKSPACE_ID.set(workspace_id)


def reset_current_workspace(token: Token) -> None:
    _WORKSPACE_ID.reset(token)


def get_current_workspace() -> str:
    return _WORKSPACE_ID.get()
