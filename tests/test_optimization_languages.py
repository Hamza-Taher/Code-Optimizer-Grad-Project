"""JavaScript, TypeScript, Java and C# support in Stage 3."""
import json
import re
import shutil
import subprocess

import pytest
from helpers import write

pytest.importorskip("tree_sitter")

from optimization.foreign_project import DotnetProject, JavaProject, NodeProject  # noqa: E402
from optimization.measurement import compare_behavior  # noqa: E402
from optimization.patch_apply import is_protected_path  # noqa: E402
from optimization.stage_config import OptimizationStageConfig  # noqa: E402
from optimization.stage_runner import _find_project, run_optimization_stage  # noqa: E402
from optimization.syntax import SourceFile, replace_function  # noqa: E402
from optimization.transforms.syntax_rules import SYNTAX_RULES, apply_syntax_rules  # noqa: E402
from optimization.workspace import ProbeResult, ProjectError  # noqa: E402

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")


def change(rel, code):
    name = next(iter(SourceFile(rel, code).functions))
    return apply_syntax_rules(rel, code, name, list(SYNTAX_RULES))


def evaluate(cases):
    """Run [(code, call)] in Node and return the JSON results."""
    script = "const out = [];\n" + "\n".join(
        f"out.push((() => {{ {code}\n return JSON.stringify([{call}]); }})());" for code, call in cases)
    done = subprocess.run(["node", "-e", script + "\nconsole.log(JSON.stringify(out));"],
                          capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


@needs_node
def test_javascript_rules_keep_results():
    samples = [
        ("function f(a, b) { return a.filter((x) => !b.includes(x)); }", "bLookup",
         "f([1,2,NaN],[2,NaN]), f(['a','cat'],'cat'), f([],null)"),
        ("const f = (a, b) => a.filter(x => b.indexOf(x) === -1);", "!(bLookup", "f([1,2],[2]), f(['a','z'],'cat')"),
        ("function f(a) { const s = []; for (const x of a) { if (!s.includes(x)) s.push(x) }\n return s }", "sLookup.add",
         "f([3,1,3,'1'])"),
        ("function f(a) { const s = []\n a.forEach(x => { if (s.indexOf(x) < 0) { s.push(x) } })\n return s }",
         "sLookup.add", "f([3,1,3])"),
        ("function f(t) { const q = [0]; const o = []; while (q.length) { const n = q.shift(); o.push(n);"
         " for (const c of t[n] || []) q.push(c); } return o; }", "qHead++", "f({0:[1,2],1:[3]})"),
        ("function f(a) { let r = []; for (const x of a) { r = [...r, x, x * 2]; } return r; }", "r.push(x, x * 2)", "f([1,2])"),
        ("const f = a => a.reduce((m, x) => ({ ...m, [x.id]: x, last: x.id }), {});", "m[x.id] = x; m.last = x.id;",
         "f([{id:'a'},{id:'b'}])"),
        ("const f = a => a.reduce((m, x) => [...m, x + 1], []);", "m.push(x + 1)", "f([1,2])"),
    ]
    cases = []
    for code, expected, call in samples:
        result = change("a.js", code)
        assert result and expected in result.source, code
        cases += [(code, call), (result.source, call)]
    results = evaluate(cases)
    assert results[::2] == results[1::2]


@pytest.mark.parametrize("rel, code, expected", [
    ("a.ts", "function f(a: number[], b: readonly number[]) { return a.filter(x => b.includes(x)); }", "new Set<any>"),
    ("A.java", "class A { long f(List<Integer> a, List<Integer> b) { return a.stream().filter(x -> b.contains(x)).count(); } }",
     "new java.util.HashSet<Object>(b)"),
    ("A.java", "class A { List<String> f(List<String> a) { List<String> s = new ArrayList<>(); for (String x : a) "
               "{ if (!s.contains(x)) s.add(x); } return s; } }", "{ s.add(x); sLookup.add(x); }"),
    ("A.java", "class A { String f(char[] c) { String s = \"\"; for (int i = 0; i < 3; i++) { s += c; } return s; } }",
     "append(String.valueOf((Object) (c)))"),
    ("A.java", "class A { int f(int n) { List<Integer> q = new ArrayList<>(); q.add(n); while (!q.isEmpty()) "
               "{ int x = q.remove(0); if (x > 0) q.add(x - 1); } return n; } }", "q.get(qHead++)"),
    ("A.cs", "class A { int F(int[] a, int[] b) => a.Count(x => b.Contains(x)); }", "HashSet<int>(b); return a.Count("),
    ("A.cs", "class A { string F(int n) { var s = \"\"; for (int i = 0; i < n; i++) { s += i; } return s; } }", ".Append(i)"),
    ("A.cs", "class A { int F(int n) { var q = new List<int>(); q.Add(n); while (q.Count > 0) { var x = q[0]; "
             "q.RemoveAt(0); if (x > 0) q.Add(x - 1); } return n; } }", "var x = q[qHead]; qHead++;"),
])
def test_other_language_rules(rel, code, expected):
    result = change(rel, code)
    assert result and expected in result.source
    assert SourceFile(rel, result.source).valid


@pytest.mark.parametrize("why, rel, code", [
    ("the list grows inside the loop", "a.js", "function f(a, b) { for (const x of a) { if (!b.includes(x)) b.push(x); } }"),
    ("unknown code may change the list", "a.js", "function f(a, b, g) { for (const x of a) { if (b.includes(x)) g(x); } }"),
    ("it is text, not a list (validator.js)", "a.js",
     "function f(ds, s) { const d = ds.find(x => s.indexOf(x) !== -1); return s.split(d); }"),
    ("it was made by a text method (npm)", "a.js",
     "function f(xs, t) { const s = t.toUpperCase(); for (const x of xs) { if (s.indexOf(x) > -1) return x; } }"),
    ("the callback runs later", "a.js", "function f(b, on) { on('x', (x) => b.includes(x)); }"),
    ("other tasks run in between", "a.js", "function f(a, b) { for (const x of a) { if (b.includes(x)) { (async () => { await x; })(); } } }"),
    ("an old copy is still used", "a.js", "function f(a) { let r = []; const all = []; for (const x of a) { r = [...r, x]; all.push(r); } return all; }"),
    ("the queue escapes", "a.js", "function f(g) { const q = [1]; while (q.length) { q.shift(); g(q); } }"),
    ("the accumulator is used elsewhere", "a.js", "const f = a => a.reduce((m, x) => ({ ...m, [x]: m }), {});"),
    ("a string is not a list", "A.cs", "class A { int F(string[] a, string b) { int n = 0; foreach (var x in a) { if (b.Contains(x)) n++; } return n; } }"),
    ("the set may compare differently", "A.cs", "class A { int F(int[] a, ICollection<int> b) => a.Count(x => b.Contains(x)); }"),
    ("the query runs later", "A.cs", "class A { IEnumerable<int> F(int[] a, List<int> b) { return a.Where(x => b.Contains(x)); } }"),
    ("the stream runs later", "A.java", "class A { Stream<Integer> f(List<Integer> a, List<Integer> b) { return a.stream().filter(x -> b.contains(x)); } }"),
    ("the text is read in the loop", "A.java", "class A { String f(int n) { String s = \"\"; for (int i = 0; i < n; i++) { s += i; g(s); } return s; } }"),
    ("the list is a field", "A.java", "class A { List<Integer> b; void f(List<Integer> a) { for (int x : a) { if (!b.contains(x)) add(x); } } }"),
])
def test_unsafe_code_is_left_alone(why, rel, code):
    assert change(rel, code) is None, why


@needs_node
def test_instrumented_javascript_behaves_the_same(tmp_path):
    code = ("'use strict';\nconst f = (a) => ({ n: a.length });\nclass A { constructor(x) { this.x = x; } "
            "get(y) { 'use strict'; if (y) { return this.x + y; } return; } }\n"
            "function g(n) { return n ? g(n - 1) : 0 }\n")
    file = SourceFile("a.js", code)
    timed = file.instrument({q: i for i, q in enumerate(file.functions)}, record=True)
    stub = "process.__opt = { e: () => 0, x: () => {}, r: (id, v) => v };\n"
    call = "f([1,2]), new A(2).get(3), new A(1).get(0) === undefined, g(5)"
    assert evaluate([(code, call), (stub + timed, call)])[0] == evaluate([(stub + timed, call)])[0]


def test_functions_are_found_and_named():
    js = SourceFile("a.js", "exports.a = function () {}; const o = { b() {}, c: () => 1 }; class K { d() {} }\n"
                            "async function e() {} function* g() {}")
    assert {"a", "b", "c", "K.d", "e"} <= set(js.functions)
    assert not js.functions["e"].measurable
    java = SourceFile("A.java", "class A { void f() {} void f(int x) {} abstract static class B { abstract void g(); } }")
    assert list(java.functions) == ["A.f", "A.f#2"]
    cs = SourceFile("A.cs", "class A { async Task F() { await G(); } IEnumerable<int> H() { yield return 1; } int I() => 1; }")
    assert [f.measurable for f in cs.functions.values()] == [False, False, True]


def test_model_rewrite_must_keep_the_header():
    code = "class A {\n    int f(int n) { return n; }\n    int g() { return 1; }\n}\n"
    out = replace_function("A.java", code, "A.f", "int f(int n) {\n        return n + 0;\n    }")
    assert "n + 0" in out and "int g()" in out
    assert replace_function("A.java", code, "A.f", "int f(long n) { return 0; }") is None
    assert replace_function("A.java", code, "A.f", "int f(int n) { return n; } int h() { return 1 }") is None


def test_recorded_results_ignore_what_varies():
    def run(*digests):
        return ProbeResult(completed=True, all_recorded=True, records=NodeProject._as_records(list(digests)))
    before = [run("a", "b", "b", "now1"), run("a", "b", "b", "now2")]
    assert compare_behavior(before, run("0", "a", "b", "b")) == (3, 0)
    assert compare_behavior(before, run("a", "b", "changed", "now3"))[1] == 1


def test_test_files_are_protected():
    for rel in ("src/a.test.ts", "src/__tests__/a.js", "src/test/java/A.java", "x/FooTests.cs", "Shop.Tests/Helper.cs", "a.spec.js"):
        assert is_protected_path(rel), rel
    for rel in ("src/latest.js", "src/Contest.java", "src/contests.cs"):
        assert not is_protected_path(rel), rel


def test_project_detection(tmp_path):
    write(tmp_path, "web/package.json", "{}")
    assert _find_project(tmp_path, "", None) == ("web", "node")
    write(tmp_path, "api/pom.xml", "")
    with pytest.raises(ProjectError, match="--subdir api"):
        _find_project(tmp_path, "", None)
    assert _find_project(tmp_path, "", "java") == ("api", "java")
    write(tmp_path / "net", "src/A/A.csproj", "")
    write(tmp_path / "net", "test/B/B.csproj", "")
    assert _find_project(tmp_path / "net", "", None) == ("", "dotnet")


@pytest.mark.parametrize("script, runner, args", [
    ("jest --coverage --config jest.json", "jest", ["--config", "jest.json"]),
    ("npm run lint && cross-env NODE_ENV=test nyc mocha -r ts-node/register 'test/**/*.ts'", "mocha",
     ["-r", "ts-node/register", "test/**/*.ts"]),
    ("vitest run", "vitest", []),
    ("node --import tsx --test test/", "node", ["--import", "tsx", "--test", "test/"]),
    ("ava", "script", []),
    ("npm run test:ci", "mocha", ["--require", "@babel/register", "--recursive"]),
    ("run-s lint test:ci", "mocha", ["--require", "@babel/register", "--recursive"]),
])
def test_test_script_is_understood(tmp_path, script, runner, args):
    write(tmp_path / "p", "package.json", "{}")
    with NodeProject(tmp_path / "p") as project:
        project.scripts = {"test": script, "lint": "eslint .", "test:ci":
                           "nyc mocha --require @babel/register --reporter dot --recursive"}
        assert project._find_runner() == (runner, args)


def test_missing_tests_block_the_run(tmp_path):
    write(tmp_path / "p", "package.json", "{}")
    if shutil.which("npm"):
        code, report = run_optimization_stage(repo_path=tmp_path / "p", output_dir=tmp_path / "out")
        assert code == 1 and "no test script" in report.preflight.blocked_reasons[0]


def test_dotnet_results_are_read(tmp_path, monkeypatch):
    write(tmp_path / "p", "App/App.csproj", "<Project/>")
    write(tmp_path / "p", "App/Core/A.cs", "class A { int F() { return 1; } }")
    with DotnetProject(tmp_path / "p") as project:
        project.dotnet, project.targets = "dotnet", ["App/App.csproj"]

        def fake(argv, **_kw):
            folder = argv[argv.index("--results-directory") + 1]
            write(tmp_path, "x", "")
            from pathlib import Path
            write(Path(folder), "r.trx", (
                '<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>'
                '<UnitTestResult testId="1" testName="Adds" outcome="Passed" duration="00:00:01.5000000"/>'
                '<UnitTestResult testId="1" testName="Breaks" outcome="Failed"/></Results><TestDefinitions>'
                '<UnitTest id="1"><TestMethod className="N.T"/></UnitTest></TestDefinitions></TestRun>'))
            return 0, "", False
        monkeypatch.setattr(project, "_run", fake)
        result = project.probe("run")
        assert result.outcomes == {"N.T.Adds": "passed", "N.T.Breaks": "failed"}
        assert result.durations["N.T.Adds"] == 1.5
        probe = project._probe_files(project.root, ["App/Core/A.cs"], 1)
        assert [p.relative_to(project.root).as_posix() for p in probe] == ["App/OptProbe.g.cs"]


def test_java_probe_goes_to_the_source_root(tmp_path):
    write(tmp_path / "p", "src/main/java/a/b/C.java", "package a.b;\nclass C {}")
    with JavaProject(tmp_path / "p") as project:
        (path, code), = project._probe_files(project.root, ["src/main/java/a/b/C.java"], 7).items()
        assert path.relative_to(project.root).as_posix() == "src/main/java/optprobe/OptProbe.java"
        assert re.search(r"COUNT = 7;", code)


@needs_node
def test_optimizes_a_javascript_project(tmp_path):
    root = tmp_path / "repo"
    write(root, "package.json", '{"name": "x", "scripts": {"test": "node --test"}}')
    source = "exports.common = (a, b) => a.filter((x) => b.includes(x)); // keep me\n"
    write(root, "lib.js", source)
    write(root, "test/lib.test.js",
          "const { common } = require('../lib');\nconst r = Array.from({ length: 6000 }, (_, i) => 'k' + i);\n"
          "require('node:test')('common', () => { if (common(r, r.slice(3000)).length !== 3000) throw Error(); });\n")
    config = OptimizationStageConfig(benchmark_iterations=3, screening_iterations=2)
    code, report = run_optimization_stage(repo_path=root, output_dir=tmp_path / "out", config=config)
    assert code == 0, report.preflight.blocked_reasons
    assert report.stage_stats["accepted"] == 1
    assert report.hotspot_outcomes[0].verdict.speedup_median > 2
    patch = (tmp_path / "out/optimized.patch").read_text(encoding="utf-8")
    assert "bLookup" in patch and "// keep me" in patch
    assert (root / "lib.js").read_text(encoding="utf-8") == source


@needs_node
def test_a_project_that_tests_its_built_files(tmp_path):
    """As validator.js does: the source must be optimized, not the ignored build output."""
    root = tmp_path / "repo"
    write(root, "package.json", '{"name": "x", "scripts": {"test": "npm run t", "t": "node --test", "build": "node build.cjs"}}')
    write(root, "build.cjs", "const fs = require('fs'); fs.mkdirSync('lib', { recursive: true });\n"
                             "fs.copyFileSync('src/a.js', 'lib/a.js');\n")
    write(root, "src/a.js", "exports.common = (a, b) => a.filter((x) => b.includes(x));\n")
    write(root, "test/a.test.js",
          "const { common } = require('../lib/a');\nconst r = Array.from({ length: 6000 }, (_, i) => 'k' + i);\n"
          "require('node:test')('common', () => { if (common(r, r.slice(3000)).length !== 3000) throw Error(); });\n")
    config = OptimizationStageConfig(benchmark_iterations=3, screening_iterations=2)
    code, report = run_optimization_stage(repo_path=root, output_dir=tmp_path / "out", config=config)
    assert code == 0, report.preflight.blocked_reasons
    patch = (tmp_path / "out/optimized.patch").read_text(encoding="utf-8")
    assert "a/src/a.js" in patch and "lib/a.js" not in patch


@needs_node
def test_nothing_measured_is_an_error(tmp_path):
    root = tmp_path / "repo"
    write(root, "package.json", '{"name": "x", "scripts": {"test": "node --test"}}')
    write(root, "lib.js", "exports.f = () => 1;\n")
    write(root, "test/a.test.js", "require('node:test')('nothing', () => {});\n")
    code, report = run_optimization_stage(repo_path=root, output_dir=tmp_path / "out")
    assert code == 1 and "never ran a function" in report.preflight.blocked_reasons[0]
