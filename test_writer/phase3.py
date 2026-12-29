"""Test Writer Phase 3: gate -> record -> freeze -> run in Docker -> measure coverage.

    docker build -f Dockerfile.writer -t test-writer-sandbox .
    python -m test_writer.phase3 --candidates results/candidates.json \
        --context results/context.json --out results/run_results.json

Generated code and the code under test never run on the host.
"""
from __future__ import annotations

import argparse
import ast
import json
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path, PurePosixPath

from test_strategist.coverage_data import missing_branch_labels, uncovered_score

from .generate import ALLOWED_STDLIB, ALLOWED_TEST_HELPERS
from .models import CandidateFile, ContextFile, PossibleBug, RecordedValue, RunResult

IMAGE = "test-writer-sandbox"      # needs pytest, coverage, hypothesis, freezegun + project deps
TIMEOUT_S = 90

# The container is the real boundary. The gate only rejects obviously bad tests early.
BAD_NAMES = {"eval", "exec", "compile", "__import__", "input", "globals", "locals", "vars",
             "getattr", "setattr", "delattr", "breakpoint"}
BAD_ATTRS = {"system", "popen", "fork", "spawnl", "spawnv", "execv", "execve", "rmtree", "sleep",
             "urlopen", "getenv", "environ", "skip", "skipif", "xfail", "importorskip"}
BAD_IMPORTED = {"os", "sys", "subprocess", "socket", "shutil", "importlib", "builtins", "ctypes"}
NO_NETWORK_HINTS = ("Network is unreachable", "Temporary failure in name resolution",
                    "Name or service not known")


# ---------------------------------------------------------------------------
# gate
# ---------------------------------------------------------------------------
def _names_used(node: ast.AST) -> set[str]:
    return ({n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            | {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)})


def _checks_something(node: ast.AST) -> bool:
    if isinstance(node, ast.Assert):
        return not isinstance(node.test, ast.Constant)          # `assert True` does not count
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr == "raises" or node.func.attr.startswith("assert_")
    return False


def count_assertions(tree: ast.AST) -> int:
    return sum(_checks_something(n) for n in ast.walk(tree))


def _check_imports(lines: list[str], pack) -> list[str]:
    problems: list[str] = []
    allowed = [*ALLOWED_STDLIB, *ALLOWED_TEST_HELPERS, pack.module]

    def ok(module: str) -> bool:
        return any(a and (module == a or module.startswith(a + ".")) for a in allowed)

    for node in ast.parse("\n".join(lines)).body:
        if isinstance(node, ast.Import):
            problems += [f"import not allowed: {a.name}" for a in node.names if not ok(a.name)]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for a in node.names:
                if a.name == "*":
                    problems.append("wildcard import")
                elif a.name in BAD_IMPORTED:
                    problems.append(f"import not allowed: {a.name}")
                elif not (ok(node.module) or ok(f"{node.module}.{a.name}")):
                    problems.append(f"import not allowed: {node.module}")
        else:
            problems.append("non-import in imports")
    return problems


def gate(candidate, pack) -> list[str]:
    """Static preflight. Returns readable problems; [] means the test may run."""
    try:
        problems = _check_imports(candidate.imports, pack)
        tree = ast.parse(candidate.test_code)
    except SyntaxError as exc:
        return [f"syntax: {exc.msg} (line {exc.lineno})"]

    parts = pack.qualname.split(".")
    short = parts[-1]
    if short.startswith("__") and len(parts) > 1:               # Cache.__init__ is called as Cache(...)
        short = parts[-2]

    if not tree.body or any(not isinstance(n, ast.FunctionDef) or not n.name.startswith("test_")
                            for n in tree.body):
        problems.append("only top-level test_ functions allowed")
    for func in tree.body:
        if not isinstance(func, ast.FunctionDef):
            continue
        if not any(_checks_something(n) for n in ast.walk(func)):
            problems.append(f"{func.name}: no assertion (assert, pytest.raises or mock.assert_*)")
        if short not in _names_used(func):
            problems.append(f"{func.name}: never uses the target '{short}'")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.ClassDef,
                             ast.AsyncFunctionDef, ast.Delete)):
            problems.append(f"forbidden node: {type(node).__name__}")
        elif isinstance(node, ast.Name) and (node.id in BAD_NAMES or node.id.startswith("__")):
            problems.append(f"forbidden name: {node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr != short and (node.attr in BAD_ATTRS
                                       or (node.attr.startswith("__") and node.attr != "__name__")):
                problems.append(f"forbidden attribute: {node.attr}")
        elif isinstance(node, ast.Constant) and node.value == f"{pack.module}.{pack.qualname}":
            problems.append("the function under test must not be mocked")
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == "object" and len(node.args) > 1
              and isinstance(node.args[1], ast.Constant) and node.args[1].value == parts[-1]
              and len(parts) > 1 and isinstance(node.args[0], ast.Name) and node.args[0].id == parts[-2]):
            problems.append("the function under test must not be mocked")

    loaded = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    problems += [f"placeholder {r.name} is not used as a value" for r in candidate.needs_recording
                 if r.name not in loaded]
    return sorted(set(problems))


def recording_call(call: str, pack) -> bool:
    """Allowed: func(lit), Class.method(lit), Class(lit).method(lit), Class(lit).prop."""
    def literals(node: ast.Call) -> bool:
        if any(k.arg is None for k in node.keywords):
            return False
        for value in [*node.args, *(k.value for k in node.keywords)]:
            ast.literal_eval(value)
        return True

    try:
        node = ast.parse(call, mode="eval").body
        chain: list[str] = []
        while not isinstance(node, ast.Name):
            if isinstance(node, ast.Call):
                if not literals(node):
                    return False
                node = node.func
            elif isinstance(node, ast.Attribute):
                chain.insert(0, node.attr)
                node = node.value
            else:
                return False
        chain.insert(0, node.id)
        parts = pack.qualname.split(".")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        return chain == parts
    except (SyntaxError, ValueError, TypeError, RecursionError, MemoryError):
        return False


def freeze(code: str, values: dict[str, str]) -> str:
    """Replace placeholder identifiers by AST position, never by string search."""
    raw = code.encode("utf-8")
    offsets = [0]
    for line in raw.splitlines(keepends=True):       # bytes: same line breaks as the parser
        offsets.append(offsets[-1] + len(line))
    spans = [(offsets[n.lineno - 1] + n.col_offset, offsets[n.end_lineno - 1] + n.end_col_offset,
              values[n.id].encode("utf-8"))
             for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Name) and n.id in values]
    for start, end, value in sorted(spans, reverse=True):
        raw = raw[:start] + value + raw[end:]
    return raw.decode("utf-8")


# ---------------------------------------------------------------------------
# sandbox
# ---------------------------------------------------------------------------
# Runs INSIDE the container. Reads job.json next to itself, writes result.json.
HARNESS = r'''
import ast, importlib, json, os, subprocess, sys
import xml.etree.ElementTree as ET
from pathlib import Path

work = Path(__file__).resolve().parent
job = json.loads((work / "job.json").read_text(encoding="utf-8"))

def build(node, module):
    if isinstance(node, ast.Name):
        return getattr(module, node.id)
    if isinstance(node, ast.Attribute):
        return getattr(build(node.value, module), node.attr)
    return build(node.func, module)(*[ast.literal_eval(a) for a in node.args],
                                    **{k.arg: ast.literal_eval(k.value) for k in node.keywords})

def record():
    try:
        module = importlib.import_module(job["module"])
    except BaseException as exc:
        return {"import_error": f"{type(exc).__name__}: {exc}"[:800]}
    records = {}
    for r in job["records"]:
        try:
            value = build(ast.parse(r["call"], mode="eval").body, module)
        except BaseException as exc:
            records[r["name"]] = {"raised": type(exc).__name__, "detail": str(exc)[:300]}
            continue
        try:
            text = repr(value)
            if len(text) > 10000 or ast.literal_eval(text) != value or \
                    type(value) not in (str, int, float, bool, type(None), bytes, list, tuple, dict, set):
                raise ValueError
            records[r["name"]] = {"value": text}
        except Exception:
            records[r["name"]] = {"problem": f"result is not a small literal ({type(value).__name__})"}
    return {"records": records}

def test():
    env = dict(os.environ, COVERAGE_FILE=str(work / ".coverage"))
    src = job["repo"]
    proc = subprocess.run(
        [sys.executable, "-m", "coverage", "run", "--branch", f"--include={src}/*", "-m", "pytest", "-q",
         "-p", "no:cacheprovider", "-o", "addopts=", f"--junitxml={work / 'junit.xml'}", job["test_file"]],
        cwd=src, env=env, capture_output=True, text=True)
    out = {"exit": proc.returncode, "output": (proc.stdout + proc.stderr)[-4000:],
           "passed": 0, "skipped": 0, "failures": [], "coverage": None}
    if (work / "junit.xml").exists():
        for case in ET.parse(work / "junit.xml").iter("testcase"):
            bad = [c for c in case if c.tag in ("failure", "error")]
            if bad:
                out["failures"].append({"tag": bad[0].tag, "message": bad[0].get("message", "")[:500]})
            elif case.find("skipped") is not None:
                out["skipped"] += 1
            else:
                out["passed"] += 1
    subprocess.run([sys.executable, "-m", "coverage", "json", "-o", str(work / "coverage.json")],
                   cwd=src, env=env, capture_output=True)
    if (work / "coverage.json").exists():
        out["coverage"] = json.loads((work / "coverage.json").read_text())
    return out

result = record() if job["mode"] == "record" else test()
(work / "result.json").write_text(json.dumps(result), encoding="utf-8")
'''

_IGNORE = shutil.ignore_patterns(".git", ".venv", "venv", "env", "node_modules", "__pycache__", "*.pyc",
                                 ".env", ".env.*", "*.pem", "*.key", ".coverage", ".tox", ".nox")


def _ignore(directory: str, names: list[str]) -> set[str]:
    return set(_IGNORE(directory, names)) | {n for n in names if (Path(directory) / n).is_symlink()}


def sandbox(root: Path, job: dict, test_text: str = "", test_dir: str = "tests",
            image: str = IMAGE, timeout: int = TIMEOUT_S) -> dict:
    """One throw-away container on a throw-away copy of the repo. No network."""
    rel = PurePosixPath(test_dir.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts:
        rel = PurePosixPath("tests")
    start = time.monotonic()

    def done(status: str, **extra) -> dict:
        return {"status": status, "duration": time.monotonic() - start, **extra}

    with tempfile.TemporaryDirectory(prefix="writer_p3_", ignore_cleanup_errors=True) as tmp:
        work, repo = Path(tmp) / "work", Path(tmp) / "repo"
        work.mkdir()
        shutil.copytree(root, repo, ignore=_ignore)
        job = {**job, "repo": "/repo"}
        if job["mode"] == "test":
            name = f"test_generated_{uuid.uuid4().hex[:8]}.py"
            (repo / rel).mkdir(parents=True, exist_ok=True)
            (repo / rel / name).write_text(test_text, encoding="utf-8")
            job["test_file"] = str(rel / name)
        (work / "job.json").write_text(json.dumps(job), encoding="utf-8")
        (work / "harness.py").write_text(HARNESS, encoding="utf-8")
        for path in [Path(tmp), work, repo, *work.rglob("*"), *repo.rglob("*")]:
            path.chmod(0o777 if path.is_dir() else 0o666)   # the container user is unprivileged

        container = f"writer-{uuid.uuid4().hex[:12]}"
        cmd = ["docker", "run", "--rm", "--name", container, "--pull", "never", "--network", "none",
               "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
               "--pids-limit", "128", "--memory", "512m", "--cpus", "1", "--tmpfs", "/tmp:rw,size=64m",
               "--user", "65534:65534", "-v", f"{repo}:/repo:rw", "-v", f"{work}:/work:rw",
               "-e", "PYTHONPATH=/repo/src:/repo", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp",
               "-w", "/repo", image, "python", "/work/harness.py"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            # killing the docker CLI does not stop the container
            subprocess.run(["docker", "kill", container], capture_output=True, timeout=30)
            return done("timeout", error=f"timed out after {timeout}s")
        except OSError as exc:
            return done("unavailable", error=str(exc)[:1000])
        if proc.returncode in (125, 126, 127):             # docker itself failed (no image, daemon off)
            return done("unavailable", error=proc.stderr[-1500:])
        try:
            data = json.loads((work / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return done("crash", error=(proc.stderr or proc.stdout)[-1500:])
        return done("ok", data=data)


# ---------------------------------------------------------------------------
# one candidate
# ---------------------------------------------------------------------------
_STATUS = {"timeout": "timeout", "unavailable": "untestable_in_sandbox", "crash": "error"}


def _same_value(a: str, b: str) -> bool:
    try:
        x, y = ast.literal_eval(a), ast.literal_eval(b)
        return type(x) is type(y) and x == y
    except (ValueError, SyntaxError):
        return False


def _file_coverage(coverage: dict | None, file: str) -> dict:
    for name, data in (coverage or {}).get("files", {}).items():
        name = name.replace("\\", "/")
        if name in (file, f"/repo/{file}"):
            return data
    return {}


def run_one(candidate, pack, root: Path, framework_dir: str = "tests", image: str = IMAGE,
            sandbox_fn=None) -> RunResult:
    run = sandbox_fn or sandbox
    base = dict(target=candidate.target, kind=candidate.kind, attempt=candidate.attempt,
                uncovered_before=pack.uncovered)
    spent = 0.0

    def result(outcome: str, **extra) -> RunResult:
        return RunResult(**base, outcome=outcome, duration_s=round(spent, 3), **extra)

    violations = gate(candidate, pack)
    violations += [f"unsafe recording expression for {r.name}: use f(literals), Class.method(literals) "
                   f"or Class(literals).method(literals)"
                   for r in candidate.needs_recording if not recording_call(r.call, pack)]
    if violations:
        return result("gate_rejected", gate_violations=violations)

    # record twice, in separate processes, so unstable values are never frozen
    recorded: list[RecordedValue] = []
    bugs: list[PossibleBug] = []
    values: dict[str, str] = {}
    if candidate.needs_recording:
        job = {"mode": "record", "module": pack.module,
               "records": [{"name": r.name, "call": r.call} for r in candidate.needs_recording]}
        passes = []
        for _ in range(2):
            reply = run(root, job, image=image)
            spent += reply.get("duration", 0.0)
            if reply["status"] != "ok":
                return result(_STATUS[reply["status"]], error=reply.get("error", ""))
            if "import_error" in reply["data"]:
                return result("untestable_in_sandbox",
                              error=f"cannot import {pack.module}: {reply['data']['import_error']}")
            passes.append(reply["data"].get("records", {}))
        problems = []
        for rec in candidate.needs_recording:
            first, second = (p.get(rec.name, {"problem": "not recorded"}) for p in passes)
            entry = RecordedValue(name=rec.name, call=rec.call)
            if "raised" in first:
                entry.raised = first["raised"]
                entry.suspicious, entry.reason = True, "raised while recording"
                bugs.append(PossibleBug(target=candidate.target, call=rec.call,
                                        problem=f"raised {first['raised']}", detail=first.get("detail", "")))
                problems.append(f"{rec.call} raised {first['raised']}; if expected, use pytest.raises")
            elif "value" not in first:
                problems.append(f"{rec.call}: {first.get('problem', 'no value')}; assert on a literal attribute")
            elif "value" not in second or not _same_value(first["value"], second["value"]):
                entry.value_repr = first["value"]
                entry.suspicious, entry.reason = True, "differs between two runs"
                problems.append(f"{rec.call} is not deterministic")
            else:
                entry.value_repr = values[rec.name] = first["value"]
            recorded.append(entry)
        if problems:
            return result("error", error="; ".join(problems), recorded_values=recorded, possible_bugs=bugs)

    frozen = freeze(candidate.test_code, values)
    text = "\n".join(candidate.imports) + "\n\n\n" + frozen
    extra = dict(frozen_test_code=text, recorded_values=recorded,
                 assertion_count=count_assertions(ast.parse(frozen)))

    reply = run(root, {"mode": "test"}, test_text=text, test_dir=framework_dir, image=image)
    spent += reply.get("duration", 0.0)
    if reply["status"] != "ok":
        return result(_STATUS[reply["status"]], error=reply.get("error", ""), **extra)
    data = reply["data"]
    output = data.get("output", "")
    failures = data.get("failures", [])
    if data["exit"] != 0 or failures or data["skipped"] or not data["passed"]:
        if "ModuleNotFoundError" in output or any(h in output for h in NO_NETWORK_HINTS):
            outcome = "untestable_in_sandbox"
        elif failures and all(f["tag"] == "failure" and
                              f["message"].startswith(("assert", "AssertionError", "Failed:"))
                              for f in failures):
            outcome = "failed"
        else:
            outcome = "error"
        return result(outcome, error=output[-1800:], **extra)

    cov = _file_coverage(data.get("coverage"), pack.file)
    if cov:
        still = missing_branch_labels(pack.source, pack.lineno, cov)
        extra.update(uncovered_after=uncovered_score(pack.source, pack.lineno, cov),
                     missing_branches_after=still,
                     missing_lines_after=sorted(
                         n for n in cov.get("missing_lines", [])
                         if pack.lineno <= n < pack.lineno + len(pack.source.splitlines())),
                     branches_hit=len(set(pack.missing_branches) - set(still)))
    return result("passed", **extra)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--context", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--image", default=IMAGE)
    a = ap.parse_args(argv)
    candidates = CandidateFile.model_validate_json(Path(a.candidates).read_text(encoding="utf-8"))
    context = ContextFile.model_validate_json(Path(a.context).read_text(encoding="utf-8"))
    if candidates.fingerprint != context.fingerprint:
        ap.error("candidates and context come from different repository snapshots")
    try:
        ready = subprocess.run(["docker", "image", "inspect", a.image], capture_output=True,
                               timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ready = False
    if not ready:
        ap.error(f"Docker is not running or image '{a.image}' is missing (see Dockerfile.writer)")

    packs = {p.target: p for p in context.packs}
    results = []
    for c in candidates.candidates:
        try:
            r = run_one(c, packs[c.target], Path(context.root), context.framework.test_dir, a.image)
        except Exception as exc:                  # one bad candidate must not lose the others
            r = RunResult(target=c.target, kind=c.kind, attempt=c.attempt, outcome="error",
                          error=f"runner: {type(exc).__name__}: {exc}")
        results.append(r)
        print(f"{r.outcome:<22} {c.target} ({c.kind})")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([r.model_dump() for r in results], indent=2), encoding="utf-8")
    print(f"{len(results)} results -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
