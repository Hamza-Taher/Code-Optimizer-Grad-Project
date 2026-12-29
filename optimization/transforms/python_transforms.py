"""Rule-based Python optimizations.

Each rule edits only the text it needs to, so comments and formatting survive, and
gives up when it cannot show that the change is safe. What a rule cannot prove (for
example that list items are hashable) is returned as an assumption for the reviewer.
"""
from __future__ import annotations

import ast
import re
import warnings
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


# These save a fixed part of the time, however much data there is.
SMALL_GAINS = (
    "collect the items in a list instead of a generator",
    "return from a plain loop instead of a generator",
)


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
        self.data, self.line_starts = _lines(source)
        self.tree, functions, _names = _parsed(source)
        self.newline = "\r\n" if b"\r\n" in self.data else "\n"
        found = functions.get(qualname, [])
        if len(found) != 1:
            raise LookupError(qualname)
        self.func = found[0]
        self.nodes = list(ast.walk(self.func))
        self.parent: dict[ast.AST, ast.AST] = {}
        for node in self.nodes:
            for child in ast.iter_child_nodes(node):
                self.parent[child] = node
        self.names: dict[str, list[ast.Name]] = {}
        for node in self.nodes:
            if isinstance(node, ast.Name):
                self.names.setdefault(node.id, []).append(node)
        a = self.func.args
        self.params = {p.arg for p in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg] if p}
        self.declared = {
            n for node in self.nodes if isinstance(node, (ast.Global, ast.Nonlocal)) for n in node.names
        }
        # After an exception that is handled here, a half-finished list may still be used.
        self.has_try = any(
            isinstance(n, (ast.Try, ast.TryStar)) or isinstance(n, (ast.With, ast.AsyncWith)) and not all(
                isinstance(i.context_expr, ast.Call) and isinstance(i.context_expr.func, ast.Name)
                and i.context_expr.func.id == "open" for i in n.items)
            for n in self.nodes)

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

    def top_statement(self) -> ast.stmt:
        """The statement of the file that holds the function: itself, or the class around it."""
        return next(n for n in self.tree.body if n.end_lineno >= self.func.lineno)

    def top_position(self) -> int:
        """Where a new line of the file can go to be ready before the function runs."""
        top = self.top_statement()
        line = min([top.lineno, *(d.lineno for d in getattr(top, "decorator_list", []))])
        return self.line_starts[line - 1]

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
        for n in self.nodes:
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

    def unhashable(self, node: ast.AST) -> bool:
        """The value is, or was made to handle, something that cannot be put in a set."""
        for _child, up in self.ancestors(node):
            if isinstance(up, ast.ExceptHandler) and up.type is not None and any(
                isinstance(n, ast.Name) and n.id == "TypeError" for n in ast.walk(up.type)
            ):
                return True  # the fallback for values that a set refused
        kinds = (ast.List, ast.ListComp, ast.Dict, ast.DictComp, ast.Set, ast.SetComp)
        ctors = {"list", "dict", "set", "sorted", "defaultdict", "Counter", "deque", "OrderedDict", "bytearray"}

        def mutable(value: ast.AST) -> bool:
            return isinstance(value, kinds) or (
                isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ctors)

        for n in ast.walk(node):
            if mutable(n):
                return True
            if isinstance(n, ast.Name) and any(
                isinstance(up := self.parent.get(b), (ast.Assign, ast.AnnAssign)) and up.value is not None
                and mutable(up.value) for b in self.names.get(n.id, []) if isinstance(b.ctx, ast.Store)
            ):
                return n is node or isinstance(node, ast.Tuple)
        return False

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
    for node in c.nodes:
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn))):
            continue
        right = node.comparators[0]
        if not isinstance(right, ast.Name) or right.id in {"self", "cls"} or not c.is_local(right.id):
            continue
        if c.unhashable(node.left):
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
        stmt = c.statement(loop)
        code = f"{new} = {value}"
        if not all(isinstance(v, ast.List) and all(isinstance(x, ast.Constant) for x in v.elts)
                   for v in c.bindings(name) or [None]):
            # Items such as lists or some objects cannot go in a set: keep the original list then.
            indent = c.indent(stmt)
            if indent is None:
                continue
            step = "\t" if "\t" in indent else "    "
            lines = ["try:", f"{step}{code}", "except TypeError:", f"{step}{new} = {name}"]
            code = f"{c.newline}{indent}".join(lines)
        insert = c.before(stmt, code)
        if insert is None:
            continue
        return _Edit(
            [insert, *((c.start(u), c.end(u), new) for u in uses)],
            f"look up in a set instead of scanning the list `{name}`",
            f"the values looked up in `{name}` are hashable, and equal items have equal hashes",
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
        if any(c.unhashable(x) for x in [*items, *(c.parent[u].left for u in lookups)]):
            continue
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
    for node in c.nodes:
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
    for loop in c.nodes:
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
    for parent in c.nodes:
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
    for p in [*a.posonlyargs, *a.args, *a.kwonlyargs]:
        if isinstance(p.annotation, ast.Name) and p.annotation.id in _SCALARS:
            continue
        for n in c.names.get(p.arg, []):
            up = c.parent[n]
            if isinstance(up, ast.Subscript) and n is up.value or isinstance(up, (ast.For, ast.comprehension)) or (
                isinstance(up, ast.Call) and isinstance(up.func, ast.Name) and up.func.id == "len"
            ):
                return None  # it may be a list, which cannot be remembered
    if any(isinstance(n, ast.Name) and n.id == f.name and not isinstance(n.ctx, ast.Load) for n in ast.walk(c.tree)):
        return None
    return _Edit(
        [(c.start(f), c.start(f), f"@functools.lru_cache(maxsize=65536, typed=True){c.newline}")],
        f"remember results of the recursive function `{f.name}`",
        f"the arguments of `{f.name}` are hashable; the cache may keep up to 65536 results in memory",
        module="functools",
    )


def _literal(node: ast.AST | None) -> bool:
    """A constant that can never change: a number, a text, None, or a tuple of those."""
    if isinstance(node, ast.UnaryOp):
        node = node.operand
    if isinstance(node, ast.Tuple):
        return all(map(_literal, node.elts))
    return isinstance(node, ast.Constant)


def _constant_items(node: ast.AST | None) -> int:
    """Number of items if the node writes out a list, set or dict of constants, else 0."""
    items = [*node.keys, *node.values] if isinstance(node, ast.Dict) else (
        node.elts if isinstance(node, (ast.List, ast.Set)) else [])
    if not all(map(_literal, items)):
        return 0
    return len(node.keys) if isinstance(node, ast.Dict) else len(items)


def _is_read(node: ast.Name, parent: dict[ast.AST, ast.AST]) -> bool:
    """This use of a constant list, set or dict cannot change it or hand it to other code."""
    up = parent.get(node)
    if isinstance(up, ast.Attribute):
        return isinstance(up.ctx, ast.Load) and up.attr in {"get", "items", "keys", "values", "index", "count"}
    if isinstance(up, ast.Compare):
        i = up.comparators.index(node) if node in up.comparators else -1
        return i >= 0 and isinstance(up.ops[i], (ast.In, ast.NotIn))
    if isinstance(up, ast.Call):
        return node in up.args and isinstance(up.func, ast.Name) and up.func.id in _SAFE_BUILTINS
    if isinstance(up, (ast.For, ast.comprehension)):
        return node is up.iter
    return isinstance(up, ast.Subscript) and node is up.value and isinstance(up.ctx, ast.Load)


def _constant_table(c: _Context) -> _Edit | None:
    """A list, set or dict of constants that is built again on every call."""
    for name in c.names:
        value = next((v for v in c.bindings(name) or [] if _constant_items(v) >= 4), None)
        if value is None:
            continue
        if not all(isinstance(n.ctx, ast.Store) or _is_read(n, c.parent) for n in c.names[name]):
            continue
        return _table_edit(c, value, name)
    for value in (n for s in c.func.body for n in ast.walk(s)):
        # {...}[key], without a name. The items of a list or set written like this are already built once by Python.
        if isinstance(value, ast.Dict) and _constant_items(value) >= 4:
            up = c.parent[value]
            if isinstance(up, ast.Subscript) and value is up.value and isinstance(up.ctx, ast.Load) or (
                isinstance(up, ast.Attribute) and up.attr == "get" and isinstance(c.parent[up], ast.Call)
            ) or isinstance(up, ast.Compare) and value in up.comparators and all(
                isinstance(o, (ast.In, ast.NotIn)) for o in up.ops
            ):
                return _table_edit(c, value, f"{c.func.name.strip('_')}_table")
    return None


def _table_edit(c: _Context, value: ast.expr, name: str) -> _Edit:
    at, nl = c.top_position(), c.newline
    new = c.fresh_name("_" + (name.strip("_").upper() or "TABLE"))
    return _Edit(
        [(at, at, f"{new} = {c.text(value)}{nl}{nl}{nl}"), (c.start(value), c.end(value), new)],
        f"build the constant `{name}` once instead of on every call",
    )


def _flatten(c: _Context) -> _Edit | None:
    """`sum(lists, [])` copies everything collected so far for each list it adds."""
    for node in c.nodes:
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sum"):
            continue
        start = node.args[1:] + [k.value for k in node.keywords if k.arg == "start"]
        if len(node.args) + len(node.keywords) != 2 or len(start) != 1:
            continue
        if not isinstance(start[0], ast.List) or start[0].elts or isinstance(node.args[0], ast.Starred):
            continue
        items = c.text(node.args[0])
        return _Edit(
            [(c.start(node), c.end(node), f"list(itertools.chain.from_iterable({items}))")],
            "join the lists in one pass instead of with `sum`",
            f"the items of `{items}` are ordinary lists",
            module="itertools",
        )
    return None


def _generator_edit(c: _Context, gen: ast.GeneratorExp, call: ast.Call, new: tuple[str, str]) -> list[tuple[int, int, str]]:
    """Swap the brackets of a generator. In `f(x for x in y)` they are the brackets of the call itself."""
    start, end = c.start(gen), c.end(gen)
    shared = end == c.end(call)
    left, right = ("(" + new[0], new[1] + ")") if shared else new
    return [(start, start + 1, left), (end - 1, end, right)]


def _plain_generator(c: _Context, node: ast.AST) -> bool:
    return isinstance(node, ast.GeneratorExp) and c.data[c.start(node):c.start(node) + 1] == b"(" and not any(
        isinstance(n, (ast.Await, ast.Yield, ast.YieldFrom)) or isinstance(n, ast.comprehension) and n.is_async
        for n in ast.walk(node))


def _generator_to_list(c: _Context) -> _Edit | None:
    """A function that reads every item gets them faster from a list than from a generator."""
    edits: list[tuple[int, int, str]] = []
    done: list[ast.AST] = []
    for call in c.nodes:
        if not (isinstance(call, ast.Call) and call.args and _plain_generator(c, call.args[0])):
            continue
        f, gen = call.func, call.args[0]
        if any(gen in ast.walk(d) or d in ast.walk(gen) for d in done):
            continue  # one inside the other: the next pass takes it
        if isinstance(f, ast.Name) and f.id in {"list", "set"} and len(call.args) == 1 and not call.keywords:
            inner = c.data[c.start(gen) + 1:c.end(gen) - 1].decode("utf-8")
            left, right = "[]" if f.id == "list" else "{}"
            edits.append((c.start(call), c.end(call), left + inner + right))
        elif isinstance(f, ast.Name) and f.id in {"sum", "min", "max", "tuple", "sorted", "frozenset"} or (
            isinstance(f, ast.Attribute) and (
                f.attr == "join" and isinstance(f.value, ast.Constant)
                or f.attr in {"prod", "fsum"} and isinstance(f.value, ast.Name) and f.value.id == "math")
        ):
            edits += _generator_edit(c, gen, call, ("[", "]"))
        else:
            continue
        done.append(gen)
    return _Edit(edits, SMALL_GAINS[0]) if edits else None


def _any_of_list(c: _Context) -> _Edit | None:
    """`any([...])` works out every item, even if the first one already gives the answer."""
    for call in c.nodes:
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in {"any", "all"}
                and len(call.args) == 1 and isinstance(call.args[0], ast.ListComp)):
            continue
        comp = call.args[0]
        if any(isinstance(n, (ast.Await, ast.NamedExpr, *_SCOPE)) or isinstance(n, ast.Call) and not (
            isinstance(n.func, ast.Name) and n.func.id in _PURE_BUILTINS | {"isinstance"}
            or isinstance(n.func, ast.Attribute) and n.func.attr in _PURE_METHODS
        ) for n in ast.walk(comp)):
            continue
        return _Edit(
            [(c.start(comp), c.start(comp) + 1, ""), (c.end(comp) - 1, c.end(comp), "")],
            f"let `{call.func.id}` stop at the first answer instead of building a list",
            "checking the remaining items has no effect of its own",
        )
    return None


def _return_any_to_loop(c: _Context) -> _Edit | None:
    """`return any(test(x) for x in items)`: the same loop, without a generator to start and resume."""
    for stmt in c.nodes:
        call = stmt.value if isinstance(stmt, ast.Return) else None
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in {"any", "all"}
                and len(call.args) == 1 and _plain_generator(c, call.args[0])):
            continue
        gen, indent = call.args[0], c.indent(stmt)
        own = set(ast.walk(gen))
        targets = {n.id for g in gen.generators for n in ast.walk(g.target) if isinstance(n, ast.Name)}
        if indent is None or indent.strip() or "#" in c.text(stmt) or targets & (c.params | c.declared):
            continue
        if any(n not in own for t in targets for n in c.names[t]):
            continue  # the name would now be shared with the rest of the function
        if any(isinstance(n, (ast.NamedExpr, *_SCOPE, *_COMP)) and n is not gen for n in own):
            continue
        if any(not isinstance(n, (ast.Name, ast.Tuple, ast.Store)) for g in gen.generators for n in ast.walk(g.target)):
            continue
        step = "\t" if "\t" in indent else "    "

        def one_line(node: ast.AST) -> str:
            text = c.text(node)
            return f"({text})" if "\n" in text else text

        lines, level = [], ""
        for g in gen.generators:
            lines.append(f"{level}for {one_line(g.target)} in {one_line(g.iter)}:")
            level += step
            for test in g.ifs:
                lines.append(f"{level}if {one_line(test)}:")
                level += step
        is_any = call.func.id == "any"
        test = one_line(gen.elt)
        if not is_any:
            simple = isinstance(gen.elt, (ast.Name, ast.Call, ast.Attribute, ast.Subscript))
            test = f"not {test}" if simple else f"not ({test})"
        lines += [f"{level}if {test}:", f"{level}{step}return {is_any}", f"return {not is_any}"]
        return _Edit([(c.start(stmt), c.end(stmt), f"{c.newline}{indent}".join(lines))], SMALL_GAINS[1])
    return None


def _whole_number(c: _Context, node: ast.AST, positive: bool = False) -> bool:
    """Certainly a whole number; with `positive`, also certainly not below zero."""
    if isinstance(node, ast.Constant):
        return type(node.value) is int and node.value >= 0
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {"len", "ord"} or node.func.id == "int" and not positive
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult, ast.Sub)):
        if positive and isinstance(node.op, ast.Sub):
            return False
        return _whole_number(c, node.left, positive) and _whole_number(c, node.right, positive)
    if not isinstance(node, ast.Name) or node.id in c.declared:
        return False
    if node.id in c.params:
        a = c.func.args
        note = next(p.annotation for p in [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))]
                    if p.arg == node.id)
        if positive or a.vararg and a.vararg.arg == node.id or not (isinstance(note, ast.Name) and note.id == "int"):
            return False
    stores = [n for n in c.names[node.id] if not isinstance(n.ctx, ast.Load)]
    if not stores and node.id not in c.params:
        return False
    for n in stores:
        up = c.parent[n]
        if not (isinstance(up, (ast.For, ast.comprehension)) and up.target is n and isinstance(up.iter, ast.Call)
                and isinstance(up.iter.func, ast.Name) and up.iter.func.id == "range" and up.iter.args):
            return False
        if positive and not (len(up.iter.args) == 1 or all(
            _whole_number(c, x, True) for x in [up.iter.args[0], *up.iter.args[2:]]
        )):
            return False
    return True


def _modular_power(c: _Context) -> _Edit | None:
    """`pow(a, b) % n` first works out a gigantic number; `pow(a, b, n)` keeps every step small."""
    for node in c.nodes:
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod)):
            continue
        left = node.left
        if isinstance(left, ast.BinOp) and isinstance(left.op, ast.Pow):
            base, exponent = left.left, left.right
        elif isinstance(left, ast.Call) and isinstance(left.func, ast.Name) and left.func.id == "pow" \
                and len(left.args) == 2 and not left.keywords and not isinstance(left.args[1], ast.Starred):
            base, exponent = left.args
        else:
            continue
        if not (_whole_number(c, base) and _whole_number(c, node.right) and _whole_number(c, exponent)):
            continue
        if isinstance(exponent, ast.Constant) and exponent.value < 3:
            continue
        sure = _whole_number(c, exponent, True)
        return _Edit(
            [(c.start(node), c.end(node), f"pow({c.text(base)}, {c.text(exponent)}, {c.text(node.right)})")],
            "use the three-argument `pow`, which never builds the huge power",
            "" if sure else f"`{c.text(exponent)}` is never negative",
        )
    return None


def _first_of_sorted(c: _Context) -> _Edit | None:
    """`sorted(items)[0]` sorts everything to get one item."""
    if c.has_try:
        return None  # an empty list raises another kind of error
    for node in c.nodes:
        if not (isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) and isinstance(node.value, ast.Call)):
            continue
        call = node.value
        if not (isinstance(call.func, ast.Name) and call.func.id == "sorted" and len(call.args) == 1):
            continue
        if isinstance(call.args[0], ast.Starred) or any(k.arg != "key" for k in call.keywords):
            continue
        last = isinstance(node.slice, ast.UnaryOp) and isinstance(node.slice.op, ast.USub) and isinstance(
            node.slice.operand, ast.Constant) and node.slice.operand.value == 1
        first = isinstance(node.slice, ast.Constant) and type(node.slice.value) is int and node.slice.value == 0
        if not first and not (last and not call.keywords):
            continue
        name = "min" if first else "max"
        return _Edit(
            [(c.start(call.func), c.end(call.func), name), (c.end(call), c.end(node), "")],
            f"find one item with `{name}` in one pass instead of sorting all of them",
            "the items have a clear order (no NaN), and equal items are interchangeable",
        )
    return None


def _keys_lookup(c: _Context) -> _Edit | None:
    """`x in list(d.keys())` copies and scans the keys; the dict finds one directly."""
    for node in c.nodes:
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn))):
            continue
        right = node.comparators[0]
        keys = right
        if isinstance(right, ast.Call) and isinstance(right.func, ast.Name) and right.func.id in {
            "list", "tuple", "set", "sorted"
        } and len(right.args) == 1 and not right.keywords:
            keys = right.args[0]
        if keys is right or c.unhashable(node.left):
            continue
        if not (isinstance(keys, ast.Call) and isinstance(keys.func, ast.Attribute) and keys.func.attr == "keys"
                and not keys.args and not keys.keywords and isinstance(keys.func.value, (ast.Name, ast.Attribute))):
            continue
        owner = c.text(keys.func.value)
        return _Edit(
            [(c.start(right), c.end(right), owner)],
            f"look up in the dict `{owner}` itself instead of in a list of its keys",
            f"`{owner}` is an ordinary dict, and the values looked up in it are hashable",
        )
    return None


def _list_growth(c: _Context) -> _Edit | None:
    """`out = out + [x]` in a loop copies the whole list for every item."""
    for name in c.names:
        if not c.is_local(name) or name in c.params:
            continue
        grows: list[ast.Assign] = []
        ok = True
        for n in c.names[name]:
            up = c.parent[n]
            if any(isinstance(p, _SCOPE) and p is not c.func for _child, p in c.ancestors(n)):
                ok = False
            elif isinstance(n.ctx, ast.Store):
                value = up.value if isinstance(up, ast.Assign) and up.targets == [n] else None
                if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add) and isinstance(
                    value.left, ast.Name) and value.left.id == name and isinstance(value.right, ast.List) \
                        and value.right.elts and c.loops(up):
                    grows.append(up)
                elif not isinstance(value, (ast.List, ast.ListComp)):
                    ok = False
            elif isinstance(up, ast.BinOp) and isinstance(c.parent[up], ast.Assign) and up.left is n:
                target = c.parent[up].targets
                ok = ok and len(target) == 1 and isinstance(target[0], ast.Name) and target[0].id == name
            elif isinstance(up, (ast.For, ast.comprehension)):
                ok = False  # it may be growing while it is read
            elif not (isinstance(up, ast.Return) or c.only_reads(n) or isinstance(up, (ast.If, ast.While)) and n is up.test):
                ok = False
            if not ok:
                break
        if not ok or not grows:
            continue
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in c.nodes):
            continue
        if any(isinstance(x, ast.Starred) or isinstance(n, ast.Name) and n.id == name
               for g in grows for x in g.value.right.elts for n in ast.walk(x)):
            continue
        edits = []
        for g in grows:
            items = g.value.right.elts
            text = f"{name}.append({c.text(items[0])})" if len(items) == 1 else f"{name}.extend({c.text(g.value.right)})"
            edits.append((c.start(g), c.end(g), text))
        return _Edit(edits, f"add to `{name}` in place instead of copying it on every pass")
    return None


# Functions of `re`, and the place of their flags argument.
_RE_ARGS = {"match": 2, "search": 2, "fullmatch": 2, "findall": 2, "finditer": 2, "split": 3, "sub": 4, "subn": 4}


def _regex_once(c: _Context) -> _Edit | None:
    """`re.match("...", text)` looks the pattern up in a cache on every call."""
    top = c.top_statement()
    if not any(isinstance(n, ast.Import) and n.lineno < top.lineno and any(a.name == "re" and a.asname in (None, "re")
               for a in n.names) for n in c.tree.body) or "re" in _parsed(c.data.decode("utf-8"))[2]:
        return None
    for node in c.nodes:
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _RE_ARGS
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "re" and node.args):
            continue
        if c.statement(node) is c.func:
            continue  # a default value or a decorator
        pattern, place = node.args[0], _RE_ARGS[node.func.attr]
        if not (isinstance(pattern, ast.Constant) and isinstance(pattern.value, (str, bytes))) or any(
            isinstance(a, ast.Starred) for a in node.args) or any(k.arg in (None, "pattern") for k in node.keywords):
            continue
        rest = [c.text(a) for a in node.args[1:place]]
        rest += [f"{k.arg}={c.text(k.value)}" for k in node.keywords if k.arg != "flags"]
        flags = node.args[place] if len(node.args) > place else next(
            (k.value for k in node.keywords if k.arg == "flags"), None)
        value = 0
        if flags is not None:
            parts = [n for n in ast.walk(flags) if not isinstance(n, (ast.BinOp, ast.BitOr, ast.Load, ast.Name))]
            if not all(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "re"
                       and isinstance(getattr(re, n.attr, None), re.RegexFlag) for n in parts) or any(
                isinstance(n, ast.Name) and n.id != "re" for n in ast.walk(flags)):
                continue
            for n in parts:
                value |= getattr(re, n.attr)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                re.compile(pattern.value, value)
        except (re.error, ValueError, OverflowError, RecursionError, Warning):
            continue
        if "#" in c.text(node) and "\n" in c.text(node):
            continue
        new = c.fresh_name(f"_{c.func.name.strip('_').upper() or 'TEXT'}_RE")
        compiled = c.text(pattern) + (f", {c.text(flags)}" if flags is not None else "")
        at, nl = c.top_position(), c.newline
        return _Edit(
            [(at, at, f"{new} = re.compile({compiled}){nl}{nl}{nl}"),
             (c.start(node), c.end(node), f"{new}.{node.func.attr}({', '.join(rest)})")],
            "prepare the regular expression once instead of looking it up on every call",
        )
    return None


_SCALARS = {"str", "int", "float", "bool", "bytes", "complex", "None"}
_TEXT_METHODS = {
    "lower", "upper", "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines", "replace", "startswith",
    "endswith", "isdigit", "isalpha", "isalnum", "isspace", "title", "casefold", "encode",
}
_SCALAR_METHODS = (_TEXT_METHODS - {"split", "rsplit", "splitlines"}) | {"join", "format", "find", "count", "index"}
_MATCH_METHODS = {"group", "groups", "start", "end", "span"}
_SCALAR_BUILTINS = {"abs", "bool", "chr", "float", "int", "len", "ord", "round", "str"}
_PURE_BUILTINS = _SAFE_BUILTINS - {"print", "repr", "type", "isinstance"}


class _Module:
    """What a file's own functions and constants allow, for deciding whether a function is pure."""

    def __init__(self, tree: ast.Module):
        self.parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        uses: dict[str, list[ast.Name]] = {}
        bound: dict[str, int] = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Name):
                uses.setdefault(n.id, []).append(n)
                bound[n.id] = bound.get(n.id, 0) + (not isinstance(n.ctx, ast.Load))
            elif isinstance(n, (*_FUNC, ast.ClassDef)):
                bound[n.name] = bound.get(n.name, 0) + 1
            elif isinstance(n, ast.arg):
                bound[n.arg] = bound.get(n.arg, 0) + 1
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    name = a.asname or a.name.split(".")[0]
                    bound[name] = bound.get(name, 0) + 1
        self.functions = {
            n.name: n for n in tree.body if isinstance(n, ast.FunctionDef) and bound[n.name] == 1}
        self.constants: dict[str, ast.expr] = {}
        self.patterns: set[str] = set()  # names of prepared regular expressions
        if bound.get("re") == 1 and any(
            isinstance(n, ast.Import) and any(a.name == "re" and a.asname in (None, "re") for a in n.names)
            for n in tree.body
        ):
            self.patterns.add("re")
        for n in tree.body:
            target = n.targets[0] if isinstance(n, ast.Assign) and len(n.targets) == 1 else (
                n.target if isinstance(n, ast.AnnAssign) else None)
            if not isinstance(target, ast.Name) or bound[target.id] != 1:
                continue
            if "re" in self.patterns and isinstance(n.value, ast.Call) and ast.unparse(n.value.func) == "re.compile":
                self.patterns.add(target.id)
            if _literal(n.value) or _constant_items(n.value) and all(
                u is target or _is_read(u, self.parent) for u in uses[target.id]
            ):
                self.constants[target.id] = n.value

    def regex_call(self, n: ast.AST | None) -> str:
        """The method if this call searches text with a regular expression, else ''."""
        f = n.func if isinstance(n, ast.Call) else None
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in self.patterns \
                and f.attr in _RE_ARGS:
            return f.attr
        return ""

    def searched(self, name: str, f: ast.FunctionDef) -> bool:
        """The parameter is searched with a regular expression, so it is a text."""
        for n in ast.walk(f):
            method = self.regex_call(n)
            if method:
                at = (method in {"sub", "subn"}) + (n.func.value.id == "re")
                if len(n.args) > at and isinstance(n.args[at], ast.Name) and n.args[at].id == name:
                    return True
        return False

    def inputs(self, f: ast.FunctionDef) -> list[ast.arg] | None:
        """The parameters if each one is certainly a simple value, else None."""
        a = f.args
        params = [*a.posonlyargs, *a.args, *a.kwonlyargs]
        if not params or a.vararg or a.kwarg:
            return None
        plain = a.posonlyargs + a.args
        defaults = dict(zip(reversed(plain), reversed(a.defaults)))
        defaults |= {p: d for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None}
        for p in params:
            if p in defaults and not _literal(defaults[p]):
                return None
            if p.annotation is not None:
                named = [n for n in ast.walk(p.annotation) if not isinstance(n, (ast.BinOp, ast.BitOr, ast.Load))]
                if all(isinstance(n, ast.Name) and n.id in _SCALARS or isinstance(n, ast.Constant) and n.value is None
                       for n in named):
                    continue
                return None
            if isinstance(defaults.get(p), ast.Constant) and defaults[p].value is not None:
                continue
            if not any(isinstance(n, ast.Attribute) and n.attr in _TEXT_METHODS and isinstance(n.value, ast.Name)
                       and n.value.id == p.arg for n in ast.walk(f)) and not self.is_number(p.arg, f) and not self.searched(p.arg, f):
                return None
        return params

    def is_number(self, name: str, f: ast.FunctionDef) -> bool:
        """The function would fail if this parameter were a list, a set, a dict or an array."""
        stored: dict[str, list[ast.AST]] = {}
        for n in ast.walk(f):
            if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
                stored.setdefault(n.id, []).append(self.parent[n])

        def number(e: ast.AST) -> bool:
            if isinstance(e, ast.UnaryOp):
                e = e.operand
            if isinstance(e, ast.Constant):
                return type(e.value) in (int, float)
            if isinstance(e, ast.Call):
                return isinstance(e.func, ast.Name) and e.func.id in {"float", "int", "len", "ord"}
            return isinstance(e, ast.Name) and e.id != name and e.id in stored and all(
                isinstance(up, (ast.Assign, ast.AugAssign)) and (
                    isinstance(up.value, ast.Constant) and type(up.value.value) in (int, float))
                for up in stored[e.id])

        def is_it(e: ast.AST) -> bool:
            return isinstance(e, ast.Name) and e.id == name

        # Lists, sets and dicts cannot do these.
        single = False
        for n in ast.walk(f):
            if isinstance(n, ast.BinOp):
                other = n.right if is_it(n.left) else n.left if is_it(n.right) else None
                single |= other is not None and (
                    isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Pow))
                    or isinstance(n.op, (ast.Add, ast.Sub)) and number(other))
            elif isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(
                n.ops[0], (ast.Lt, ast.LtE, ast.Gt, ast.GtE)
            ):
                pair = [n.left, n.comparators[0]]
                single |= any(map(is_it, pair)) and any(number(e) or isinstance(e, ast.Call) and isinstance(
                    e.func, ast.Name) and e.func.id == "abs" for e in pair)
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "range":
                if any(map(is_it, n.args)):
                    return True

        def reaches(e: ast.AST, names: set[str]) -> bool:
            if isinstance(e, ast.Name):
                return e.id in names
            if isinstance(e, ast.BinOp):
                return reaches(e.left, names) or reaches(e.right, names)
            if isinstance(e, ast.UnaryOp):
                return reaches(e.operand, names)
            return isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "abs" and any(
                reaches(a, names) for a in e.args)

        # An array gives an array, which cannot be the answer to an `if` or `while`.
        names = {name}
        for _ in range(len(stored) + 1):
            names |= {v for v, ups in stored.items() if any(
                isinstance(up, (ast.Assign, ast.AugAssign)) and reaches(up.value, names) for up in ups)}
        return single and any(
            isinstance(n, (ast.If, ast.While)) and isinstance(n.test, ast.Compare)
            and not isinstance(n.test.ops[0], (ast.In, ast.NotIn, ast.Is, ast.IsNot))
            and (reaches(n.test.left, names) or any(reaches(x, names) for x in n.test.comparators))
            for n in ast.walk(f))

    def is_pure(self, f: ast.FunctionDef, seen: frozenset[str] = frozenset()) -> bool:
        """Its result depends only on its arguments, and running it changes nothing else."""
        if f.name in seen:
            return True
        seen |= {f.name}
        a = f.args
        if f.decorator_list or a.vararg or a.kwarg:
            return False
        params = {p.arg for p in [*a.posonlyargs, *a.args, *a.kwonlyargs]}
        local = params | {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        own = {  # lists and so on that are made here
            n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
        } - params
        for n in ast.walk(f):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id in own:
                up = self.parent[n]
                if not (isinstance(up, ast.Assign) and up.targets == [n] and isinstance(
                    up.value, (ast.List, ast.Dict, ast.Set, *_COMP)) and not isinstance(up.value, ast.GeneratorExp)):
                    own.discard(n.id)
        ignore = {n for part in [f.returns, *(p.annotation for p in [*a.posonlyargs, *a.args, *a.kwonlyargs])]
                  if part for n in ast.walk(part)}
        ignore |= {n for d in [*a.defaults, *a.kw_defaults] if d for n in ast.walk(d)}
        for n in ast.walk(f):
            if n in ignore or n is f:
                continue
            if isinstance(n, (ast.Yield, ast.YieldFrom, ast.Await, ast.Global, ast.Nonlocal, ast.Import,
                              ast.ImportFrom, ast.With, ast.Delete, ast.Starred, *_SCOPE)):
                return False
            if isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load):
                if not (isinstance(n.value, ast.Name) and n.value.id in own):
                    return False
            if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id in params:
                if not isinstance(n.value, ast.Constant):
                    return False
            if isinstance(n, ast.Attribute):
                changes = {"append", "add", "extend", "update"}
                if isinstance(n.ctx, ast.Load) and isinstance(up := self.parent[n], ast.Call) and up.func is n and (
                    n.attr in _MATCH_METHODS or self.regex_call(up)
                ):
                    continue
                if not isinstance(n.ctx, ast.Load) or n.attr not in _PURE_METHODS and not (
                    n.attr in changes and isinstance(n.value, ast.Name) and n.value.id in own
                ):
                    return False
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in local:
                if n.id in self.constants or n.id in _PURE_BUILTINS:
                    continue
                up = self.parent[n]
                if isinstance(up, ast.Attribute) and self.regex_call(self.parent[up]):
                    continue
                if n.id.endswith(("Error", "Exception")) and isinstance(up, (ast.Raise, ast.Call, ast.ExceptHandler)):
                    continue
                if not (isinstance(up, ast.Call) and up.func is n and n.id in self.functions
                        and self.is_pure(self.functions[n.id], seen)):
                    return False
        return True

    def returns_scalar(self, f: ast.FunctionDef, seen: frozenset[str] = frozenset()) -> bool:
        """Every result is a number, a text or a tuple of those, so callers can share it."""
        if f.name in seen:
            return True
        seen |= {f.name}
        a = f.args
        params = {p.arg for p in [*a.posonlyargs, *a.args, *a.kwonlyargs]}
        busy: set[str] = set()

        def scalar(e: ast.AST | None) -> bool:
            if e is None or _literal(e) or isinstance(e, (ast.JoinedStr, ast.Compare)):
                return True
            if isinstance(e, ast.UnaryOp):
                return isinstance(e.op, ast.Not) or scalar(e.operand)
            if isinstance(e, (ast.BoolOp, ast.Tuple)):
                return all(map(scalar, e.values if isinstance(e, ast.BoolOp) else e.elts))
            if isinstance(e, ast.IfExp):
                return scalar(e.body) and scalar(e.orelse)
            if isinstance(e, ast.BinOp):
                return scalar(e.left) and scalar(e.right)
            if isinstance(e, ast.Subscript):
                if isinstance(e.value, ast.Name) and e.value.id in self.constants and e.value.id not in stored:
                    return not isinstance(e.slice, ast.Slice)
                return scalar(e.value)
            if isinstance(e, ast.Call):
                if isinstance(e.func, ast.Attribute):
                    return e.func.attr in _SCALAR_METHODS | _MATCH_METHODS or self.regex_call(e) in {
                        "match", "search", "fullmatch", "sub"}
                if not isinstance(e.func, ast.Name) or e.func.id in stored:
                    return False
                called = self.functions.get(e.func.id)
                return e.func.id in _SCALAR_BUILTINS or called is not None and self.returns_scalar(called, seen)
            if isinstance(e, ast.Name):
                if e.id not in stored:
                    return e.id in params or _literal(self.constants.get(e.id))
                if e.id in busy:
                    return True
                busy.add(e.id)
                for n in stored[e.id]:
                    up = self.parent[n]
                    if isinstance(up, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.NamedExpr)) and n in ast.iter_child_nodes(up):
                        if not scalar(up.value):
                            return False
                    elif isinstance(up, ast.Tuple) and isinstance(assign := self.parent[up], ast.Assign):
                        # a, b = text.split(...)
                        call = assign.value
                        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                                and call.func.attr in {"split", "rsplit", "splitlines", "partition"}):
                            return False
                    elif not (isinstance(up, ast.For) and n is up.target and scalar(up.iter)):
                        return False
                return True
            return False

        stored: dict[str, list[ast.Name]] = {}
        for n in ast.walk(f):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                stored.setdefault(n.id, []).append(n)
        return all(scalar(n.value) for n in ast.walk(f) if isinstance(n, ast.Return))


def _cache_pure(c: _Context) -> _Edit | None:
    """Remember the results of a function that only works out a value from simple arguments."""
    f = c.func
    if f not in c.tree.body or not isinstance(f, ast.FunctionDef) or f.decorator_list:
        return None
    if not any(isinstance(n, (ast.For, ast.While, *_COMP, ast.Call)) for s in f.body for n in ast.walk(s)):
        return None
    module = _module(c.data.decode("utf-8"))
    if module.functions.get(f.name) is None or f.name.endswith(("Error", "Exception")):
        return None
    f = module.functions[f.name]
    if module.inputs(f) is None or not module.is_pure(f) or not module.returns_scalar(f):
        return None
    return _Edit(
        [(c.start(f), c.start(f), f"@functools.lru_cache(maxsize=1024, typed=True){c.newline}")],
        f"remember results of `{f.name}`, which depend only on its arguments",
        f"`{f.name}` is called with the same arguments again in real use, as it is in the tests; "
        "the cache keeps up to 1024 results in memory",
        module="functools",
    )


# ---- driver ------------------------------------------------------------------------

_Rule = Callable[[_Context], "_Edit | None"]

RULES: dict[ApproachTag, tuple[_Rule, ...]] = {
    "data_structure": (_list_lookup_to_set, _seen_list_to_set, _queue_to_deque, _keys_lookup, _list_growth),
    "lazy_eval": (_hoist_invariant_call, _constant_table, _regex_once),
    "algo_replace": (_index_loop_to_iteration, _flatten, _modular_power, _first_of_sorted),
    "avoid_allocation": (
        _append_loop_to_comprehension, _any_of_list, _return_any_to_loop, _generator_to_list),
    "cache": (_cache_recursion, _cache_pure),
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


@lru_cache(maxsize=8)
def _lines(source: str) -> tuple[bytes, list[int]]:
    """The file as bytes, and where each line starts."""
    data = source.encode("utf-8")
    return data, [0] + [m.end() for m in re.finditer(rb"\n", data)]


@lru_cache(maxsize=8)
def _module(source: str) -> _Module:
    return _Module(_parsed(source)[0])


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
    directly = at < len(lines) and lines[at].startswith(("def ", "async def ", "class ", "@"))
    lines.insert(at, f"import {module}{nl}" + 2 * nl * directly)
    return "".join(lines)


def apply_strategies(source: str, qualname: str, strategies: list[ApproachTag]) -> TransformResult | None:
    """Apply every rule of the given strategies to one function; None if nothing fits."""
    if source.startswith("\ufeff") or re.search(r"\r(?!\n)", source):
        return None
    notes: list[str] = []
    assumptions: list[str] = []
    ctx: _Context | None = None  # kept until a rule changes the source
    for strategy in strategies:
        for rule in RULES.get(strategy, ()):
            for _ in range(10):
                if ctx is None:
                    try:
                        ctx = _Context(source, qualname)
                    except (SyntaxError, LookupError, ValueError):
                        return None
                    bound = _parsed(source)[2]
                    if "*" in bound or bound & (_SAFE_BUILTINS | {"collections", "functools", "itertools"}):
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
                source, ctx = updated, None
                notes.append(edit.note)
                if edit.assumption and edit.assumption not in assumptions:
                    assumptions.append(edit.assumption)
    return TransformResult(source, notes, assumptions) if notes else None
