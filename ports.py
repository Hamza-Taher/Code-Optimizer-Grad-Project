from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

MAX_OUT = 2_000_000
_SECRET_HINTS = ("SECRET", "TOKEN", "PASSWORD", "API_KEY", "CREDENTIAL")


@dataclass
class CmdResult:
    argv: list[str]
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str | None = None


@dataclass
class Completion:
    text: str
    usage: TokenUsage | None = None


class Runner(Protocol):
    def run(
        self,
        argv: list[str],
        cwd: str | Path,
        timeout_s: int,
        env: dict[str, str] | None = None,
        network: bool = False,
    ) -> CmdResult: ...


def _text(x: str | bytes | None) -> str:
    x = x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "")
    return x[-MAX_OUT:]


class LocalRunner:
    """Development/test command runner that strips secret env vars and enforces timeouts.

    Note: ``LocalRunner`` is NOT a sandbox—it does not disable network access
    (``network`` is accepted for interface compatibility but not enforced locally)
    or cap CPU/memory usage. Use a sandboxed runner (e.g., a Docker-backed
    ``Runner``) when network isolation or resource limits are required.
    """

    def run(
        self,
        argv: list[str],
        cwd: str | Path,
        timeout_s: int,
        env: dict[str, str] | None = None,
        network: bool = False,
    ) -> CmdResult:
        _ = network  # Not enforced by LocalRunner; see class docstring.
        base = {k: v for k, v in os.environ.items() if not any(h in k.upper() for h in _SECRET_HINTS)}
        merged = base | (env or {})
        try:
            p = subprocess.run(
                argv,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=timeout_s,
                env=merged,
                check=False,
            )
            return CmdResult(argv, p.returncode, _text(p.stdout), _text(p.stderr))
        except subprocess.TimeoutExpired as e:
            return CmdResult(argv, 124, _text(e.stdout), _text(e.stderr), timed_out=True)
        except FileNotFoundError:
            return CmdResult(argv, 127, "", f"command not found: {argv[0]}")


class ModelGateway(Protocol):
    def complete(self, system: str, user: str, max_tokens: int = 2000) -> str: ...
    def usage(self) -> TokenUsage | None: ...


def extract_json(text: str) -> Any:
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in model reply")
    depth, in_str, esc = 0, False, False
    for i, ch in enumerate(text[start:], start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : i + 1])
    raise ValueError("unterminated JSON object in model reply")