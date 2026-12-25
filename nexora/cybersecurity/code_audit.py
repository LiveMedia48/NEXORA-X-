"""Defensive AST-based static source audit; analyzed code is never executed."""
from __future__ import annotations

import ast
import re
from typing import Any


_SECRET_ASSIGNMENT = re.compile(
    r"""(?i)\b(api[_-]?key|secret|token|password)\b\s*[:=]\s*(['"])([^'"]{12,})\2"""
)


class _AuditVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.findings: list[dict[str, Any]] = []

    def add(self, node: ast.AST, rule: str, severity: str, message: str) -> None:
        self.findings.append({
            "rule": rule, "severity": severity,
            "line": getattr(node, "lineno", 1), "message": message,
        })

    @staticmethod
    def _dotted_name(node: ast.AST) -> str:
        parts: list[str] = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
        return ".".join(reversed(parts))

    def visit_Call(self, node: ast.Call) -> None:
        name = self._dotted_name(node.func)
        if name in {"eval", "exec"}:
            self.add(node, "DYN001", "high", "Dynamic code execution primitive detected.")
        if name == "os.system":
            self.add(node, "CMD001", "high", "Direct operating-system command execution detected.")
        if name in {"subprocess.run", "subprocess.Popen", "subprocess.call"}:
            if any(keyword.arg == "shell" and isinstance(keyword.value, ast.Constant)
                   and keyword.value.value is True for keyword in node.keywords):
                self.add(node, "CMD002", "high", "Subprocess call enables shell=True.")
        if name in {"pickle.load", "pickle.loads"}:
            self.add(node, "SER001", "high", "Unsafe pickle deserialization detected.")
        if name == "yaml.load":
            safe = any(keyword.arg == "Loader" and
                       self._dotted_name(keyword.value).endswith("SafeLoader")
                       for keyword in node.keywords)
            if not safe:
                self.add(node, "SER002", "high", "yaml.load is used without an explicit SafeLoader.")
        if name in {"hashlib.md5", "hashlib.sha1"}:
            self.add(node, "CRY001", "medium", "Weak hash function detected; do not use for password or integrity security.")
        if name.startswith(("requests.", "httpx.")):
            if any(keyword.arg == "verify" and isinstance(keyword.value, ast.Constant)
                   and keyword.value.value is False for keyword in node.keywords):
                self.add(node, "TLS001", "high", "TLS certificate verification is disabled.")
        if name in {"sqlite3.Cursor.execute", "cursor.execute", "db.execute", "conn.execute"}:
            first = node.args[0] if node.args else None
            if isinstance(first, ast.JoinedStr):
                self.add(node, "SQL001", "high", "SQL query is built with an f-string; use bound parameters.")
            elif isinstance(first, ast.BinOp) and isinstance(first.op, (ast.Add, ast.Mod)):
                self.add(node, "SQL001", "high", "SQL query is dynamically concatenated or interpolated; use bound parameters.")
            elif isinstance(first, ast.Call) and self._dotted_name(first.func).endswith(".format"):
                self.add(node, "SQL001", "high", "SQL query uses string formatting; use bound parameters.")
        self.generic_visit(node)


def audit_source(source: str) -> dict[str, Any]:
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must not be empty")
    if len(source.encode("utf-8")) > 1_000_000:
        raise ValueError("source must not exceed 1 MB")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        findings = [{
            "rule": "PARSE001", "severity": "medium",
            "line": exc.lineno or 1, "message": "Source could not be parsed; static checks were not run.",
        }]
        return {
            "parse_ok": False, "findings": findings,
            "summary": {"high": 0, "medium": 1, "low": 0, "total": 1},
            "scope": "Static heuristics only; not a full security review.",
        }
    visitor = _AuditVisitor()
    visitor.visit(tree)
    findings = list(visitor.findings)
    for line_number, line in enumerate(source.splitlines(), 1):
        if _SECRET_ASSIGNMENT.search(line):
            findings.append({
                "rule": "SEC001", "severity": "high", "line": line_number,
                "message": "Possible hard-coded credential detected; value is intentionally not returned.",
            })
    counts = {level: sum(item["severity"] == level for item in findings)
              for level in ("high", "medium", "low")}
    return {
        "parse_ok": True,
        "findings": sorted(findings, key=lambda item: (item["line"], item["rule"])),
        "summary": {**counts, "total": len(findings)},
        "scope": "AST and pattern-based static checks only; code was not executed and this is not a penetration test.",
    }
