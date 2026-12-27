"""A runnable copy of a Python project, with its dependencies in a new virtualenv."""
from __future__ import annotations

import json
import os
import shutil
import site
import sys
import time
import tomllib
from pathlib import Path
from typing import Any, Callable

from optimization.workspace import ProbeResult, ProjectError, Workspace

_REQUIREMENT_FILES = (
    "requirements.txt", "requirements-dev.txt", "requirements-test.txt", "requirements_dev.txt",
    "requirements_test.txt", "dev-requirements.txt", "test-requirements.txt",
    "requirements/base.txt", "requirements/dev.txt", "requirements/test.txt", "requirements/tests.txt",
)
_TEST_GROUPS = ("test", "tests", "testing", "dev")


def _group_requirements(groups: dict[str, Any], name: str, seen: set[str]) -> list[str]:
    """Flatten one PEP 735 dependency group."""
    if name in seen:
        return []
    seen.add(name)
    out: list[str] = []
    for entry in groups.get(name, []):
        if isinstance(entry, str):
            out.append(entry)
        elif isinstance(entry, dict) and "include-group" in entry:
            out += _group_requirements(groups, entry["include-group"], seen)
    return out


class PythonProject(Workspace):
    def __init__(
        self,
        repo: Path,
        *,
        subdir: str = "",
        python: str | None = None,
        pytest_args: list[str] | None = None,
        timeout: int = 900,
        log: Callable[[str], None] = lambda _msg: None,
    ):
        super().__init__(repo, subdir=subdir, timeout=timeout, log=log)
        self.pytest_args = list(pytest_args or [])
        self._given_python = python
        self._home = self._temp / "home"
        self._home.mkdir()
        self._plugins = self._temp / "plugins"
        self._plugins.mkdir()
        shutil.copy(Path(__file__).parent / "sandbox" / "pytest_probe.py", self._plugins / "opt_probe.py")
        self.python = python or sys.executable
        self._pytest_flags: list[str] = []

    # ---- processes ---------------------------------------------------------------

    def _env(self, *, tests: bool) -> dict[str, str]:
        env = {
            k: v for k, v in super()._env(tests=tests).items()
            if not k.startswith(("PYTHON", "PYTEST", "VIRTUAL_ENV", "COV_"))
        }
        # .git is not copied, so version-from-git tools need a stand-in.
        env["SETUPTOOLS_SCM_PRETEND_VERSION"] = env["PBR_VERSION"] = "0.0.0"
        if tests:
            paths = [self._plugins, self.cwd]
            if (self.cwd / "src").is_dir():
                paths.append(self.cwd / "src")
            env["PYTHONPATH"] = os.pathsep.join(map(str, paths))
            # No .pyc files: source files are swapped faster than their timestamps change.
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONHASHSEED"] = "0"
            env["PYTHONIOENCODING"] = "utf-8"
            env["HOME"] = env["USERPROFILE"] = str(self._home)
            if self._given_python:
                env["PYTHONUSERBASE"] = site.getuserbase()
        return env

    # ---- setup -------------------------------------------------------------------

    def prepare(self) -> None:
        """Create the virtualenv and install the project, unless a Python was given."""
        if self._given_python is None:
            self._log("Creating a virtual environment")
            venv = self._temp / "venv"
            code, out, _ = self._run([sys.executable, "-m", "venv", str(venv)])
            if code:
                raise ProjectError(f"could not create a virtual environment:\n{out[-1500:]}")
            self.python = str(venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
            self._install()

        check = (
            "import importlib.util as u, json;"
            "print(json.dumps([bool(u.find_spec(m)) for m in"
            " ('pytest','pytest_cov','xdist','pytest_benchmark','pytest_randomly')]))"
        )
        code, out, _ = self._run([self.python, "-c", check], tests=True, timeout=120)
        try:
            has_pytest, cov, xdist, bench, randomly = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise ProjectError(f"{self.python} does not work:\n{out[-1000:]}") from None
        if not has_pytest:
            raise ProjectError(f"pytest is not installed for {self.python}")
        # These plugins would distort timings or shuffle the tests.
        self._pytest_flags = (
            ["--no-cov"] * cov + ["-n0"] * xdist + ["--benchmark-disable"] * bench + ["-p", "no:randomly"] * randomly
        )

    def _pip(self, *args: str) -> tuple[bool, str]:
        code, out, _ = self._run(
            [self.python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-q", *args],
        )
        return code == 0, out[-1500:]

    def _install(self) -> None:
        self._log("Installing the project and its dependencies")
        for name in _REQUIREMENT_FILES:
            if (self.cwd / name).is_file():
                ok, out = self._pip("-r", name)
                if not ok and name == "requirements.txt":
                    raise ProjectError(f"pip install -r {name} failed:\n{out}")
                if not ok:
                    self.warnings.append(f"could not install {name}")

        pyproject: dict[str, Any] = {}
        if (self.cwd / "pyproject.toml").is_file():
            try:
                pyproject = tomllib.loads((self.cwd / "pyproject.toml").read_text(encoding="utf-8"))
            except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
                self.warnings.append(f"could not read pyproject.toml: {e}")
        poetry = pyproject.get("tool", {}).get("poetry", {})
        if "project" in pyproject or "build-system" in pyproject or poetry or (self.cwd / "setup.py").is_file():
            extras = [g for g in _TEST_GROUPS
                      if g in pyproject.get("project", {}).get("optional-dependencies", {})
                      or g in poetry.get("extras", {})]
            # Editable, so the tests import the copy whose files get swapped.
            ok, out = self._pip("-e", f".[{','.join(extras)}]" if extras else ".")
            if not ok:
                deps = pyproject.get("project", {}).get("dependencies", [])
                if deps:
                    self._pip(*deps)
                self.warnings.append("the project is not pip-installable; running it from its folder instead")
                self._log(f"  note: pip install -e . failed: {out.strip().splitlines()[-1] if out.strip() else ''}")

        extra: list[str] = []
        for g in _TEST_GROUPS:
            extra += _group_requirements(pyproject.get("dependency-groups", {}), g, set())
            extra += [n for n in poetry.get("group", {}).get(g, {}).get("dependencies", {}) if n != "python"]
        extra += [n for n in poetry.get("dev-dependencies", {}) if n != "python"]
        if extra and not self._pip(*dict.fromkeys(extra))[0]:
            self.warnings.append("could not install the development dependencies")

        ok, out = self._pip("pytest")
        if not ok:
            raise ProjectError(f"could not install pytest (is there an internet connection?):\n{out}")

    # ---- tests -------------------------------------------------------------------

    def probe(self, mode: str, *, tests: list[str] | None = None, timeout: float | None = None,
              **settings: Any) -> ProbeResult:
        """Run pytest with the probe plugin and return what it saw."""
        out_path = self._temp / f"probe-{self._runs}.json"
        cfg_path = self._temp / f"config-{self._runs}.json"
        cfg_path.write_text(
            json.dumps({"mode": mode, "root": str(self.root), "tests": tests, "out": str(out_path), **settings}),
            encoding="utf-8",
        )
        files = list(dict.fromkeys(t.split("::")[0] for t in tests or []))
        argv = [
            self.python, "-m", "pytest", "-p", "opt_probe", "-q", "--tb=short",
            f"--rootdir={self.cwd}", "--continue-on-collection-errors",
            *self._pytest_flags, *self.pytest_args, *files,
        ]
        start = time.perf_counter()
        _code, output, timed_out = self._run(argv, tests=True, timeout=timeout, extra_env={"OPT_PROBE_CONFIG": str(cfg_path)})
        result = ProbeResult(output=output[-4000:], timed_out=timed_out, seconds=time.perf_counter() - start)
        if out_path.is_file() and not timed_out:
            for name, value in json.loads(out_path.read_text(encoding="utf-8")).items():
                setattr(result, name, value)
            result.completed = True
        out_path.unlink(missing_ok=True)
        cfg_path.unlink(missing_ok=True)
        return result
