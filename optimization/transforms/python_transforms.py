"""Rule-based Python optimizations.

Each rule edits only the text it needs to, so comments and formatting survive, and
gives up when it cannot show that the change is safe. What a rule cannot prove (for
example that list items are hashable) is returned as an assumption for the reviewer.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Iterator

from optimization.models import ApproachTag

_FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)
_COMP = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_SCOPE = (*_FUNC, ast.Lambda, ast.ClassDef)

_SAFE_BUILTINS = {
    "abs", "all", "any", "bool", "bytes", "chr", "dict", "divmod", "enumerate", "float", "frozenset",
    "int", "isinstance", "len", "list", "max", "min", "ord", "pow", "print", "range", "repr",
    "reversed", "round", "set", "sorted", "str", "sum", "tuple", "type", "zip",
}
_PURE_METHODS = {
    "lower", "upper", "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines", "join", "format",
    "replace", "startswith", "endswith", "isdigit", "isalpha", "isalnum", "isspace", "title",
    "casefold", "encode", "decode", "get", "items", "keys", "values", "find", "count", "index",
}
_CACHE_BUILTINS = {
    "abs", "bool", "chr", "divmod", "float", "int", "len", "max", "min", "ord", "pow", "range",
    "round", "str", "sum", "tuple",
}


@dataclass
class TransformResult:
    source: str
    notes: list[str]
    assumptions: list[str]


@dataclass
class _Edit:
    edits: list[tuple[int, int, str]]
    note: str
    assumption: str = ""
    module: str = ""  # module that must be imported


class _Context:
    """One function in one source file, with the lookups the rules need."""

    def __init__(self, source: str, qualname: str):
        self.data = source.encode("utf-8")
        self.tree, functions, _names = _parsed(source)
        self.newline = "\r\n" if b"\r\n" in self.data else "\n"
        self.line_starts = [0] + [m.end() for m in re.finditer(rb"\n", self.data)]
        found = functions.get(qualname, [])
        if len(found) != 1:
            raise LookupError(qualname)
        self.func = found[0]
        self.parent: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(self.func):
            for child in ast.iter_child_nodes(node):
                self.parent[child] = node
        self.names: dict[str, list[ast.Name]] = {}
        for node in ast.walk(self.func):
            if isinstance(node, ast.Name):
                self.names.setdefault(node.id, []).append(node)
        a = self.func.args
        self.params = {p.arg for p in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg] if p}
        self.declared = {
            n for node in ast.walk(self.func) if isinstance(node, (ast.Global, ast.Nonlocal)) for n in node.names
        }
        self.has_try = any(isinstance(n, ast.Try) for n in ast.walk(self.func))

    # ---- text --------------------------------------------------------------------

    def start(self, node: ast.AST) -> int:
        return self.line_starts[node.lineno - 1] + node.col_offset

    def end(self, node: ast.AST) -> int:
        return self.line_starts[node.end_lineno - 1] + node.end_col_offset

    def text(self, node: ast.AST) -> str:
        return self.data[self.start(node):self.end(node)].decode("utf-8")

    def indent(self, stmt: ast.stmt) -> str | None:
        """Indentation of a statement that starts its own line, else None."""
        lead = self.data[self.line_starts[stmt.lineno - 1]:self.start(stmt)]
        if lead.strip() or self.data[self.start(stmt):].startswith(b"elif"):
            return None
        return lead.decode("utf-8")

    def before(self, stmt: ast.stmt, code: str) -> tuple[int, int, str] | None:
        indent = self.indent(stmt)
        if indent is None:
            return None
        pos = self.start(stmt)
        return pos, pos, f"{code}{self.newline}{indent}"

    def fresh_name(self, base: str) -> str:
        words = set(re.findall(r"\w+", self.data.decode("utf-8")))
        name, i = base, 2
        while name in words:
            name, i = f"{base}{i}", i + 1
        return name

    # ---- structure ---------------------------------------------------------------

    def ancestors(self, node: ast.AST) -> Iterator[tuple[ast.AST, ast.AST]]:
        """(child, parent) pairs from `node` up to the function."""
        while node is not self.func:
            up = self.parent[node]
            yield node, up
            node = up

    def statement(self, node: ast.AST) -> ast.stmt:
        while not isinstance(node, ast.stmt):
            node = self.parent[node]
        return node

    def loops(self, node: ast.AST) -> list[ast.AST]:
        """Loops that re-evaluate `node`, innermost first; [] if in a nested scope."""
        out: list[ast.AST] = []
        for child, up in self.ancestors(node):
            if isinstance(up, _SCOPE) and up is not self.func:
                return []
            if isinstance(up, ast.GeneratorExp) and not self._consumed_now(up):
                return []
            if isinstance(up, ast.For) and child is not up.iter and child not in up.orelse:
                out.append(up)
            elif isinstance(up, ast.While) and child not in up.orelse:
                out.append(up)
            elif isinstance(up, _COMP):
                first = up.generators[0]
                if not (child is first and self._inside(node, first.iter)):
                    out.append(up)
        return out

    def _consumed_now(self, gen: ast.GeneratorExp) -> bool:
        """The generator is used up on the spot, not kept and run later."""
        call = self.parent[gen]
        if not isinstance(call, ast.Call) or gen not in call.args:
            return False
        if isinstance(call.func, ast.Name):
            return call.func.id in {"all", "any", "dict", "frozenset", "list", "max", "min", "set", "sorted",
                                    "sum", "tuple"}
        return isinstance(call.func, ast.Attribute) and call.func.attr == "join"

    def _inside(self, node: ast.AST, root: ast.AST) -> bool:
        return any(n is node for n in ast.walk(root))

    def is_local(self, name: str) -> bool:
        if name in self.declared:
            return False
        for n in ast.walk(self.func):
            if isinstance(n, ast.comprehension) and any(
                isinstance(t, ast.Name) and t.id == name for t in ast.walk(n.target)
            ):
                return False
        return name in self.params or any(isinstance(n.ctx, ast.Store) for n in self.names.get(name, []))

    def bindings(self, name: str) -> list[ast.expr] | None:
        """Values assigned to `name`, or None if it is bound in any other way."""
        if name in self.params or name in self.declared:
            return None
        values: list[ast.expr] = []
        for n in self.names.get(name, []):
            if isinstance(n.ctx, ast.Load):
                continue
            up = self.parent[n]
            simple = isinstance(up, ast.Assign) and up.targets == [n]
            if not simple and not (isinstance(up, ast.AnnAssign) and up.value is not None):
                return None
            values.append(up.value)
        return values or None

    def is_new_container(self, name: str) -> bool:
        kinds = (ast.List, ast.ListComp, ast.Dict, ast.DictComp, ast.Set, ast.SetComp)
        ctors = {"list", "dict", "set", "sorted", "defaultdict", "Counter", "deque", "OrderedDict"}
        values = self.bindings(name)
        return bool(values) and all(
            isinstance(v, kinds) or (isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ctors)
            for v in values
        )

    def is_new_list(self, name: str) -> bool:
        values = self.bindings(name)
        return bool(values) and all(
            isinstance(v, (ast.List, ast.ListComp))
            or (isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in {"list", "sorted"})
            for v in values
        )

    def only_reads(self, node: ast.Name) -> bool:
        """This use of a list can neither change it nor hand it to someone who could."""
        up = self.parent[node]
        if not isinstance(node.ctx, ast.Load):
            return False
        if isinstance(up, ast.Compare):
            return node in up.comparators and isinstance(up.ops[up.comparators.index(node)], (ast.In, ast.NotIn))
        if isinstance(up, ast.Call):
            return node in up.args and isinstance(up.func, ast.Name) and up.func.id in _SAFE_BUILTINS
        if isinstance(up, (ast.For, ast.comprehension)):
            return node is up.iter
        if isinstance(up, ast.Subscript):
            return node is up.value and isinstance(up.ctx, ast.Load)
        return False

    def is_private_list(self, name: str) -> bool:
        """A list made here that no other code holds a reference to while we run."""
        if not self.is_new_list(name):
            return False
        for n in self.names[name]:
            if any(isinstance(up, _SCOPE) and up is not self.func for _child, up in self.ancestors(n)):
                return False  # used by an inner function that anyone might call
            if isinstance(n.ctx, ast.Store) or self.only_reads(n):
                continue
            up = self.parent[n]
            if isinstance(up, ast.Return):
                continue
            if isinstance(up, ast.Attribute) and isinstance(self.parent[up], ast.Call) and self.parent[up].func is up:
                continue
            return False
        return True

    def unchanged_in(self, name: str, loop: ast.AST) -> bool:
        """`name` keeps the same contents for as long as `loop` runs."""
        inside = list(ast.walk(loop))
        if any(isinstance(n, (ast.Yield, ast.YieldFrom, ast.Await, ast.AsyncFor, ast.AsyncWith, *_SCOPE))
               for n in inside):
            return False
        if any(isinstance(n, ast.Name) and n.id == name and not self.only_reads(n) for n in inside):
            return False
        if self.is_private_list(name):
            return True
        # Someone else may hold the same list, so nothing in the loop may run unknown code.
        for n in inside:
            if isinstance(n, ast.Call):
                f = n.func
                if isinstance(f, ast.Name) and (f.id in _SAFE_BUILTINS or f.id.endswith(("Error", "Exception"))):
                    if all(k.arg != "key" for k in n.keywords):
                        continue
                if isinstance(f, ast.Attribute):
                    if f.attr in _PURE_METHODS:
                        continue
                    if isinstance(f.value, ast.Name) and self.is_new_container(f.value.id):
                        continue
                return False
            if isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load):
                if not (isinstance(n.value, ast.Name) and self.is_new_container(n.value.id)):
                    return False
            if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
                if n.target.id in self.params:
                    return False
        return True

    def bound_before(self, name: str, stmt: ast.stmt) -> bool:
        """`name` certainly has a value when `stmt` starts."""
        if name in self.params:
            return True
        node: ast.AST = stmt
        while node is not self.func:
            up = self.parent[node]
            for block in ("body", "orelse", "finalbody"):
                stmts = getattr(up, block, None)
                if isinstance(stmts, list) and node in stmts:
                    for s in stmts[: stmts.index(node)]:
                        targets = s.targets if isinstance(s, ast.Assign) else [getattr(s, "target", None)]
                        if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None and any(
                            isinstance(t, ast.Name) and t.id == name for t in targets
                        ):
                            return True
            node = up
        return False

    def outermost_stable_loop(self, name: str, node: ast.AST) -> ast.AST | None:
        best = None
        for loop in self.loops(node):
            if not self.unchanged_in(name, loop) or not self.bound_before(name, self.statement(loop)):
                break
            best = loop
        return best


def iter_functions(tree: ast.AST, prefix: str = "") -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Every function with its __qualname__."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, _FUNC):
            yield prefix + node.name, node
            yield from iter_functions(node, f"{prefix}{node.name}.<locals>.")
        elif isinstance(node, ast.ClassDef):
            yield from iter_functions(node, f"{prefix}{node.name}.")
        else:
            yield from iter_functions(node, prefix)


# ---- rules -------------------------------------------------------------------------


def _list_lookup_to_set(c: _Context) -> _Edit | None:
    """`x in items` inside a loop, where items is a list that does not change."""
    groups: dict[tuple[str, ast.AST], list[ast.Name]] = {}
    for node in ast.walk(c.func):
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn))):
            continue
        right = node.comparators[0]
        if not isinstance(right, ast.Name) or right.id in {"self", "cls"} or not c.is_local(right.id):
            continue
        values = c.bindings(right.id)
        if values and not c.is_new_list(right.id) and c.is_new_container(right.id):
            continue  # already a set or dict
        if values and any("_lookup" in right.id or isinstance(v, ast.IfExp) for v in values):
            continue
        loop = c.outermost_stable_loop(right.id, node)
        if loop is not None:
            groups.setdefault((right.id, loop), []).append(right)
    for (name, loop), uses in groups.items():
        new = c.fresh_name(f"{name}_lookup")
        value = f"set({name})"
        if not c.is_new_list(name):
            value += f" if type({name}) in (list, tuple) else {name}"
        insert = c.before(c.statement(loop), f"{new} = {value}")
        if insert is None:
            continue
        return _Edit(
            [insert, *((c.start(u), c.end(u), new) for u in uses)],
            f"look up in a set instead of scanning the list `{name}`",
            f"the items of `{name}`, and the values looked up in it, are hashable",
        )
    return None


def _seen_list_to_set(c: _Context) -> _Edit | None:
    """`if x not in seen: seen.append(x)`: keep a set next to the list."""
    for name in c.names:
        values = c.bindings(name)
        if not values or len(values) != 1 or not c.is_private_list(name):
            continue
        lookups: list[ast.Name] = []
        appends: list[ast.Call] = []
        ok = True
        for n in c.names[name]:
            up = c.parent[n]
            if isinstance(up, ast.Compare) and n in up.comparators and len(up.ops) == 1 and c.loops(up):
                lookups.append(n)
            elif isinstance(up, ast.Attribute):
                call = c.parent[up]
                if up.attr != "append" or not isinstance(c.parent[call], ast.Expr) or len(call.args) != 1:
                    ok = False
                    break
                appends.append(call)
        if not ok or not lookups or not appends:
            continue
        items = [call.args[0] for call in appends]
        if not all(
            isinstance(n, (ast.Name, ast.Constant, ast.Tuple, ast.Load)) for item in items for n in ast.walk(item)
        ):
            continue
        assign = c.statement(values[0])
        if c.indent(assign) is None or not all(c.bound_before(name, c.statement(u)) for u in lookups):
            continue
        new = c.fresh_name(f"{name}_lookup")
        empty = isinstance(values[0], ast.List) and not values[0].elts
        sep = f"{c.newline}{c.indent(assign)}"
        edits = [(c.end(assign), c.end(assign), f"{sep}{new} = {'set()' if empty else f'set({name})'}")]
        for call, item in zip(appends, items):
            stmt = c.statement(call)
            indent = c.indent(stmt)
            joiner = "; " if indent is None else f"{c.newline}{indent}"
            edits.append((c.end(stmt), c.end(stmt), f"{joiner}{new}.add({c.text(item)})"))
        edits += [(c.start(u), c.end(u), new) for u in lookups]
        return _Edit(
            edits,
            f"track the items of `{name}` in a set for fast lookups",
            f"the items of `{name}`, and the values looked up in it, are hashable",
        )
    return None


def _queue_to_deque(c: _Context) -> _Edit | None:
    """`queue.pop(0)` shifts the whole list every time; a deque does not."""
    for name in c.names:
        values = c.bindings(name)
        if not values or not c.is_new_list(name):
            continue
        pops: list[ast.Call] = []
        for n in c.names[name]:
            if isinstance(n.ctx, ast.Store):
                continue
            if any(isinstance(p, _SCOPE) and p is not c.func for _child, p in c.ancestors(n)):
                break
            up = c.parent[n]
            if isinstance(up, ast.Attribute) and isinstance(c.parent[up], ast.Call) and c.parent[up].func is up:
                call = c.parent[up]
                if up.attr == "pop" and len(call.args) == 1:
                    if isinstance(call.args[0], ast.Constant) and call.args[0].value == 0:
                        pops.append(call)
                        continue
                    break
                if up.attr in {"append", "extend", "pop"}:
                    continue
                break
            if isinstance(up, (ast.While, ast.If, ast.IfExp)) and n is up.test:
                continue
            if isinstance(up, ast.UnaryOp) and isinstance(up.op, ast.Not):
                continue
            if isinstance(up, ast.Subscript) and c.only_reads(n) and not isinstance(up.slice, ast.Slice):
                continue
            if isinstance(up, ast.Call) and c.only_reads(n) and up.func.id == "len":
                continue
            if isinstance(up, (ast.Compare, ast.For, ast.comprehension)) and c.only_reads(n):
                continue
            break
        else:
            if pops:
                edits = [(c.start(v), c.end(v), f"collections.deque({c.text(v)})") for v in values]
                edits += [(c.start(p), c.end(p), f"{name}.popleft()") for p in pops]
                return _Edit(edits, f"use a deque for the queue `{name}`", module="collections")
    return None


def _hoist_invariant_call(c: _Context) -> _Edit | None:
    """`sum(items)` recomputed on every pass over data that does not change."""
    for node in ast.walk(c.func):
        if not (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1
            and isinstance(node.args[0], ast.Name) and not node.keywords
        ):
            continue
        fn, name = node.func.id, node.args[0].id
        if fn not in {"sum", "min", "max", "set"} or not c.is_local(name):
            continue
        if fn == "set" and not (isinstance(c.parent[node], ast.Compare) and node in c.parent[node].comparators):
            continue
        loop = c.outermost_stable_loop(name, node)
        if loop is None:
            continue
        call = c.text(node)
        if fn in {"min", "max"}:
            # An empty list must not raise here if the loop would never have run.
            source = loop.iter if isinstance(loop, ast.For) else (
                loop.generators[0].iter if isinstance(loop, _COMP) else None)
            if not (isinstance(source, ast.Name) and source.id == name):
                continue
            call = f"{fn}({name}, default=None)"
        new = c.fresh_name(f"{name}_{fn}")
        insert = c.before(c.statement(loop), f"{new} = {call}")
        if insert is None:
            continue
        same = [
            n for n in ast.walk(loop)
            if isinstance(n, ast.Call) and ast.dump(n) == ast.dump(node)
            and (fn != "set" or (isinstance(c.parent[n], ast.Compare) and n in c.parent[n].comparators))
        ]
        return _Edit(
            [insert, *((c.start(n), c.end(n), new) for n in same)],
            f"compute `{fn}({name})` once instead of on every pass",
            f"`{name}` is a normal collection, not a one-shot iterator",
        )
    return None


def _index_loop_to_iteration(c: _Context) -> _Edit | None:
    """`for i in range(len(items))` with `items[i]` in the body."""
    for loop in ast.walk(c.func):
        if not (isinstance(loop, ast.For) and isinstance(loop.target, ast.Name)):
            continue
        it = loop.iter
        if not (
            isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range"
            and len(it.args) == 1 and isinstance(it.args[0], ast.Call)
            and isinstance(it.args[0].func, ast.Name) and it.args[0].func.id == "len"
            and len(it.args[0].args) == 1 and isinstance(it.args[0].args[0], ast.Name)
        ):
            continue
        idx, name = loop.target.id, it.args[0].args[0].id
        if not c.is_local(name) or not c.is_local(idx) or not c.unchanged_in(name, loop):
            continue
        body = [n for s in loop.body for n in ast.walk(s) if isinstance(n, ast.Name)]
        if any(n.id == idx and not isinstance(n.ctx, ast.Load) for n in body):
            continue
        item_uses = [
            c.parent[n] for n in body
            if n.id == name and isinstance(c.parent[n], ast.Subscript)
            and isinstance(c.parent[n].slice, ast.Name) and c.parent[n].slice.id == idx
        ]
        if not item_uses:
            continue
        inner = {u.slice for u in item_uses}
        index_needed = any(n not in inner and n is not loop.target for n in c.names[idx])
        item = c.fresh_name(f"{name}_item")
        header = f"{idx}, {item}" if index_needed else item
        source = f"enumerate({name})" if index_needed else name
        return _Edit(
            [(c.start(loop.target), c.end(loop.target), header), (c.start(it), c.end(it), source),
             *((c.start(u), c.end(u), item) for u in item_uses)],
            f"loop over `{name}` directly instead of by index",
            f"`{name}` is a sequence such as a list, not a dict with integer keys",
        )
    return None


def _append_loop_to_comprehension(c: _Context) -> _Edit | None:
    """`out = []` directly followed by a loop that only appends to it."""
    if c.has_try:
        return None
    for parent in ast.walk(c.func):
        for block in ("body", "orelse"):
            stmts = getattr(parent, block, None)
            if not isinstance(stmts, list):
                continue
            for first, loop in zip(stmts, stmts[1:]):
                edit = _comprehension(c, first, loop)
                if edit:
                    return edit
    return None


def _comprehension(c: _Context, first: ast.AST, loop: ast.AST) -> _Edit | None:
    if not (isinstance(first, (ast.Assign, ast.AnnAssign)) and isinstance(loop, ast.For) and not loop.orelse):
        return None
    targets = first.targets if isinstance(first, ast.Assign) else [first.target]
    if len(targets) != 1 or not isinstance(targets[0], ast.Name):
        return None
    out = targets[0].id
    if not isinstance(first.value, ast.List) or first.value.elts or out in c.declared or len(loop.body) != 1:
        return None
    stmt, test = loop.body[0], None
    if isinstance(stmt, ast.If) and not stmt.orelse and len(stmt.body) == 1:
        stmt, test = stmt.body[0], stmt.test
    call = stmt.value if isinstance(stmt, ast.Expr) else None
    if not (
        isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "append"
        and isinstance(call.func.value, ast.Name) and call.func.value.id == out
        and len(call.args) == 1 and not call.keywords and not isinstance(call.args[0], ast.Starred)
    ):
        return None
    inside = list(ast.walk(loop))
    if any(isinstance(n, (ast.Yield, ast.YieldFrom, ast.Await, ast.NamedExpr, *_SCOPE)) for n in inside):
        return None
    if sum(isinstance(n, ast.Name) and n.id in {out, "super"} for n in inside) != 1:
        return None
    if not all(isinstance(n, (ast.Name, ast.Tuple, ast.List, ast.Store)) for n in ast.walk(loop.target)):
        return None
    members = set(inside)
    loop_vars = {n.id for n in ast.walk(loop.target) if isinstance(n, ast.Name)}
    if any(n not in members for v in loop_vars for n in c.names[v]) or loop_vars & (c.params | c.declared):
        return None
    if "#" in c.text(loop) or c.indent(loop) is None:
        return None
    it = c.text(loop.iter)
    if isinstance(loop.iter, ast.Tuple) and not it.startswith("("):
        it = f"({it})"
    cond = f" if {c.text(test)}" if test is not None else ""
    comp = f"[{c.text(call.args[0])} for {c.text(loop.target)} in {it}{cond}]"
    start = c.line_starts[loop.lineno - 1]
    end = c.end(loop)
    if c.data[end:end + 2] == b"\r\n":
        end += 2
    elif c.data[end:end + 1] == b"\n":
        end += 1
    return _Edit(
        [(c.start(first.value), c.end(first.value), comp), (start, end, "")],
        f"build `{out}` with a list comprehension",
    )


def _cache_recursion(c: _Context) -> _Edit | None:
    """Memoize a pure function that calls itself more than once."""
    f = c.func
    if f not in c.tree.body or not isinstance(f, ast.FunctionDef) or f.decorator_list:
        return None
    a = f.args
    if not c.params or a.vararg or a.kwarg or a.defaults or a.kw_defaults:
        return None
    if any(isinstance(n, ast.Name) and n.id == f.name and not isinstance(n.ctx, ast.Load) for n in ast.walk(c.tree)):
        return None
    stored = {n.id for uses in c.names.values() for n in uses if isinstance(n.ctx, ast.Store)}
    annotations = {
        n for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs] if arg.annotation for n in ast.walk(arg.annotation)
    }
    if f.returns:
        annotations |= set(ast.walk(f.returns))
    self_calls = 0
    for n in ast.walk(f):
        if n in annotations or n is f:
            continue
        if isinstance(n, (
            ast.List, ast.Dict, ast.Set, *_COMP, ast.Yield, ast.YieldFrom, ast.Await, ast.Global, ast.Nonlocal,
            ast.Attribute, ast.Import, ast.ImportFrom, ast.With, ast.Delete, *_SCOPE,
        )):
            return None
        if isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load):
            return None
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            if n.id == f.name:
                if not (isinstance(c.parent[n], ast.Call) and c.parent[n].func is n):
                    return None
                self_calls += 1
            elif n.id not in stored | c.params | _CACHE_BUILTINS and not n.id.endswith(("Error", "Exception")):
                return None
    if self_calls < 2:
        return None
    return _Edit(
        [(c.start(f), c.start(f), f"@functools.lru_cache(maxsize=65536, typed=True){c.newline}")],
        f"remember results of the recursive function `{f.name}`",
        f"the arguments of `{f.name}` are hashable; the cache may keep up to 65536 results in memory",
        module="functools",
    )


# ---- driver ------------------------------------------------------------------------

_Rule = Callable[[_Context], "_Edit | None"]

RULES: dict[ApproachTag, tuple[_Rule, ...]] = {
    "data_structure": (_list_lookup_to_set, _seen_list_to_set, _queue_to_deque),
    "lazy_eval": (_hoist_invariant_call,),
    "algo_replace": (_index_loop_to_iteration,),
    "avoid_allocation": (_append_loop_to_comprehension,),
    "cache": (_cache_recursion,),
}


def _module_names(tree: ast.Module) -> set[str]:
    """Every name the file binds anywhere, except by plain `import x`."""
    names: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            names.add(n.id)
        elif isinstance(n, (*_FUNC, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, ast.arg):
            names.add(n.arg)
        elif isinstance(n, ast.ImportFrom):
            names |= {a.asname or a.name for a in n.names}
        elif isinstance(n, ast.Import):
            names |= {a.asname for a in n.names if a.asname}
    return names


@lru_cache(maxsize=8)
def _parsed(source: str) -> tuple[ast.Module, dict[str, list[ast.AST]], set[str]]:
    """Tree, functions by qualified name, and bound names. Shared, so never modified."""
    tree = ast.parse(source)
    functions: dict[str, list[ast.AST]] = {}
    for qualname, node in iter_functions(tree):
        functions.setdefault(qualname, []).append(node)
    return tree, functions, _module_names(tree)


def _add_import(source: str, module: str) -> str:
    tree = ast.parse(source)
    for n in tree.body:
        if isinstance(n, ast.Import) and any(a.name == module and not a.asname for a in n.names):
            return source
    nl = "\r\n" if "\r\n" in source else "\n"
    lines = re.findall(r"[^\n]*\n|[^\n]+", source)
    body = tree.body
    at = 0  # number of lines to keep above the new import
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        at = body[0].end_lineno
    for n in body:
        if isinstance(n, ast.ImportFrom) and n.module == "__future__":
            at = n.end_lineno
    if at == 0:
        while at < len(lines) and lines[at].startswith("#"):
            at += 1
    lines.insert(at, f"import {module}{nl}")
    return "".join(lines)


def apply_strategies(source: str, qualname: str, strategies: list[ApproachTag]) -> TransformResult | None:
    """Apply every rule of the given strategies to one function; None if nothing fits."""
    if source.startswith("\ufeff") or re.search(r"\r(?!\n)", source):
        return None
    notes: list[str] = []
    assumptions: list[str] = []
    for strategy in strategies:
        for rule in RULES.get(strategy, ()):
            for _ in range(10):
                try:
                    ctx = _Context(source, qualname)
                except (SyntaxError, LookupError, ValueError):
                    return None
                bound = _parsed(source)[2]
                if "*" in bound or bound & (_SAFE_BUILTINS | {"collections", "functools"}):
                    return None
                if ctx.names.keys() & {"locals", "vars", "eval", "exec"}:
                    return None
                edit = rule(ctx)
                if edit is None:
                    break
                data = ctx.data
                # Later edits first; at one position, insertions go before replacements.
                for start, end, text in sorted(edit.edits, key=lambda e: (e[0], e[1]), reverse=True):
                    data = data[:start] + text.encode("utf-8") + data[end:]
                updated = data.decode("utf-8")
                if edit.module:
                    updated = _add_import(updated, edit.module)
                try:
                    ast.parse(updated)
                except SyntaxError:
                    break
                source = updated
                notes.append(edit.note)
                if edit.assumption and edit.assumption not in assumptions:
                    assumptions.append(edit.assumption)
    return TransformResult(source, notes, assumptions) if notes else None
