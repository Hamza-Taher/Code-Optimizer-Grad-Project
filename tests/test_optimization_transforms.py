"""Each rule must speed up its pattern without changing results, and refuse unsafe code."""
import subprocess
import textwrap

import pytest

from optimization.optimizer import replace_function
from optimization.patch_apply import is_protected_path, make_diff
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
    ("def f(a, b):\n    return [x for x in a if x not in b]\n", [([1, 2, 3], [2]), ("ab", "a")], "b_lookup"),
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
])
def test_rule_keeps_results(code, args, expected):
    result = change(code)
    assert expected in result.source
    for a in args:
        assert run(result.source, "f", *a) == run(code, "f", *a)


@pytest.mark.parametrize("why, code", [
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
    ("star import may hide builtins", "from numpy import *\ndef f(v):\n    return [x / sum(v) for x in v]\n"),
])
def test_unsafe_code_is_left_alone(why, code):
    assert change(code) is None, why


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
    assert not is_protected_path("pkg/contest.py")


def test_model_rewrite_must_keep_the_signature():
    code = "class A:\n    def f(self, x):\n        return x\n\n    def g(self):\n        pass\n"
    out = replace_function(code, "A.f", "def f(self, x):\n    y = x\n    return y")
    assert run(out + "\ndef go():\n    return A().f(3)\n", "go") == 3
    assert "def g" in out
    assert replace_function(code, "A.f", "def f(self):\n    return 1") is None
    assert replace_function(code, "A.f", "import os") is None
