"""A runnable copy of a Python project, with its dependencies in a new virtualenv."""
from __future__ import annotations

import configparser
import json
import os
import re
import shutil
import site
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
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


def _package(requirement: str) -> str:
    """`Some_Package[extra]>=1.0` -> `some-package`"""
    return re.split(r"[^\w.-]", requirement.strip(), maxsplit=1)[0].lower().replace("_", "-")


def _plain_requirements(path: Path) -> list[str]:
    """The lines of a requirements file, or nothing if it uses pip options such as `-r` or `--hash`."""
    text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\\\n", " ")
    lines = [re.sub(r"(^|\s)#.*", "", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return [] if any(line.startswith("-") or " --" in line for line in lines) else lines


def _declared_extras(root: Path, pyproject: dict[str, Any]) -> dict[str, list[str]]:
    """Optional requirements by group, from pyproject.toml and setup.cfg."""
    extras = {k: list(v) for k, v in pyproject.get("project", {}).get("optional-dependencies", {}).items()}
    if (root / "setup.cfg").is_file():
        cfg = configparser.RawConfigParser()
        try:
            cfg.read(root / "setup.cfg", encoding="utf-8")
        except (configparser.Error, UnicodeDecodeError):
            return extras
        if cfg.has_section("options.extras_require"):
            for name, value in cfg.items("options.extras_require"):
                extras.setdefault(name, [v.strip() for v in value.splitlines()
                                         if v.strip() and not v.strip().startswith("#")])
    return extras


def _unusual_test_files(root: Path) -> list[str]:
    """Test files that pytest does not look for by itself, if the project has no others."""
    files = [p.relative_to(root) for p in root.rglob("*.py")]
    if any(p.name.startswith("test_") or p.name.endswith("_test.py") for p in files):
        return []
    return sorted(p.as_posix() for p in files
                  if p.name in {"test.py", "tests.py"} or p.name.endswith("_tests.py"))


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
        self.skip: set[str] = set()  # tests that take too long
        self.test_limit: float | None = None  # seconds for one test
        self.workers = 1
        self.file_seconds: dict[str, float] = {}  # test file -> time, to share the files out evenly
        self._alone: set[str] = set()  # test files that fail next to others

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
            env["PYTHONUTF8"] = "1"  # tests written on Linux or macOS expect UTF-8 files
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

    def _pip_each(self, requirements: list[str], *, newer: bool = False) -> None:
        """Install all of them together; if that fails, leave out the ones that cannot be installed."""
        def attempt(wanted: list[str]) -> list[str]:
            if not wanted or self._pip(*wanted)[0]:
                return []
            if len(wanted) == 1:
                return wanted
            half = len(wanted) // 2
            return attempt(wanted[:half]) + attempt(wanted[half:])

        failed = attempt(list(dict.fromkeys(requirements)))
        if newer:
            # An old pinned version may not exist for this Python, while a newer one does.
            replaced = [r for r in failed if "==" in r and self._pip(_package(r))[0]]
            if replaced:
                self.warnings.append(f"used a newer version, because the listed one could not be installed: {', '.join(replaced)}")
            failed = [r for r in failed if r not in replaced]
        if failed:
            self.warnings.append(f"could not install: {', '.join(failed)}")

    def _install(self) -> None:
        self._log("Installing the project and its dependencies")
        for name in _REQUIREMENT_FILES:
            if (self.cwd / name).is_file():
                ok, out = self._pip("-r", name)
                lines = [] if ok else _plain_requirements(self.cwd / name)
                if lines:
                    self._pip_each(lines, newer=True)
                elif not ok and name == "requirements.txt":
                    raise ProjectError(f"pip install -r {name} failed:\n{out}")
                elif not ok:
                    self.warnings.append(f"could not install {name}")

        pyproject: dict[str, Any] = {}
        if (self.cwd / "pyproject.toml").is_file():
            try:
                pyproject = tomllib.loads((self.cwd / "pyproject.toml").read_text(encoding="utf-8"))
            except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
                self.warnings.append(f"could not read pyproject.toml: {e}")
        poetry = pyproject.get("tool", {}).get("poetry", {})
        declared = _declared_extras(self.cwd, pyproject)
        if "project" in pyproject or "build-system" in pyproject or poetry or (self.cwd / "setup.py").is_file():
            extras = [g for g in _TEST_GROUPS if g in declared or g in poetry.get("extras", {})]
            if not extras and "project" not in pyproject and (self.cwd / "setup.py").is_file():
                extras = list(_TEST_GROUPS)  # setup.py may define them; pip skips unknown ones
            # Editable, so the tests import the copy whose files get swapped.
            ok, out = self._pip("-e", f".[{','.join(extras)}]" if extras else ".")
            if not ok and extras:
                ok, out = self._pip("-e", ".")
                if ok:
                    self._pip_each([r for g in extras for r in declared.get(g, [])])
            if not ok:
                deps = [*pyproject.get("project", {}).get("dependencies", []),
                        *pyproject.get("tool", {}).get("flit", {}).get("metadata", {}).get("requires", [])]
                if deps:
                    self._pip(*deps)
                self.warnings.append("the project is not pip-installable; running it from its folder instead")
                self._log(f"  note: pip install -e . failed: {out.strip().splitlines()[-1] if out.strip() else ''}")

        extra: list[str] = list(pyproject.get("tool", {}).get("uv", {}).get("dev-dependencies", []))
        pdm = pyproject.get("tool", {}).get("pdm", {}).get("dev-dependencies", {})
        for g in _TEST_GROUPS:
            extra += pdm.get(g, [])
            extra += _group_requirements(pyproject.get("dependency-groups", {}), g, set())
            extra += [n for n in poetry.get("group", {}).get(g, {}).get("dependencies", {}) if n != "python"]
        extra += [n for n in poetry.get("dev-dependencies", {}) if n != "python"]
        environments = pyproject.get("tool", {}).get("hatch", {}).get("envs", {}).values()
        hatch = [r for e in environments for key in ("dependencies", "extra-dependencies") for r in e.get(key, [])]
        extra += [r for r in hatch if _package(r).startswith("pytest")]
        self._pip_each(list(dict.fromkeys(extra)))

        ok, out = self._pip("pytest")
        if not ok:
            raise ProjectError(f"could not install pytest (is there an internet connection?):\n{out}")

        # Options in the project's pytest settings need their plugin.
        settings = "\n".join(
            (self.cwd / n).read_text(encoding="utf-8", errors="replace")
            for n in ("pytest.ini", ".pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg") if (self.cwd / n).is_file())
        self._pip_each(["pytest-cov"] * ("--cov" in settings) + ["pytest-xdist"] * bool(
            re.search(r"addopts.*(-n[ =]?(auto|\d)|--dist)", settings)))
        if not self.pytest_args and "python_files" not in settings:
            self.pytest_args = _unusual_test_files(self.cwd)

        # Tests may need optional packages. Only ones that the project itself lists are installed.
        optional = [*(r for g in declared.values() for r in g), *hatch]
        for groups in (pyproject.get("dependency-groups", {}), pdm):
            optional += [r for g in groups.values() for r in g if isinstance(r, str)]
        tried: set[str] = set()
        for _ in range(4):  # a file stops at its first missing package, so there may be more behind it
            _code, out, _ = self._run(
                [self.python, "-m", "pytest", "--collect-only", "-q", "--continue-on-collection-errors",
                 f"--rootdir={self.cwd}", *self.pytest_args], tests=True)
            missing = {m.lower().replace("_", "-") for m in re.findall(r"No module named '(\w+)", out)}
            if "pkg-resources" in missing:
                optional.append("setuptools<81")  # newer versions, and Python 3.12+, do not have it
                missing.add("setuptools")
            wanted = [r for r in dict.fromkeys(optional) if _package(r) in missing - tried]
            if not wanted:
                break
            tried |= missing
            self._pip_each(wanted)

    # ---- tests -------------------------------------------------------------------

    def probe(self, mode: str, *, tests: list[str] | None = None, timeout: float | None = None,
              **settings: Any) -> ProbeResult:
        """Run pytest with the probe plugin and return what it saw."""
        run_id = next(self._ids)
        out_path = self._temp / f"probe-{run_id}.json"
        cfg_path = self._temp / f"config-{run_id}.json"
        if self.test_limit and mode != "bench":  # profiling and recording slow the tests down
            settings.setdefault("limit", self.test_limit * (1 if mode == "run" else 4))
        cfg_path.write_text(
            json.dumps({"mode": mode, "root": str(self.root), "tests": tests, "out": str(out_path),
                        "skip": sorted(self.skip), **settings}),
            encoding="utf-8",
        )
        files = list(dict.fromkeys(t.split("::")[0] for t in tests or []))
        if sum(len(f) + 3 for f in files) > 20_000:
            files = []  # too long for a Windows command line; the plugin selects the tests anyway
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

    def run_suite(self, mode: str, *, expected: set[str] | None = None, timeout: float | None = None) -> ProbeResult:
        """Run all tests, in several processes when the suite is slow.

        Each test file stays in one process. Files with an expected test that fails this way
        run again without neighbors, and from then on always do.
        """
        if self.workers < 2 or not expected:
            return self.probe(mode, timeout=timeout)
        groups: list[list[str]] = [[] for _ in range(self.workers)]
        load = [0.0] * self.workers
        by_file: dict[str, list[str]] = {}
        for test in sorted(expected):
            by_file.setdefault(test.split("::")[0], []).append(test)
        for name in sorted(by_file, key=lambda f: self.file_seconds.get(f, 0.0), reverse=True):
            if name not in self._alone:
                i = load.index(min(load))
                groups[i] += by_file[name]
                load[i] += self.file_seconds.get(name, 0.0) + 0.01
        start = time.perf_counter()
        with ThreadPoolExecutor(self.workers) as pool:
            parts = list(pool.map(lambda g: self.probe(mode, tests=g, timeout=timeout), [g for g in groups if g]))
        merged = ProbeResult(completed=True, parallel=True)
        for part in parts:
            _merge(merged, part)
        again = {t.split("::")[0] for t in expected if merged.outcomes.get(t) != "passed"}
        if again:
            _forget(merged, again)
            alone = self.probe(mode, tests=[t for f in sorted(again) for t in by_file[f]], timeout=timeout)
            merged.completed, merged.timed_out, merged.output = alone.completed, alone.timed_out, alone.output
            _merge(merged, alone)
            self._alone |= {f for f in again if all(alone.outcomes.get(t) == "passed" for t in by_file[f])}
        merged.seconds = time.perf_counter() - start
        return merged


def _merge(into: ProbeResult, part: ProbeResult) -> None:
    """Add the results of other test files."""
    into.outcomes |= part.outcomes
    into.durations |= part.durations
    into.too_slow += part.too_slow
    for key, row in part.functions.items():
        have = into.functions.setdefault(key, {"calls": 0, "cum": 0.0, "own": 0.0, "tests": {}, "own_tests": {}})
        for name in ("calls", "cum", "own"):
            have[name] += row[name]
        for name in ("tests", "own_tests"):
            have[name] |= row[name]


def _forget(run: ProbeResult, files: set[str]) -> None:
    """Remove the results of test files that will run again."""
    def keep(values: dict[str, Any]) -> dict[str, Any]:
        return {t: v for t, v in values.items() if t.split("::")[0] not in files}

    run.outcomes, run.durations = keep(run.outcomes), keep(run.durations)
    for row in run.functions.values():
        row["tests"], row["own_tests"] = keep(row["tests"]), keep(row["own_tests"])
        row["cum"], row["own"] = sum(row["tests"].values()), sum(row["own_tests"].values())
