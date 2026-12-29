"""Each rule must speed up its pattern without changing results, and refuse unsafe code."""
import subprocess
import sys
import textwrap

import pytest

from optimization.optimizer import replace_function
from optimization.patch_apply import is_protected_path, make_diff
from optimization.python_project import (
    PythonProject, _declared_extras, _package, _plain_requirements, _unusual_test_files,
)
from optimization.transforms.python_transforms import RULES, apply_strategies


def change(code, name="f", strategies=None):
    return apply_strategies(textwrap.dedent(code), name, strategies or list(RULES))


def run(code, name, *args):
    scope = {}
    exec(code, scope)
    return scope[name](*args)


@pytest.mark.parametrize("code, args, expected", [
    ("def f(a, b):\n    out = []\n    for x in a:\n        if x in b:  # why\n            out.append(x)\n    return out\n",
     [([1, 2, 3], [2, 3, 4]), ("abc", "xbc"), ([1], {1: 2}), ([], [])], "b_lookup"),
    ("def f(a, b):\n    return [x for x in a if x not in b]\n", [([1, 2, 3], [2]), ("ab", "a"), ([1, 2], [[1], 2])],
     "except TypeError"),
    ("def f(xs):\n    seen = []\n    for x in xs:\n        if x not in seen: seen.append(x)\n    return seen\n",
     [([3, 1, 3, 1],), ([],)], "seen_lookup.add(x)"),
    ("def f(t):\n    q = [0]\n    out = []\n    while q:\n        n = q.pop(0)\n        out.append(n)\n"
     "        for c in t.get(n, ()):\n            q.append(c)\n    return out\n",
     [({0: [1, 2], 1: [3]},)], "popleft"),
    ("def f(v):\n    r = []\n    for x in v:\n        r.append(x / sum(v))\n    return r\n", [([1, 2, 5],), ([],)], "v_sum"),
    ("def f(v):\n    return [x / max(v) for x in v]\n", [([1, 2, 5],), ([],)], "default=None"),
    ("def f(v):\n    t = 0\n    for i in range(len(v)):\n        t += v[i] * i\n    return t\n",
     [([1, 2, 5],), ([],)], "enumerate(v)"),
    ("def f(v):\n    t = 0\n    for i in range(len(v)):\n        t += v[i]\n    return t\n", [([1, 2],)], "in v:"),
    ("def f(v):\n    out = []\n    for a, b in v:\n        if a:\n            out.append(b)\n    return out\n",
     [([(0, 1), (1, 2)],)], "[b for a, b in v if a]"),
    ("def f(n):\n    if n < 2:\n        return n\n    return f(n - 1) + f(n - 2)\n", [(15,)], "lru_cache"),
    ("def f(ch):\n    ch = ch.upper()\n    arr = {'A': 0, 'B': 1,  # why\n           'C': 2, 'D': 3}\n    return arr[ch]\n",
     [("a",), ("D",)], "arr = _ARR"),
    ("def f(v):\n    return sum(v, [])\n", [([[1], [], [2, 3]],), ([],)], "itertools.chain.from_iterable(v)"),
    ("def f(v):\n    return sum((x[1:] for x in v), start=[])\n", [([[1], [2, 3]],)], "itertools"),
    ("ORDER = ['K', 'Q', 'R', 'B', 'N', 'P']\ndef f(name: str, *, flip: bool = False) -> str:\n    w, b = name.split('v', 1)\n"
     "    w = ''.join(sorted(w, key=ORDER.index))\n    return b + 'v' + w if flip else w + 'v' + b\n",
     [("PKvK",), ("KQvKP",)], "@functools.lru_cache(maxsize=1024"),
    ("def f(v):\n    return '-'.join(str(x) for x in v if x), sum((x * 2 for x in v), 1), max((x for x in v), default=0)\n",
     [([1, 0, 5],), ([],)], "sum([x * 2 for x in v], 1)"),
    ("def f(v):\n    return list(x + 1 for x in v), set(x % 2 for x in v), tuple(y for x in v for y in (x, x))\n",
     [([1, 2, 5],), ([],)], "[x + 1 for x in v], {x % 2 for x in v}, tuple([y"),
    ("def f(v):\n    return max(sum(y for y in range(x)) for x in v)\n", [([1, 4],)], "max([sum([y for"),
    ("def f(v):\n    return any(\n        x > 2 and\n        x < 9 for x in v)\n", [([1, 4],), ([],), ([1, 9],)], "return True"),
    ("def f(v):\n    if v:\n        return all(a == b for a, b in v if a)\n    return None\n",
     [([(0, 1), (1, 1)],), ([(1, 2)],), ([],)], "if not (a == b):"),
    ("def f(v):\n    return any([x > 2 for x in v])\n", [([1, 4],), ([],)], "for x in v:"),
    ("def f(a: int, n: int):\n    return [pow(a, i) % n for i in range(1, n)] + [(a + 1) ** i % (n + 1) for i in range(n)]\n",
     [(3, 7), (-2, 9), (5, 1)], "pow(a + 1, i, n + 1)"),
    ("def f(v):\n    return sorted(v)[0], sorted(v, key=lambda x: -x)[0], sorted(v)[-1]\n", [([3, 1, 2],)], "min(v, key="),
    ("def f(d, v):\n    return [x for x in v if x in list(d.keys())]\n", [({1: 2}, [1, 2])], "if x in d]"),
    ("def f(v):\n    out = []\n    for x in v:\n        if x:\n            out = out + [x]\n        else:\n"
     "            out = out + [x, 1]\n    return out\n", [([1, 0, 5],), ([],)], "out.extend([x, 1])"),
    ("import re\ndef f(s):\n    return re.sub(r'a+', 'b', s, flags=re.I | re.M), re.split('b', s, maxsplit=1)\n",
     [("xAay",), ("abba",)], "_F_RE = re.compile(r'a+', re.I | re.M)"),
    ("def f(k):\n    return {'a': 1, 'b': 2, 'c': 3, 'd': 4}[k]\n", [("a",)], "_F_TABLE[k]"),
    ("import re\nWORD = re.compile('b+')\ndef f(s, n: int = 0):\n    if not (m := re.fullmatch('([a-z]+)([0-9]*)', s)):\n"
     "        raise ValueError(s)\n    return WORD.sub('x', m.group(1)), len(m[2]) + n\n", [("abb12",), ("q", 3)],
     "lru_cache(maxsize=1024"),
    ("def f(k):\n    if k:\n        w = [1, 2, 3, 4]\n    else:\n        w = [5, 6, 7, 8]\n    return sum(w)\n",
     [(0,), (1,)], "w = _W2"),
    ("def f(x, q, tolerance):\n    z, k, last = 0, 0, -1\n    z = 0\n    k = 0\n    last = -1\n"
     "    while abs(z - last) > tolerance:\n        last = z\n        z += 1 / ((k + q) ** x)\n        k += 1\n    return z\n"
     .replace("    z, k, last = 0, 0, -1\n", ""), [(2, 1, 0.01), (3, 2, 0.1)], "lru_cache(maxsize=1024"),
])
def test_rule_keeps_results(code, args, expected):
    result = change(code)
    assert expected in result.source
    for a in args:
        assert run(result.source, "f", *a) == run(code, "f", *a)


@pytest.mark.parametrize("why, code", [
    ("the loop variable has another meaning in the function", """
        def f(v, x):
            return any(x > 1 for x in v) if x else any(y for y in v)
        """),
    ("the exponent could be a fraction", """
        def f(a, b, n):
            return a ** b % n
        """),
    ("the exponent can be negative", """
        def f(a: int, n: int):
            return [n for i in range(-3, 3) if a ** (i - 3.0) % n]
        """),
    ("an empty list must raise the same error", """
        def f(v):
            try:
                return sorted(v)[0]
            except IndexError:
                return None
        """),
    ("someone else keeps the old list", """
        def f(v, keep):
            out = []
            for x in v:
                keep(out)
                out = out + [x]
            return out
        """),
    ("the list is read while it grows", """
        def f(v):
            out = [1, 2]
            for x in out:
                out = out + [x]
            return out
        """),
    ("the parameter could be an array", """
        def f(x, n):
            t = 0
            for k in range(n):
                t += x ** k
            return t
        """),
    ("the caller may change the table", """
        def f(k):
            t = {1: 2, 2: 3, 3: 4, 4: 5}
            t[k] = 1
            return t
        """),
    ("every item must be checked", """
        def f(v, test):
            found = any([test(x) for x in v])
            return found
        """),
    ("the recursive function may get a list", """
        def f(v, i, n):
            if i == n:
                return 0
            return max(f(v, i + 1, n), f(v, i + 1, n) + v[i])
        """),
    ("callers may change the list", """
        import re
        WORD = re.compile("b+")
        def f(s):
            return WORD.findall(s)
        """),
    ("the replacement is a function that may do anything", """
        import re
        WORD = re.compile("b+")
        def f(s: str, change):
            return WORD.sub(change, s)
        """),
    ("the pattern is not valid", """
        import re
        def f(s):
            return re.findall("(", s)
        """),
    ("`re` is another module here", """
        import regex as re
        def f(s):
            return re.match("a", s)
        """),
    ("the list grows inside the loop", """
        def f(a, b):
            for x in a:
                if x not in b:
                    b.append(x)
        """),
    ("unknown code may change the list", """
        def f(a, b, add):
            for x in a:
                if x not in b:
                    add(x)
        """),
    ("an attribute may be the same list", """
        def f(self, a):
            items = self.items
            for x in a:
                if x not in items:
                    self.add(x)
        """),
    ("an inner function changes the list", """
        def f(a):
            seen = [0]
            def add(x):
                seen.append(x)
            for x in a:
                if x not in seen:
                    add(x)
        """),
    ("the list escapes", """
        def f(a, g):
            seen = []
            g(seen)
            for x in a:
                if x not in seen:
                    seen.append(x)
        """),
    ("a generator runs later", "def f(a, b):\n    return (x for x in a if x in b)\n"),
    ("the queue is returned as a list", "def f(q0):\n    q = [q0]\n    q.pop(0)\n    return q\n"),
    ("items are replaced by index", "def f(v):\n    for i in range(len(v)):\n        v[i] = v[i] + 1\n"),
    ("the loop variable is used later",
     "def f(v):\n    out = []\n    for x in v:\n        out.append(x)\n    return out, x\n"),
    ("a comment would be lost",
     "def f(v):\n    out = []\n    for x in v:\n        # note\n        out.append(x)\n    return out\n"),
    ("max of an empty list must still raise",
     "def f(a, v):\n    for x in a:\n        print(x, max(v))\n"),
    ("the function has side effects",
     "def f(n):\n    print(n)\n    return n if n < 2 else f(n - 1) + f(n - 2)\n"),
    ("it depends on a global", "K = 1\ndef f(n):\n    return K if n < 2 else f(n - 1) + f(n - 2)\n"),
    ("sum is not the builtin", "from numpy import sum\ndef f(v):\n    return [x / sum(v) for x in v]\n"),
    ("the list is the fallback for items a set refused (more-itertools)", """
        def f(xs):
            seen, out = set(), []
            rest = []
            for x in xs:
                try:
                    if x not in seen:
                        seen.add(x)
                except TypeError:
                    if x not in rest:
                        rest.append(x)
        """),
    ("a partly filled list is still used (more-itertools)", """
        def f(k, feed, suppress):
            with suppress(StopIteration):
                out = []
                for _ in range(k):
                    out.append(feed(0))
            return out
        """),
    ("a constant list is changed", """
        def f(x):
            out = [1, 2, 3, 4]
            out.append(x)
            return out
        """),
    ("a constant list is handed out", """
        def f(x):
            out = [1, 2, 3, 4]
            return out
        """),
    ("the constant depends on the call", """
        def f(x):
            table = {1: x, 2: 0, 3: 0, 4: 0}
            return table[x]
        """),
    ("sum with a start value", """
        def f(v, first):
            return sum(v, [first])
        """),
    ("the argument may be a list, which a cache refuses", """
        def f(note):
            total = 0
            for x in note[1:]:
                total += len(x)
            return total
        """),
    ("the callers may change the result", """
        def f(text: str):
            return text.split()
        """),
    ("the callers may change the result, by way of a name", """
        def f(text: str):
            out = [1] * 3
            out += text.split()
            return out
        """),
    ("the result depends on a variable of the module", """
        LEVEL = [1]
        def g():
            LEVEL.append(1)
        def f(text: str) -> int:
            return len(text.strip()) + len(LEVEL)
        """),
    ("it prints", """
        def f(text: str) -> int:
            print(text)
            return len(text)
        """),
    ("it reads a file through another function", """
        def g(name):
            return open(name).read()
        def f(name: str) -> int:
            return len(g(name))
        """),
    ("the items are sets (networkx)", """
        def f(xs):
            seen = []
            for x in xs:
                cut = {y for y in x}
                if cut not in seen:
                    seen.append(cut)
        """),
    ("star import may hide builtins", "from numpy import *\ndef f(v):\n    return [x / sum(v) for x in v]\n"),
])
def test_unsafe_code_is_left_alone(why, code):
    assert change(code) is None, why


def test_constant_of_a_method_moves_above_its_class():
    code = textwrap.dedent("""
        import functools

        @functools.total_ordering
        class C:
            def __lt__(self, x):
                __t = [1, 2, 3, -4]
                return x in __t
            def __eq__(self, x):
                return False

        def f(x):
            return C() < x
        """)
    result = change(code, "C.__lt__")
    assert "_T = [1, 2, 3, -4]\n\n\n@functools.total_ordering" in result.source
    assert [run(result.source, "f", x) for x in (1, 7)] == [True, False]


def test_comments_newlines_and_imports_survive():
    code = ('"""Doc."""\r\nfrom __future__ import annotations\r\n\r\nclass A:\r\n    def f(self, a, é):\r\n'
            '        ü = "é"  # ü\r\n        return [x for x in a if x in é]\r\n')
    out = change(code, "A.f").source
    assert "# ü" in out and "\n" not in out.replace("\r\n", "")
    queue = '"""Doc."""\nfrom __future__ import annotations\n\ndef f(t):\n    q = [t]\n    while q:\n        q.pop(0)\n'
    out = change(queue).source
    compile(out, "x", "exec")
    assert out.index("__future__") < out.index("import collections") < out.index("def f")


@pytest.mark.parametrize("old, new", [
    (b"a = 1\nb = 2", b"a = 1\nb = 3"), (b"a = 1\r\nb = 2\r\n", b"a = 1\r\nb = 3\r\n"),
])
def test_git_accepts_the_patch(tmp_path, old, new):
    (tmp_path / "m.py").write_bytes(old)
    diff = make_diff("m.py", old.decode(), new.decode())
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "-"], cwd=tmp_path, input=diff.encode(), check=True)
    assert (tmp_path / "m.py").read_bytes() == new


def test_tests_are_protected():
    assert is_protected_path("pkg/test_a.py") and is_protected_path("conftest.py") and is_protected_path("tests/x.py")
    assert is_protected_path("tests.py") and is_protected_path("pkg/shop_tests.py") and is_protected_path("test.py")
    assert not is_protected_path("pkg/contest.py") and not is_protected_path("pkg/latest.py")


def test_model_rewrite_must_keep_the_signature():
    code = "class A:\n    def f(self, x):\n        return x\n\n    def g(self):\n        pass\n"
    out = replace_function(code, "A.f", "def f(self, x):\n    y = x\n    return y")
    assert run(out + "\ndef go():\n    return A().f(3)\n", "go") == 3
    assert "def g" in out
    assert replace_function(code, "A.f", "def f(self):\n    return 1") is None
    assert replace_function(code, "A.f", "import os") is None


def test_tests_with_fixtures_can_be_repeated(tmp_path):
    repo = tmp_path / "p"
    repo.mkdir()
    (repo / "test_a.py").write_text(textwrap.dedent("""
        import pytest
        shared = []
        @pytest.fixture(scope="module")
        def once():
            shared.append(1)
            return shared
        @pytest.fixture
        def fresh():
            return []
        def test_fresh(fresh, once):
            fresh.append(1)
            assert fresh == [1] and once == [1]
        class TestB:
            def setup_method(self):
                self.items = []
            def test_method(self):
                self.items.append(1)
                assert self.items == [1]
        ran = []
        def test_only_once():
            ran.append(1)
            assert ran == [1]
        """), encoding="utf-8")
    (repo / "test_b.py").write_text("def test_after(tmp_path):\n    assert tmp_path.is_dir()\n", encoding="utf-8")
    with PythonProject(repo, python=sys.executable) as project:
        project.prepare()
        tests = ["test_a.py::test_fresh", "test_a.py::TestB::test_method", "test_a.py::test_only_once", "test_b.py::test_after"]
        run = project.probe("bench", tests=tests, durations={}, seconds=0.1, max_repeats=5)
    assert [len(run.samples[t]) for t in tests] == [5, 5, 1, 5], run.output


def test_optional_requirements_are_found(tmp_path):
    (tmp_path / "setup.cfg").write_text(
        "[options.extras_require]\ntest =\n    pytest\n    # why\n    pytest-httpbin>=0.0.6\n"
        "    old; python_version < '3.9'\nall = Pillow\n", encoding="utf-8")
    found = _declared_extras(tmp_path, {"project": {"optional-dependencies": {"png": ["numpy>=1"]}}})
    assert found == {
        "png": ["numpy>=1"], "all": ["Pillow"],
        "test": ["pytest", "pytest-httpbin>=0.0.6", "old; python_version < '3.9'"],
    }
    assert [_package(r) for r in ["Some_Package[x]>=1.0", "numpy", "a.b ; python_version > '3'"]] == [
        "some-package", "numpy", "a.b"]


def test_packages_are_found_until_nothing_is_missing(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "1"\n[tool.hatch.envs.default]\n'
        'dependencies = ["pandas", "Pillow", "mypy", "pytest-benchmark[histogram]"]\n', encoding="utf-8")
    installed = []
    missing = iter(["pandas", "pillow", "unknown", ""])
    with PythonProject(repo) as project:
        monkeypatch.setattr(project, "_pip", lambda *args: (installed.append(args), (True, ""))[1])
        monkeypatch.setattr(project, "_run", lambda *a, **k: (1, f"No module named '{next(missing)}'", 0))
        project._install()
    assert installed == [("-e", "."), ("pytest-benchmark[histogram]",), ("pytest",), ("pandas",), ("Pillow",)]


def test_packages_that_cannot_be_installed_do_not_stop_the_others(tmp_path):
    (tmp_path / "requirements.txt").write_text("a==1  # comment\n\nb==1\nc>=2\nd==1\n", encoding="utf-8")
    wanted = _plain_requirements(tmp_path / "requirements.txt")
    assert wanted == ["a==1", "b==1", "c>=2", "d==1"]
    (tmp_path / "other.txt").write_text("-r base.txt\na\n", encoding="utf-8")
    assert _plain_requirements(tmp_path / "other.txt") == []

    project = PythonProject.__new__(PythonProject)
    project.warnings, installed = [], []

    def pip(*names):
        ok = not {"b==1", "d==1", "d"} & set(names)  # an older b is missing, d is missing altogether
        installed.extend(names if ok else ())
        return ok, ""

    project._pip = pip
    project._pip_each(wanted, newer=True)
    assert sorted(installed) == ["a==1", "b", "c>=2"]
    assert "b==1" in project.warnings[0] and project.warnings[1:] == ["could not install: d==1"]


def test_unusual_test_files_are_found(tmp_path):
    (tmp_path / "tests").mkdir()
    for name in ("tests/test.py", "shop_tests.py", "app.py"):
        (tmp_path / name).touch()
    assert _unusual_test_files(tmp_path) == ["shop_tests.py", "tests/test.py"]
    (tmp_path / "tests/test_a.py").touch()
    assert _unusual_test_files(tmp_path) == []


def test_blank_lines_after_an_import_above_a_function():
    result = change("def f(n):\n    if n < 2:\n        return n\n    return f(n - 1) + f(n - 2)\n")
    assert result.source.startswith("import functools\n\n\n@functools.lru_cache(")
