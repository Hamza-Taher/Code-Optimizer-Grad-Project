"""Local subprocess sandbox runner with allowlist enforcement."""

from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass

from optimization.ecosystems import Ecosystem
from optimization.sandbox.allowlists import SandboxMode, validate_argv


@dataclass(frozen=True)
class StepResult:
    ok: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    duration_s: float = 0.0
    timed_out: bool = False


def _argv_from_shell(command: str) -> list[str]:
    command = command.strip()
    if not command:
        return []
    try:
        return shlex.split(command, posix=False)
    except ValueError:
        return command.split()


def run_shell_command(
    ecosystem: Ecosystem,
    mode: SandboxMode,
    command: str,
    *,
    cwd: str | None = None,
    timeout: int = 600,
    env: dict[str, str] | None = None,
) -> StepResult:
    argv = _argv_from_shell(command)
    ok, reason = validate_argv(ecosystem, mode, argv)
    if not ok:
        return StepResult(ok=False, stderr=reason, exit_code=126)

    start = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            argv,
            cwd=cwd,
            capture_output=True,
            timeout=timeout,
            env=env,
            text=True,
            errors="replace",
        )
        code = proc.returncode
        out, err = proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired as e:
        timed_out = True
        code = -1
        out = (e.stdout or "") if isinstance(e.stdout, str) else (e.stdout or b"").decode(errors="replace")
        err = (e.stderr or "") if isinstance(e.stderr, str) else (e.stderr or b"").decode(errors="replace")
    except OSError as e:
        code = -1
        out, err = "", str(e)

    return StepResult(
        ok=code == 0 and not timed_out,
        stdout=out[-20_000:],
        stderr=err[-20_000:],
        exit_code=code,
        duration_s=round(time.monotonic() - start, 3),
        timed_out=timed_out,
    )


def run_allowlisted_command(
    ecosystem: Ecosystem,
    mode: SandboxMode,
    argv: list[str],
    *,
    cwd: str | None = None,
    timeout: int = 600,
) -> StepResult:
    ok, reason = validate_argv(ecosystem, mode, argv)
    if not ok:
        return StepResult(ok=False, stderr=reason, exit_code=126)
    return run_shell_command(ecosystem, mode, " ".join(shlex.quote(a) for a in argv), cwd=cwd, timeout=timeout)