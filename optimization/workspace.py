"""A throwaway copy of a repository, and processes that run inside it.

The user's repository is only ever read. This is NOT a security boundary: the project's
tests still run as normal processes on this machine.
"""
from __future__ import annotations

import itertools
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

SKIP_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", "node_modules", ".tox", ".nox", ".venv", "venv",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".hypothesis", "optimization_output",
}
_SECRET_ENV = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|AUTH|COOKIE", re.I)


class ProjectError(Exception):
    """The project cannot be prepared or its tests cannot be run."""


@dataclass
class ProbeResult:
    outcomes: dict[str, str] = field(default_factory=dict)
    durations: dict[str, float] = field(default_factory=dict)
    samples: dict[str, list[float]] = field(default_factory=dict)
    functions: dict[str, dict[str, Any]] = field(default_factory=dict)
    records: dict[str, list[str]] = field(default_factory=dict)
    all_recorded: bool = False  # a record that is missing means that the behavior changed
    collect_errors: list[list[str]] = field(default_factory=list)
    completed: bool = False
    timed_out: bool = False
    stuck: bool = False  # a test could not be interrupted, so the run ended there
    too_slow: list[str] = field(default_factory=list)  # tests stopped at the time limit
    not_run: list[str] = field(default_factory=list)  # tests left when the time was over
    parallel: bool = False  # several processes shared the computer, so durations are too long
    output: str = ""
    seconds: float = 0.0
    total: float = 0.0  # seconds inside all measured functions, when known

    @property
    def passed(self) -> set[str]:
        return {t for t, o in self.outcomes.items() if o == "passed"}


def _force_remove(func: Callable, path: str, _exc: object) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
    proc.kill()
    proc.wait()


class Workspace:
    skip_dirs = SKIP_DIRS

    def __init__(self, repo: Path, *, subdir: str = "", timeout: int = 900,
                 log: Callable[[str], None] = lambda _msg: None):
        self.repo = repo.resolve()
        self.timeout = timeout
        self.warnings: list[str] = []
        self._log = log
        self._ids = itertools.count()
        self._temp = Path(tempfile.mkdtemp(prefix="opt-")).resolve()
        self.root = self._temp / (self.repo.name or "project")
        try:
            shutil.copytree(self.repo, self.root, ignore=self._ignore, ignore_dangling_symlinks=True)
        except (OSError, shutil.Error) as e:
            self.close()
            raise ProjectError(f"could not copy the repository: {str(e)[:500]}") from e
        self.cwd = (self.root / subdir).resolve()
        if not self.cwd.is_relative_to(self.root) or not self.cwd.is_dir():
            self.close()
            raise ProjectError(f"no such folder in the repository: {subdir}")

    def __enter__(self) -> Workspace:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        shutil.rmtree(self._temp, onerror=_force_remove)

    def _ignore(self, folder: str, names: list[str]) -> set[str]:
        return {
            n for n in names
            if n in self.skip_dirs or n.endswith((".pyc", ".pyo"))
            or os.path.isfile(os.path.join(folder, n, "pyvenv.cfg"))
        }

    # ---- files -----------------------------------------------------------------

    def read(self, rel: str) -> str:
        return (self.root / rel).read_bytes().decode("utf-8")

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).write_bytes(text.encode("utf-8"))

    # ---- processes ---------------------------------------------------------------

    def run_suite(self, mode: str, *, expected: set[str] | None = None, timeout: float | None = None) -> ProbeResult:
        """Run all tests. `expected` tests that fail may be tried again one process at a time."""
        return self.probe(mode, timeout=timeout)

    def _env(self, *, tests: bool) -> dict[str, str]:
        return {k: v for k, v in os.environ.items() if not _SECRET_ENV.search(k)}

    def _run(self, argv: list[str], *, tests: bool = False, timeout: float | None = None,
             extra_env: dict[str, str] | None = None, cwd: Path | None = None) -> tuple[int, str, bool]:
        log_path = self._temp / f"out-{next(self._ids)}.log"
        timed_out = False
        env = self._env(tests=tests) | (extra_env or {})
        with log_path.open("wb") as fh:
            try:
                proc = subprocess.Popen(
                    argv, cwd=cwd or self.cwd, env=env,
                    stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                    start_new_session=os.name != "nt",
                )
            except OSError as e:
                raise ProjectError(f"could not start {argv[0]}: {e}") from e
            try:
                code = proc.wait(timeout=timeout or self.timeout)
            except subprocess.TimeoutExpired:
                timed_out, code = True, -1
                _kill_tree(proc)
            except BaseException:
                _kill_tree(proc)
                raise
        text = log_path.read_bytes().decode("utf-8", "replace")
        log_path.unlink(missing_ok=True)
        return code, text, timed_out
