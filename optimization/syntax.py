"""Parse JavaScript, TypeScript, Java and C# files, and add measuring code to them."""
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterator

from optimization.code_intelligence import SECURITY_NAME, file_id, symbol_id
from optimization.models import CodeMapGraph, CodeMapSymbol
from optimization.patch_apply import is_protected_path

LANGUAGES = {
    ".js": "js", ".cjs": "js", ".mjs": "js", ".jsx": "js",
    ".ts": "ts", ".mts": "ts", ".cts": "ts", ".tsx": "tsx", ".java": "java", ".cs": "cs",
}
ECOSYSTEM_LANGUAGES = {"node": {"js", "ts", "tsx"}, "java": {"java"}, "dotnet": {"cs"}}

_FUNCTIONS = {
    "function_declaration", "method_definition", "arrow_function", "function_expression",
    "method_declaration", "local_function_statement",
}
# Any node that starts a new function body, including those that are never measured.
FUNCTION_SCOPES = _FUNCTIONS | {
    "generator_function_declaration", "generator_function", "lambda_expression", "anonymous_method_expression",
    "constructor_declaration", "class_body", "declaration_list", "accessor_declaration",
}
_CLASSES = {
    "class_declaration", "class", "abstract_class_declaration", "interface_declaration", "enum_declaration",
    "record_declaration", "struct_declaration",
}
_GENERATED = re.compile(r"\.min\.js$|\.d\.[cm]?ts$|\.g\.cs$|\.Designer\.cs$|\.config\.[cm]?[jt]s$|(^|/)\.[^/]+\.[cm]?js$")
_SKIP_DIRS = {
    ".git", "node_modules", "target", "bin", "obj", "dist", "build", "out", "coverage", "vendor", "third_party",
    ".gradle", ".next",
}


@lru_cache(maxsize=None)
def _parser(language: str):
    import tree_sitter
    if language == "js":
        import tree_sitter_javascript as grammar
        pointer = grammar.language()
    elif language in {"ts", "tsx"}:
        import tree_sitter_typescript as grammar
        pointer = grammar.language_tsx() if language == "tsx" else grammar.language_typescript()
    elif language == "java":
        import tree_sitter_java as grammar
        pointer = grammar.language()
    else:
        import tree_sitter_c_sharp as grammar
        pointer = grammar.language()
    return tree_sitter.Parser(tree_sitter.Language(pointer))


def walk(node) -> Iterator:
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


@dataclass
class Function:
    qualname: str
    node: object
    body: object
    line: int
    measurable: bool

    @property
    def is_block(self) -> bool:
        return self.body.type in {"statement_block", "block"}


def _own_nodes(node) -> Iterator:
    """Nodes of a function that are not inside another function."""
    stack = list(node.children)
    while stack:
        n = stack.pop()
        yield n
        if n.type not in FUNCTION_SCOPES:
            stack.extend(n.children)


class SourceFile:
    def __init__(self, rel: str, text: str):
        self.rel = rel
        self.language = LANGUAGES[Path(rel).suffix.lower()]
        self.data = text.encode("utf-8")
        self.tree = _parser(self.language).parse(self.data)
        self.valid = not self.tree.root_node.has_error
        self.functions: dict[str, Function] = {}
        if self.valid:
            self._collect(self.tree.root_node, "", Counter())

    def text(self, node) -> str:
        return self.data[node.start_byte:node.end_byte].decode("utf-8")

    def _name(self, node) -> str | None:
        own = node.child_by_field_name("name")
        if own is not None:
            return self.text(own)
        up = node.parent
        if up is None:
            return None
        if up.type in {"variable_declarator", "public_field_definition", "field_definition"}:
            target = up.child_by_field_name("name") or up.child_by_field_name("property")
        elif up.type == "pair":
            target = up.child_by_field_name("key")
        elif up.type == "assignment_expression":
            target = up.child_by_field_name("left")
            if target is not None and target.type == "member_expression":
                target = target.child_by_field_name("property")
        else:
            return None
        if target is None or target.type not in {"identifier", "property_identifier", "private_property_identifier"}:
            return None
        return self.text(target)

    def _collect(self, node, prefix: str, seen: Counter) -> None:
        for child in node.children:
            inner = prefix
            if child.type in _CLASSES:
                name = child.child_by_field_name("name")
                inner = f"{prefix}{self.text(name) if name else 'class'}."
            elif child.type in _FUNCTIONS:
                name, body = self._name(child), child.child_by_field_name("body")
                if name and body is not None:
                    qualname = prefix + name
                    seen[qualname] += 1
                    if seen[qualname] > 1:  # overloads and redefinitions
                        qualname += f"#{seen[qualname]}"
                    self.functions[qualname] = Function(
                        qualname, child, body, child.start_point[0] + 1, self._measurable(child))
                    inner = f"{qualname}."
            self._collect(child, inner, seen)

    def _measurable(self, node) -> bool:
        """Async functions and generators pause, so the time inside them means nothing."""
        for c in node.children:
            if c.type in {"async", "*"}:
                return False
            if c.type in {"modifier", "modifiers"} and "async" in self.text(c).split():
                return False
        return not any(n.type in {"yield_statement", "yield_expression"} for n in _own_nodes(node))

    # ---- instrumentation -----------------------------------------------------------

    def instrument(self, ids: dict[str, int], *, record: bool = False) -> str:
        """Source with timers around the given functions, optionally recording results."""
        edits: list[tuple[int, int, int, bytes]] = []  # start, order at one position, end, text
        for qualname, number in ids.items():
            f = self.functions[qualname]
            opened, closed = self._wrap(f, number, record)
            start, end = f.body.start_byte, f.body.end_byte
            if f.is_block:
                start, end = start + 1, end - 1
                if self.language in {"js", "ts", "tsx"}:
                    for s in f.body.named_children:  # keep 'use strict' first
                        if s.type != "expression_statement" or s.named_children[0].type != "string":
                            break
                        start = s.end_byte
            if f.body.type == "arrow_expression_clause":  # C#: `=> value;` becomes a block
                arrow = f.body.children[0]
                edits.append((arrow.start_byte, 0, arrow.end_byte, opened.encode()))
                semicolon = self.data[end:end + 1] == b";"
                edits.append((end, 1, end + semicolon, closed.encode()))
            else:
                edits.append((start, 0, start, opened.encode()))
                edits.append((end, 1, end, closed.encode()))
            if record:
                edits += self._record_returns(f, number)
        data = self.data
        for start, _order, end, text in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
            data = data[:start] + text + data[end:]
        return data.decode("utf-8")

    def _wrap(self, f: Function, number: int, record: bool) -> tuple[str, str]:
        after = "".join(self._recorder(number, p) for p in self._recordable_params(f)) if record else ""
        if self.language == "java":
            return (f"long optT{number}=optprobe.OptProbe.enter({number});try{{",
                    f"}}finally{{{after}optprobe.OptProbe.exit({number},optT{number});}}")
        if self.language == "cs":
            opened = f"long optT{number}=global::OptProbeNs.OptProbe.Enter({number});try{{"
            closed = f"}}finally{{{after}global::OptProbeNs.OptProbe.Exit({number},optT{number});}}"
            if not f.is_block:
                kind = self._return_type(f)
                if kind == "void":
                    return "{" + opened, ";" + closed + "}"
                if record:
                    return "{" + opened + f"return global::OptProbeNs.OptProbe.Rec<{kind}>({number},", ");" + closed + "}"
                return "{" + opened + "return ", ";" + closed + "}"
            return opened, closed
        probe = self._js_probe
        opened = f"const optT{number}={probe}.e({number});try{{"
        closed = f"}}finally{{{after}{probe}.x({number},optT{number});}}"
        if not f.is_block:
            value = f"{probe}.r({number},(", "))"
            return "{" + opened + "return " + (value[0] if record else "("), (value[1] if record else ")") + ";" + closed + "}"
        return opened, closed

    @property
    def _js_probe(self) -> str:
        # Tests may run the code in a bare context that has no `process`; it must still work there.
        if self.language == "js":
            return "(globalThis.process&&globalThis.process.__opt||{e:()=>0,x:()=>0,r:(i,v)=>v})"
        return ("((globalThis as any).process&&(globalThis as any).process.__opt"
                "||{e:()=>0,x:()=>0,r:(i:any,v:any)=>v})")

    def _recorder(self, number: int, name: str) -> str:
        if self.language == "java":
            return f"optprobe.OptProbe.rec({number},(Object)({name}));"
        if self.language == "cs":
            return f"global::OptProbeNs.OptProbe.Rec<object>({number},{name});"
        return f"{self._js_probe}.r({number},{name});"

    def _recordable_params(self, f: Function) -> list[str]:
        """Parameters whose final contents can be compared, to catch in-place changes."""
        single = f.node.child_by_field_name("parameter")
        if single is not None:
            return [self.text(single)]
        params = f.node.child_by_field_name("parameters")
        out = []
        for p in params.named_children if params is not None else []:
            if p.type == "identifier":
                out.append(self.text(p))
            elif p.type in {"required_parameter", "optional_parameter"}:
                name = p.child_by_field_name("pattern")
                if name is not None and name.type == "identifier":
                    out.append(self.text(name))
            elif p.type == "assignment_pattern" and p.children[0].type == "identifier":
                out.append(self.text(p.children[0]))
            elif p.type in {"formal_parameter", "parameter"}:
                name, kind = p.child_by_field_name("name"), p.child_by_field_name("type")
                if name is None or kind is None or re.search(r"\b(ref|out|in|Span|ReadOnlySpan|\*)\b", self.text(p)):
                    continue
                out.append(self.text(name))
        return out

    def _return_type(self, f: Function) -> str:
        node = f.node.child_by_field_name("returns") or f.node.child_by_field_name("type")
        return self.text(node) if node is not None else "void"

    def _record_returns(self, f: Function, number: int) -> list[tuple[int, int, int, bytes]]:
        if not f.is_block:
            return []
        kind = self._return_type(f)
        boxed = {"int": "Integer", "char": "Character"}.get(kind, kind.capitalize())
        primitive = kind in {"int", "long", "short", "byte", "char", "float", "double", "boolean"}
        out = []
        for n in _own_nodes(f.body):
            if n.type != "return_statement" or not n.named_children:
                continue
            value = next((c for c in n.named_children if c.type != "comment"), None)
            if value is None:
                continue
            if self.language == "java":
                opened = f"optprobe.OptProbe.<{boxed if primitive else kind}>rec({number},"
                opened += f"({kind})(" if primitive else "("
            elif self.language == "cs":
                if value.type == "ref_expression":
                    continue
                opened = f"global::OptProbeNs.OptProbe.Rec<{kind}>({number},("
            else:
                opened = f"{self._js_probe}.r({number},("
            out.append((value.start_byte, 0, value.start_byte, opened.encode()))
            out.append((value.end_byte, 1, value.end_byte, b"))"))
        return out


def replace_function(rel: str, source: str, qualname: str, new_code: str) -> str | None:
    """Swap one function's text; None unless its header is unchanged and the file still parses."""
    file = SourceFile(rel, source)
    f = file.functions.get(qualname)
    new_code = new_code.strip()
    if f is None or "{" not in new_code:
        return None
    header = re.sub(r"\s+", "", file.data[f.node.start_byte:f.body.start_byte].decode("utf-8"))
    if not re.sub(r"\s+", "", new_code).startswith(header):
        return None
    updated = (file.data[:f.node.start_byte] + new_code.encode("utf-8") + file.data[f.node.end_byte:]).decode("utf-8")
    result = SourceFile(rel, updated)
    if not result.valid or list(result.functions)[: list(file.functions).index(qualname) + 1] != list(
            file.functions)[: list(file.functions).index(qualname) + 1]:
        return None
    return updated


def source_files(root: Path, ecosystem: str) -> Iterator[tuple[str, SourceFile]]:
    """The project's own source files that can be parsed."""
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for name in sorted(names):
            path = Path(folder, name)
            language = LANGUAGES.get(path.suffix.lower())
            rel = path.relative_to(root).as_posix()
            if language not in ECOSYSTEM_LANGUAGES[ecosystem] or is_protected_path(rel) or _GENERATED.search(rel):
                continue
            if path.stat().st_size > 500_000:
                continue
            try:
                file = SourceFile(rel, path.read_bytes().decode("utf-8"))
            except UnicodeDecodeError:
                continue
            if file.valid:
                yield rel, file


def analyze_sources(root: Path, ecosystem: str) -> tuple[CodeMapGraph, dict[tuple[str, int, str], str]]:
    """Code map, plus (file, line, qualified name) -> symbol id for matching measurements."""
    graph, lines = CodeMapGraph(), {}
    for rel, file in source_files(root, ecosystem):
        fid = file_id(rel)
        graph.files[fid] = rel
        for q, f in file.functions.items():
            sid = symbol_id(rel, q)
            branches = sum(n.type.startswith(("if_", "for_", "while_", "foreach_", "enhanced_for", "switch_", "catch"))
                           for n in walk(f.node) if n.is_named)
            graph.symbols[sid] = CodeMapSymbol(
                symbol_id=sid, file_id=fid, cyclomatic_complexity=1.0 + branches,
                security_risk=0.8 if SECURITY_NAME.search(f"{rel}:{q}") else 0.0)
            lines[(rel, f.line, q)] = sid
    return graph, lines
