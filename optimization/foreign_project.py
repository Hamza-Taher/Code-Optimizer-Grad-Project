"""Build, test and time JavaScript/TypeScript, Java and .NET projects.

One method works for every test framework: timers are written into a copy of the source
code, the project's own test command runs, and the timers report how long each function took.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from optimization.syntax import SourceFile, source_files
from optimization.workspace import SKIP_DIRS, ProbeResult, ProjectError, Workspace

_PROBES = Path(__file__).parent / "sandbox" / "probes"
_MIN_SECONDS = 0.001  # functions faster than this in the whole test run cannot be timed reliably

Samples = tuple[dict[str, list[float]], dict[str, list[float]]]


def _main_error(output: str) -> str:
    """The first lines that name an error; build tools bury them under stack traces."""
    lines = [x.strip() for x in output.splitlines() if x.strip()]
    errors = [x for x in lines if re.search(r"error|failed|exception", x, re.I) and not re.match(r"(\[ERROR\]\s*)?at ", x)]
    return "\n".join(errors[:4] or lines[-4:])[:700]


class ForeignProject(Workspace):
    """Shared behavior; subclasses know how to install and test."""

    ecosystem = ""
    compiled = True

    def __init__(self, repo: Path, *, subdir: str = "", timeout: int = 900, test_args: list[str] | None = None,
                 log: Callable[[str], None] = lambda _msg: None):
        super().__init__(repo, subdir=subdir, timeout=timeout, log=log)
        self.test_args = list(test_args or [])
        self._written: set[str] = set()
        self.recorded: dict[tuple[str, str], list[ProbeResult]] = {}  # behavior of the original functions
        self._probe_dir = self._temp / "probes"
        shutil.copytree(_PROBES, self._probe_dir)

    # ---- for subclasses -------------------------------------------------------------

    def prepare(self) -> None:
        raise NotImplementedError

    def _test(self, root: Path, env: dict[str, str], timeout: float | None) -> ProbeResult:
        """Run every test in `root` and fill in outcomes and durations."""
        raise NotImplementedError

    def _probe_files(self, root: Path, rels: list[str], count: int) -> dict[Path, str]:
        """Extra source files the timers need."""
        return {}

    # ---- files ----------------------------------------------------------------------

    @staticmethod
    def _put(path: Path, text: str) -> None:
        """Write only real changes, so build tools do not rebuild for nothing."""
        data = text.encode("utf-8")
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def write(self, rel: str, text: str) -> None:
        self._written.add(rel)
        self._put(self.root / rel, text)

    @contextmanager
    def _instrumented(self, root: Path, sources: dict[str, str], count: int) -> Iterator[None]:
        """Temporarily swap in measuring versions of some files."""
        originals = {rel: (root / rel).read_bytes().decode("utf-8") for rel in sources}
        extra = self._probe_files(root, list(sources), count)
        try:
            for rel, text in sources.items():
                self._put(root / rel, text)
            for path, text in extra.items():
                self._put(path, text)
            yield
        finally:
            for rel, text in originals.items():
                self._put(root / rel, text)
            for path in extra:
                path.unlink(missing_ok=True)

    # ---- measuring ------------------------------------------------------------------

    def _measure(self, root: Path, timeout: float | None) -> tuple[ProbeResult, float, dict[int, tuple[int, float]], dict[int, list[str]]]:
        """Run the tests; also return total seconds, {function id: (calls, seconds)} and digests."""
        out = self._temp / f"measure-{next(self._ids)}"
        out.mkdir()
        start = time.perf_counter()
        result = self._test(root, {"OPT_PROBE_OUT": out.as_posix()}, timeout)
        result.seconds = time.perf_counter() - start
        total, times, digests = 0.0, {}, {}
        for path in sorted(out.iterdir()):
            for line in path.read_text(encoding="utf-8").splitlines():
                kind, *rest = line.split()
                if kind == "R":
                    total += int(rest[0]) / 1e9
                elif kind == "T":
                    calls, seconds = times.get(int(rest[0]), (0, 0.0))
                    times[int(rest[0])] = (calls + int(rest[1]), seconds + int(rest[2]) / 1e9)
                else:
                    digests.setdefault(int(rest[0]), []).append(rest[1])
        shutil.rmtree(out, ignore_errors=True)
        return result, total, times, digests

    def probe(self, mode: str, *, tests: list[str] | None = None, timeout: float | None = None,
              **settings: Any) -> ProbeResult:
        if mode == "run":
            return self._measure(self.root, timeout)[0]
        if mode == "profile":
            return self._profile(timeout)
        return self._record(settings["file"], settings["qualname"], timeout)

    def _profile(self, timeout: float | None) -> ProbeResult:
        ids: list[tuple[str, int, str]] = []
        files: dict[str, SourceFile] = {}
        per_file: dict[str, dict[str, int]] = {}
        own = self._own_files()
        for rel, file in source_files(self.root, self.ecosystem):
            if own is not None and rel not in own or not (self.repo / rel).is_file():
                continue  # made by the build, so a change would be lost
            for q, f in file.functions.items():
                if f.measurable:
                    files[rel] = file
                    per_file.setdefault(rel, {})[q] = len(ids)
                    ids.append((rel, f.line, q))
        if not ids:
            raise ProjectError(f"no {self.ecosystem} functions were found outside the tests")
        for _ in range(4):
            sources = {rel: files[rel].instrument(per_file[rel]) for rel in files}
            with self._instrumented(self.root, sources, len(ids)):
                result, total, times, _ = self._measure(self.root, timeout)
            if result.completed and not times and self._use_build():
                continue
            if result.completed:
                break
            # A few files may not accept timers (unusual syntax); leave those out and retry.
            output = result.output.replace("\\", "/")
            bad = [rel for rel in files if rel in output]
            if not bad or len(bad) == len(files):
                break
            for rel in bad:
                del files[rel]
        if result.completed and not times:
            raise ProjectError("the tests pass, but they never ran a function of the source files, so nothing "
                               "can be measured (they may test a built copy, or start other programs)")
        result.total = total
        for number, (calls, seconds) in times.items():
            rel, line, q = ids[number]
            if seconds >= _MIN_SECONDS:
                result.functions[f"{rel}:{line}:{q}"] = {"calls": calls, "cum": seconds, "tests": {}}
        return result

    def _use_build(self) -> bool:
        """Build before every test run from now on; False if that is not possible or already done."""
        return False

    def _own_files(self) -> set[str] | None:
        """Files that git does not ignore, or None if this is not a git repository."""
        try:
            done = subprocess.run(["git", "-C", str(self.repo), "ls-files", "-z", "-co", "--exclude-standard"],
                                  capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return None
        files = set(done.stdout.decode("utf-8", "replace").split("\0")) - {""}
        return files or None  # none if the whole folder is ignored by a repository around it

    def _record(self, rel: str, qualname: str, timeout: float | None) -> ProbeResult:
        file = SourceFile(rel, self.read(rel))
        with self._instrumented(self.root, {rel: file.instrument({qualname: 0}, record=True)}, 1):
            result, _total, _times, digests = self._measure(self.root, timeout)
        if not result.completed and not result.timed_out:
            # The results of this function cannot be recorded; its tests still decide.
            return self._measure(self.root, timeout)[0]
        result.records = self._as_records(digests.get(0, []))
        result.all_recorded = True
        return result

    @staticmethod
    def _as_records(digests: list[str]) -> dict[str, list[str]]:
        # Tests may run in another order, so what counts is how often each result was seen.
        return {**{d: [str(n)] for d, n in Counter(digests).items()}, "count": [str(len(digests))]}

    def record_originals(self, functions: list[tuple[str, str]], timeout: float | None) -> None:
        """Record many functions in the same two runs, instead of two runs for each."""
        per_file: dict[str, dict[str, int]] = {}
        for number, (rel, q) in enumerate(functions):
            per_file.setdefault(rel, {})[q] = number
        sources = {rel: SourceFile(rel, self.read(rel)).instrument(ids, record=True) for rel, ids in per_file.items()}
        for _ in range(2):
            with self._instrumented(self.root, sources, len(functions)):
                result, _total, _times, digests = self._measure(self.root, timeout)
            if not result.completed:
                self.recorded.clear()  # each function is then recorded by itself
                return
            for number, key in enumerate(functions):
                self.recorded.setdefault(key, []).append(
                    ProbeResult(completed=True, records=self._as_records(digests.get(number, []))))

    def _side(self, side: int) -> Path:
        """Where version 0 or 1 is benchmarked. Compiled projects get a folder each, built once."""
        if not self.compiled:
            return self.root
        folder = self._temp / f"side{side}" / self.root.name
        if not folder.is_dir():
            shutil.copytree(self.root, folder, ignore=shutil.ignore_patterns("obj", "bin"))
        for rel in self._written:
            self._put(folder / rel, self.read(rel))
        return folder

    def benchmark(self, rel: str, qualname: str, old: str, new: str, pairs: int, samples: Samples | None,
                  expected: set[str], timeout: float) -> Samples:
        """Time spent in the function over the whole test run, alternating between versions."""
        result = samples or ({}, {})
        roots = [self._side(0), self._side(1)]
        sources = [SourceFile(rel, text).instrument({qualname: 0}) for text in (old, new)]
        for i in range(pairs):
            for side in ((0, 1) if i % 2 == 0 else (1, 0)):
                root = roots[side]
                for path, text in self._probe_files(root, [rel], 1).items():
                    self._put(path, text)
                self._put(root / rel, sources[side])
                try:
                    run, _total, times, _ = self._measure(root, timeout)
                finally:
                    if not self.compiled:
                        self._put(root / rel, new)
                if run.timed_out:
                    raise ProjectError("the tests ran far longer than before")
                if not run.completed:
                    raise ProjectError(f"the build or tests stopped while being timed: {_main_error(run.output)}")
                if broken := expected - run.passed:
                    raise ProjectError(f"{len(broken)} test(s) failed while being timed, e.g. {min(broken)}")
                if 0 not in times:
                    raise ProjectError("the function was not called while being timed")
                result[side].setdefault("tests", []).append(times[0][1])
        return result


# ---- JavaScript and TypeScript ---------------------------------------------------------


class NodeProject(ForeignProject):
    ecosystem = "node"
    compiled = False
    _RUNNERS = ("jest", "vitest", "mocha")
    _build_first = False

    def _env(self, *, tests: bool) -> dict[str, str]:
        env = {k: v for k, v in super()._env(tests=tests).items() if not k.lower().startswith("npm_")}
        env.pop("NODE_OPTIONS", None)
        env.update({"CI": "true", "HUSKY": "0", "FORCE_COLOR": "0", "NO_COLOR": "1"})
        return env

    def prepare(self) -> None:
        if not shutil.which("node") or not shutil.which("npm"):
            raise ProjectError("Node.js and npm are needed to test this project")
        try:
            self.package = json.loads((self.cwd / "package.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            raise ProjectError(f"could not read package.json: {e}") from e
        self.scripts = self.package.get("scripts") or {}
        self._log("Installing the project and its dependencies")
        self._install()
        if "build" in self.scripts:
            code, out, _ = self._run([shutil.which("npm"), "run", "build"])
            if code:
                self.warnings.append(f"npm run build failed: {out.strip()[-200:]}")
        self.runner, self.runner_args = self._find_runner()

    def _install(self) -> None:
        wanted = [k for k in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "workspaces")
                  if self.package.get(k)]
        if not wanted:
            return
        quiet = ["--no-audit", "--no-fund"]
        attempts: list[list[str]] = []
        for lock, tool in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn")):
            if (self.cwd / lock).is_file() and shutil.which(tool):
                attempts.append([shutil.which(tool), "install"])
        if (self.cwd / "package-lock.json").is_file():
            attempts.append([shutil.which("npm"), "ci", *quiet])
        attempts.append([shutil.which("npm"), "install", *quiet])
        attempts.append([shutil.which("npm"), "install", "--legacy-peer-deps", *quiet])
        for argv in attempts:
            code, out, _ = self._run(argv)
            if code == 0:
                return
        raise ProjectError(f"the npm dependencies could not be installed:\n{out[-1500:]}")

    def _find_runner(self) -> tuple[str, list[str]]:
        """The test framework and its arguments, taken from the project's test script."""
        found = self._runner_in("test", set())
        if found:
            return found
        if self.scripts.get("test") and "no test specified" not in self.scripts["test"]:
            return "script", []
        raise ProjectError("package.json has no test script, so an optimization cannot be checked")

    def _runner_in(self, name: str, seen: set[str]) -> tuple[str, list[str]] | None:
        """Look in one script, and in the scripts that it runs."""
        if name in seen:
            return None
        seen.add(name)
        for part in re.split(r"&&|\|\||;", self.scripts.get(name, "")):
            try:
                words = shlex.split(part)
            except ValueError:
                continue
            for i, word in enumerate(words):
                name = Path(word).name
                if name in {"npm", "yarn", "pnpm", "run-s", "npm-run-all"}:
                    for other in words[i + 1:]:
                        if other in self.scripts and (found := self._runner_in(other, seen)):
                            return found
                if name in self._RUNNERS and (i == 0 or words[i - 1] != "--require"):
                    return name, self._without_reporting(words[i + 1:])
                if name in {"node", "tsx"} and "--test" in words[i + 1:]:
                    return "node", [w for w in words[i + 1:] if not w.startswith("--test-reporter")]
        return None

    @staticmethod
    def _without_reporting(words: list[str]) -> list[str]:
        """Drop the arguments that choose reports, watch mode or coverage."""
        out: list[str] = []
        skip = False
        for w in words:
            if skip or w in {"--reporter", "--reporters", "-R", "--outputFile"}:
                skip = not skip  # the next word is its value
            elif not re.match(r"--(coverage|watch|watchAll|reporters?|ci|json|outputFile|runInBand|run)\b", w) and \
                    w not in {"run", "watch", "-i"}:
                out.append(w)
        return out

    def _use_build(self) -> bool:
        if self._build_first or "build" not in self.scripts:
            return False
        self._log("  the tests use built files, so the project is built before every run")
        self._build_first = True
        return True

    def _bin(self, name: str) -> str:
        for folder in (self.cwd, *self.cwd.parents):
            package = folder / "node_modules" / name / "package.json"
            if package.is_file():
                data = json.loads(package.read_text(encoding="utf-8")).get("bin", {})
                return str(package.parent / (data if isinstance(data, str) else data[name]))
        raise ProjectError(f"{name} is not installed")

    def _test(self, root: Path, env: dict[str, str], timeout: float | None) -> ProbeResult:
        report = self._temp / f"report-{next(self._ids)}.json"
        env = {**env, "OPT_REPORT": str(report),
               "NODE_OPTIONS": f'--require "{(self._probe_dir / "probe.cjs").as_posix()}"'}
        node, args = shutil.which("node"), [*self.runner_args, *self.test_args]
        if self.runner == "jest":
            argv = [node, self._bin("jest"), *args, "--json", f"--outputFile={report}", "--runInBand", "--coverage=false"]
        elif self.runner == "vitest":
            argv = [node, self._bin("vitest"), "run", *args, "--reporter=json", f"--outputFile={report}",
                    "--no-file-parallelism", "--coverage.enabled=false"]
        elif self.runner == "mocha":
            argv = [node, self._bin("mocha"), *args, "--reporter", str(self._probe_dir / "mocha_reporter.cjs")]
        elif self.runner == "node":
            reporter = (self._probe_dir / "node_reporter.mjs").as_uri()
            argv = [node, f"--test-reporter={reporter}", "--test-reporter-destination=stdout", *args]
        else:
            argv = [shutil.which("npm"), "test", *(["--", *self.test_args] if self.test_args else [])]
        if self._build_first:
            code, output, timed_out = self._run([shutil.which("npm"), "run", "build"], tests=True, timeout=timeout)
            if code:
                return ProbeResult(output=output[-6000:], timed_out=timed_out)
        code, output, timed_out = self._run(argv, tests=True, timeout=timeout, extra_env=env)
        result = ProbeResult(output=output[-6000:], timed_out=timed_out)
        if self.runner == "script" and not timed_out:
            # An unknown framework: its exit code is all there is to go on.
            result.outcomes = {"npm test": "failed" if code else "passed"}
            result.completed = True
        elif report.is_file() and not timed_out:
            data = json.loads(report.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                rows = [(f"{Path(f['name']).name} {t['fullName']}", t["status"], (t.get("duration") or 0) / 1000)
                        for f in data["testResults"] for t in f["assertionResults"]]
                result.collect_errors = [[Path(f["name"]).name, (f.get("message") or "")[-1500:]]
                                         for f in data["testResults"] if f["status"] == "failed" and not f["assertionResults"]]
            else:
                rows = data
            _fill(result, rows)
        report.unlink(missing_ok=True)
        return result


def _fill(result: ProbeResult, rows: list) -> None:
    for name, outcome, seconds in rows:
        outcome = outcome if outcome in {"passed", "failed"} else "skipped"
        # Tests that share a name count as one, which passes only if all of them do.
        if result.outcomes.get(name) != "failed":
            result.outcomes[name] = outcome
        result.durations[name] = result.durations.get(name, 0.0) + seconds
    result.completed = True


# ---- Java --------------------------------------------------------------------------------


class JavaProject(ForeignProject):
    ecosystem = "java"
    skip_dirs = SKIP_DIRS | {"target", ".gradle"}
    _system_trust = False

    def _env(self, *, tests: bool) -> dict[str, str]:
        env = super()._env(tests=tests)
        if self._system_trust:
            for name in ("MAVEN_OPTS", "GRADLE_OPTS"):
                env[name] = f"{env.get(name, '')} -Djavax.net.ssl.trustStoreType=Windows-ROOT".strip()
        return env

    def prepare(self) -> None:
        wrapper = "mvnw" if (self.cwd / "pom.xml").is_file() else "gradlew"
        script = self.cwd / (wrapper + (".cmd" if wrapper == "mvnw" else ".bat") if os.name == "nt" else wrapper)
        tool = shutil.which("mvn" if wrapper == "mvnw" else "gradle")
        self.maven = wrapper == "mvnw"
        # An installed tool avoids downloading a second copy of it.
        if tool is None and script.is_file():
            tool = f"./{script.name}" if os.name != "nt" else str(script)
            if os.name != "nt":
                script.chmod(0o755)
        if tool is None or not shutil.which("java"):
            raise ProjectError(f"a JDK and {'Maven' if self.maven else 'Gradle'} are needed to test this project")
        self.tool = tool
        self._log("Building the project (the first build downloads its dependencies)")

    def _test(self, root: Path, env: dict[str, str], timeout: float | None) -> ProbeResult:
        cwd = root / self.cwd.relative_to(self.root)
        pattern = "target/surefire-reports/TEST-*.xml" if self.maven else "build/test-results/*/TEST-*.xml"
        for old in cwd.rglob(pattern):
            old.unlink()
        if self.maven:
            checks = ("checkstyle", "enforcer", "rat", "license", "jacoco", "spotbugs", "pmd", "cpd", "animal.sniffer")
            argv = [self.tool, "-q", "-B", "test", "-Dmaven.test.failure.ignore=true", "-Dspotless.check.skip=true",
                    *(f"-D{c}.skip=true" for c in checks)]
        else:
            argv = [self.tool, "test", "--continue", "--rerun-tasks", "--console=plain", "--no-daemon"]
        argv += self.test_args
        _code, output, timed_out = self._run(argv, tests=True, timeout=timeout, extra_env=env, cwd=cwd)
        if os.name == "nt" and "PKIX path building failed" in output and not self._system_trust:
            # Antivirus and company proxies sign with a certificate that Windows trusts and Java does not.
            self._system_trust = True
            _code, output, timed_out = self._run(argv, tests=True, timeout=timeout, extra_env=env, cwd=cwd)
        result = ProbeResult(output=output[:6000] + output[6000:][-6000:], timed_out=timed_out)
        rows = []
        for path in sorted(cwd.rglob(pattern)):
            for case in ET.parse(path).getroot().iter("testcase"):
                tags = {c.tag for c in case}
                outcome = "failed" if tags & {"failure", "error"} else "skipped" if "skipped" in tags else "passed"
                rows.append((f"{case.get('classname')}.{case.get('name')}", outcome,
                             float((case.get("time") or "0").replace(",", ""))))
        if rows and not timed_out and "COMPILATION ERROR" not in output:
            _fill(result, rows)
        return result

    def _probe_files(self, root: Path, rels: list[str], count: int) -> dict[Path, str]:
        code = (_PROBES / "OptProbe.java").read_text(encoding="utf-8").replace("__COUNT__", str(count))
        out = {}
        for rel in rels:
            package = re.search(r"^\s*package\s+([\w.]+)\s*;", (root / rel).read_text(encoding="utf-8"), re.M)
            folder = (root / rel).parent
            for _ in package.group(1).split(".") if package else []:
                folder = folder.parent
            out[folder / "optprobe" / "OptProbe.java"] = code
        return out


# ---- .NET ----------------------------------------------------------------------------------


class DotnetProject(ForeignProject):
    ecosystem = "dotnet"
    skip_dirs = SKIP_DIRS | {"bin", "obj", ".vs", "TestResults"}

    def _env(self, *, tests: bool) -> dict[str, str]:
        return super()._env(tests=tests) | {"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"}

    def prepare(self) -> None:
        dotnet = shutil.which("dotnet")
        code, out, _ = self._run([dotnet, "--list-sdks"]) if dotnet else (1, "", False)
        if code or not out.strip():
            raise ProjectError("the .NET SDK is needed to test this project: https://dotnet.microsoft.com/download")
        self.dotnet = dotnet
        solutions = [p for ext in ("*.sln", "*.slnx") for p in sorted(self.cwd.glob(ext))]
        if solutions:
            self.targets = [solutions[0].relative_to(self.root)]
        else:
            self.targets = [
                p.relative_to(self.root) for p in sorted(self.cwd.rglob("*.csproj"))
                if "Microsoft.NET.Test.Sdk" in p.read_text(encoding="utf-8-sig", errors="replace")
            ]
        if not self.targets:
            raise ProjectError("no solution or test project was found, so an optimization cannot be checked")
        self._log("Building the project (the first build downloads its packages)")

    def _test(self, root: Path, env: dict[str, str], timeout: float | None) -> ProbeResult:
        reports = self._temp / f"trx-{next(self._ids)}"
        result = ProbeResult(completed=True)
        rows: list = []
        for target in self.targets:
            _code, output, timed_out = self._run(
                [self.dotnet, "test", str(root / target), "--logger", "trx", "--results-directory", str(reports),
                 "-p:TreatWarningsAsErrors=false", "-p:RunAnalyzers=false", "-p:CollectCoverage=false", *self.test_args],
                tests=True, timeout=timeout, extra_env=env, cwd=root)
            result.output = (result.output + output)[-6000:]
            result.timed_out |= timed_out
            if re.search(r"\berror (CS|MSB|NU|NETSDK)\d+", output):
                result.completed = False
        for path in sorted(reports.glob("*.trx")) if reports.is_dir() else []:
            tree = ET.parse(path).getroot()
            space = {"t": tree.tag[1:].partition("}")[0]}
            classes = {u.get("id"): m.get("className", "") for u in tree.iterfind(".//t:UnitTest", space)
                       for m in u.iterfind("t:TestMethod", space)}
            for r in tree.iterfind(".//t:UnitTestResult", space):
                h, m, s = (r.get("duration") or "0:0:0").split(":")
                name = r.get("testName", "")
                owner = classes.get(r.get("testId"), "")
                name = name if name.startswith(owner) else f"{owner}.{name}"
                rows.append((name, (r.get("outcome") or "").lower(), int(h) * 3600 + int(m) * 60 + float(s)))
        shutil.rmtree(reports, ignore_errors=True)
        if result.timed_out or not rows:
            result.completed = False
        if result.completed:
            _fill(result, rows)
        return result

    def _probe_files(self, root: Path, rels: list[str], count: int) -> dict[Path, str]:
        code = (_PROBES / "OptProbe.cs").read_text(encoding="utf-8").replace("__COUNT__", str(count))
        out = {}
        for rel in rels:
            folder = (root / rel).parent
            while folder != root and not any(folder.glob("*.csproj")):
                folder = folder.parent
            out[folder / "OptProbe.g.cs"] = code
        return out


PROJECTS: dict[str, type[ForeignProject]] = {"node": NodeProject, "java": JavaProject, "dotnet": DotnetProject}
