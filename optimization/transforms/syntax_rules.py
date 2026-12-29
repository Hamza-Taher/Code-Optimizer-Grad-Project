"""Rule-based optimizations for JavaScript, TypeScript, Java and C#.

The same principle as the Python rules: edit only the text that must change, give up when the
change cannot be shown to be safe, and report what is assumed.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Callable, Iterator, NamedTuple

from optimization.models import ApproachTag
from optimization.syntax import FUNCTION_SCOPES, SourceFile, walk
from optimization.transforms.python_transforms import TransformResult

_JS = {"js", "ts", "tsx"}
_BLOCKS = {"statement_block", "block", "program"}
_LOOPS = {"for_statement", "for_in_statement", "while_statement", "do_statement", "enhanced_for_statement",
          "foreach_statement"}
_CALLBACKS = {"arrow_function", "function_expression", "lambda_expression"}
_PAUSES = {"await_expression", "yield_expression", "yield_statement"}

# Methods that call their function argument once per item, before they return.
_JS_EACH = {"filter", "map", "some", "every", "find", "findIndex", "forEach", "flatMap", "reduce"}
_LAZY_EACH = {  # streams and LINQ: they run when the end of the call chain asks for items
    "java": {"filter", "map", "mapToInt", "mapToLong", "mapToDouble", "mapToObj", "flatMap", "anyMatch", "allMatch",
             "noneMatch"},
    "cs": {"Where", "Select", "SelectMany", "Any", "All", "Count", "First", "FirstOrDefault", "Last",
           "LastOrDefault", "Single", "SingleOrDefault", "Sum", "Max", "Min"},
}
_CHAIN_END = {
    "java": {"collect", "toList", "count", "sum", "anyMatch", "allMatch", "noneMatch", "forEach", "findFirst",
             "findAny", "reduce", "toArray", "max", "min", "average"},
    "cs": {"ToList", "ToArray", "ToHashSet", "ToDictionary", "Count", "Any", "All", "Sum", "First", "FirstOrDefault",
           "Last", "LastOrDefault", "Single", "SingleOrDefault", "Max", "Min", "Average", "Aggregate"},
}
_PURE = re.compile(
    r"^(get|is|has|equals|hashCode|compare|compareTo|length|size|contains|containsKey|containsValue|charAt|"
    r"substring|trim|strip|toLowerCase|toUpperCase|toString|println|print|format|valueOf|parseInt|parseDouble|"
    r"parseFloat|abs|min|max|pow|sqrt|floor|ceil|round|split|join|startsWith|endsWith|indexOf|lastIndexOf|includes|"
    r"replace|replaceAll|slice|concat|keys|values|entries|entrySet|keySet|filter|map|some|every|find|findIndex|"
    r"forEach|flatMap|reduce|stream|collect|toList|toSet|anyMatch|allMatch|noneMatch|mapToInt|mapToObj|sum|count|"
    r"distinct|sorted|limit|skip|isEmpty|test|localeCompare|charCodeAt|codePointAt|padStart|padEnd|"
    r"Equals|GetHashCode|ToString|Contains|ContainsKey|TryGetValue|Substring|Trim|ToLower|ToUpper|"
    r"ToLowerInvariant|ToUpperInvariant|Split|Join|StartsWith|EndsWith|IndexOf|Replace|WriteLine|Where|Select|"
    r"SelectMany|ToList|ToArray|ToHashSet|ToDictionary|Any|All|Count|Sum|First|FirstOrDefault|Max|Min|Average|"
    r"Abs|Pow|Sqrt|Floor|Round|Format|Parse|TryParse|IsNullOrEmpty|IsNullOrWhiteSpace|"
    r"(get|is|has)[A-Z]\w*|Get[A-Z]\w*|Is[A-Z]\w*|String|Number|Boolean)$"
)
_ADD = {"js": "push", "ts": "push", "tsx": "push", "java": "add", "cs": "Add"}
_LOOKUP = {"js": {"includes", "indexOf"}, "ts": {"includes", "indexOf"}, "tsx": {"includes", "indexOf"},
           "java": {"contains"}, "cs": {"Contains"}}
_HASHABLE = "the items of `{0}` have matching equality and hash codes, and do not change while they are in the list"


class Call(NamedTuple):
    method: str
    args: list
    node: object


class Use(NamedTuple):
    kind: str  # lookup, add, read, return, other
    node: object
    call: Call | None


class Edit(NamedTuple):
    edits: list[tuple[int, int, str]]
    note: str
    assumption: str = ""


class Context:
    """One function and what the rules need to know about its variables."""

    def __init__(self, file: SourceFile, qualname: str):
        self.file = file
        self.lang = file.language
        self.js = self.lang in _JS
        self.f = file.functions[qualname]
        self.func = self.f.node
        self.words = set(re.findall(r"\w+", file.data.decode("utf-8")))
        self.newline = "\r\n" if b"\r\n" in file.data else "\n"
        self.nodes = list(walk(self.func))
        self.by_name: dict[str, list] = {}
        for n in self.nodes:
            if n.type in {"identifier", "shorthand_property_identifier", "shorthand_property_identifier_pattern"}:
                if not self._is_member_name(n):
                    self.by_name.setdefault(self.text(n), []).append(n)

    text = property(lambda self: self.file.text)

    @staticmethod
    def _is_member_name(n) -> bool:
        """`size` in `list.size()` is not a variable."""
        up = n.parent
        fields = {"method_invocation": "name", "field_access": "field", "member_access_expression": "name"}
        field = fields.get(up.type)
        if field is None:
            return False
        target = up.child_by_field_name(field)
        return target is not None and target.id == n.id

    def fresh(self, base: str) -> str:
        name, i = base, 2
        while name in self.words:
            name, i = f"{base}{i}", i + 1
        return name

    def ancestors(self, node) -> Iterator[tuple[object, object]]:
        while node.id != self.func.id:
            yield node, node.parent
            node = node.parent

    # ---- variables -----------------------------------------------------------------

    def _binds(self, n) -> bool:
        up = n.parent
        if up.type in {"variable_declarator", "formal_parameter", "parameter", "catch_formal_parameter",
                       "enhanced_for_statement", "resource", "declaration_expression", "declaration_pattern",
                       "catch_declaration", "function_declaration", "local_function_statement"}:
            name = up.child_by_field_name("name")
            return name is not None and name.id == n.id
        if up.type in {"formal_parameters", "inferred_parameters", "implicit_parameter", "array_pattern",
                       "object_pattern", "rest_pattern", "shorthand_property_identifier_pattern", "catch_clause",
                       "parameter_list", "pair_pattern"}:
            return True
        if n.type in {"shorthand_property_identifier_pattern"}:
            return True
        if up.type in {"required_parameter", "optional_parameter"}:
            return up.child_by_field_name("pattern").id == n.id
        if up.type in {"assignment_pattern", "for_in_statement", "foreach_statement"}:
            left = up.child_by_field_name("left")
            return left is not None and left.id == n.id
        if up.type in {"arrow_function", "lambda_expression"}:
            p = up.child_by_field_name("parameter") or up.child_by_field_name("parameters")
            return p is not None and p.id == n.id
        return False

    def declaration(self, name: str):
        """The single node that declares `name` in this function, or None."""
        found = [n for n in self.by_name.get(name, []) if self._binds(n)]
        return found[0] if len(found) == 1 else None

    def is_param(self, decl) -> bool:
        for _child, up in self.ancestors(decl):
            if up.type in FUNCTION_SCOPES and up.id != self.func.id:
                return False
            if up.type in _BLOCKS:
                return False
        return True

    def value_of(self, decl):
        """Initial value of a local variable declared with one, else None."""
        up = decl.parent
        if up.type != "variable_declarator":
            return None
        value = up.child_by_field_name("value")
        if value is None and self.lang == "cs" and len(up.named_children) == 2:
            value = up.named_children[1]
        return value

    def type_of(self, decl) -> str:
        up = decl.parent
        node = up.child_by_field_name("type")
        if node is None and up.type == "variable_declarator":
            node = up.parent.child_by_field_name("type")
        text = re.sub(r"\s+", "", self.text(node)) if node is not None else ""
        if text in {"var", ""}:
            value = self.value_of(decl)
            if value is not None and value.type == "object_creation_expression":
                text = re.sub(r"\s+", "", self.text(value.child_by_field_name("type")))
        return text

    def element_type(self, decl) -> str | None:
        """Item type if `decl` is a list whose lookups scan it, else None. JavaScript checks at run time."""
        if self.js:
            return "any"
        kind = self.type_of(decl)
        if self.lang == "java":
            return "Object" if re.match(r"(java\.util\.)?(List|ArrayList|LinkedList|Collection)(<|$)", kind) else None
        if match := re.match(r"(?:System\.Collections\.Generic\.)?(?:List|IList|IReadOnlyList)<(.+)>\??$", kind):
            return match.group(1)
        match = re.match(r"([\w.?<>]+)\[\]\??$", kind)
        return match.group(1) if match else None

    # ---- uses ----------------------------------------------------------------------

    def call_on(self, receiver) -> Call | None:
        """`receiver.method(args)` as a Call."""
        up = receiver.parent
        call = up
        if up.type == "method_invocation":
            target, name = up.child_by_field_name("object"), up.child_by_field_name("name")
        elif up.type in {"member_expression", "member_access_expression"}:
            target = up.child_by_field_name("object") or up.child_by_field_name("expression")
            name = up.child_by_field_name("property") or up.child_by_field_name("name")
            call = up.parent
            if call.type not in {"call_expression", "invocation_expression"}:
                return None
            if call.child_by_field_name("function").id != up.id or any(c.type == "optional_chain" for c in up.children):
                return None
        else:
            return None
        if target is None or target.id != receiver.id:
            return None
        args = []
        for a in call.child_by_field_name("arguments").named_children:
            if a.type == "comment":
                continue
            args.append(a.named_children[-1] if a.type == "argument" else a)
        if any(a.type == "spread_element" for a in args):
            return None
        return Call(self.text(name), args, call)

    def use(self, n) -> Use:
        call = self.call_on(n)
        if call is not None:
            if call.method in _LOOKUP[self.lang] and len(call.args) == 1:
                return Use("lookup", n, call)
            if call.method == _ADD[self.lang] and len(call.args) == 1:
                return Use("add", n, call)
            if call.method in {"size", "get", "isEmpty"} and self.lang == "java":
                return Use("read", n, call)
            if self.js and call.method in {"join", "slice"}:
                return Use("read", n, call)
            if self.js and call.method in _JS_EACH and len(call.args) == 1 and call.args[0].type in _CALLBACKS:
                params = call.args[0].child_by_field_name("parameters")
                # A third parameter would be the list itself.
                if params is None or len(params.named_children) < 3:
                    return Use("read", n, call)
            return Use("other", n, call)
        up = n.parent
        if up.type in {"member_expression", "member_access_expression"}:
            member = up.child_by_field_name("property") or up.child_by_field_name("name")
            if self.text(member) in {"length", "Length", "Count"} and not self._is_target(up):
                return Use("read", n, None)
        if up.type in {"subscript_expression", "element_access_expression"}:
            base = up.child_by_field_name("object") or up.child_by_field_name("expression")
            if base.id == n.id and not self._is_target(up):
                return Use("read", n, None)
        if up.type in {"for_in_statement", "foreach_statement", "enhanced_for_statement"}:
            source = up.child_by_field_name("right") or up.child_by_field_name("value")
            if source is not None and source.id == n.id:
                return Use("read", n, None)
        if up.type == "return_statement":
            return Use("return", n, None)
        return Use("other", n, None)

    def _is_target(self, n) -> bool:
        up = n.parent
        if up.type in {"assignment_expression", "augmented_assignment_expression"}:
            return up.child_by_field_name("left").id == n.id
        return up.type in {"update_expression", "prefix_unary_expression", "postfix_unary_expression", "argument"} and (
            up.type != "argument" or len(up.children) > 1) and not (
            up.type == "prefix_unary_expression" and up.children[0].type in {"!", "-", "+"})

    def uses(self, name: str) -> list[Use]:
        return [self.use(n) for n in self.by_name[name] if not self._binds(n)]

    def is_new_list(self, decl) -> bool:
        value = self.value_of(decl)
        if value is None:
            return False
        if self.js:
            return value.type == "array"
        kind = value.child_by_field_name("type") if value.type == "object_creation_expression" else None
        return kind is not None and bool(re.match(r"(java\.util\.)?(ArrayList|LinkedList|List)\b", self.text(kind)))

    def is_new_container(self, name: str) -> bool:
        decl = self.declaration(name)
        value = self.value_of(decl) if decl is not None else None
        return value is not None and value.type in {"array", "object", "object_creation_expression", "new_expression"}

    def is_private(self, name: str, decl) -> bool:
        """A list made here, never replaced, that no other code can reach while we run."""
        return self.is_new_list(decl) and all(u.kind != "other" for u in self.uses(name)) and all(
            self.reachable_loops_only(u.node) for u in self.uses(name))

    # ---- loops ---------------------------------------------------------------------

    def _callback_loop(self, function):
        """The call that runs this callback once per item and is finished when it returns."""
        args = function.parent
        if args.type == "argument":
            args = args.parent
        if args.type not in {"arguments", "argument_list"}:
            return None
        call = args.parent
        method = self._method_name(call)
        if self.js:
            return call if method in _JS_EACH else None
        if method in {"forEach", "ForEach", "removeIf", "RemoveAll", "Exists", "FindAll", "Find", "TrueForAll"}:
            return call
        if method not in _LAZY_EACH[self.lang]:
            return None
        top = call
        while True:  # climb to the end of the call chain
            up = top.parent
            if up.type == "member_access_expression":
                up = up.parent
            is_receiver = up.type == "method_invocation" and (o := up.child_by_field_name("object")) and o.id == top.id
            if not is_receiver and up.type != "invocation_expression":
                break
            top = up
        return top if self._method_name(top) in _CHAIN_END[self.lang] else None

    def _method_name(self, call) -> str | None:
        if call.type == "method_invocation":
            return self.text(call.child_by_field_name("name"))
        if call.type in {"call_expression", "invocation_expression"}:
            f = call.child_by_field_name("function")
            name = f.child_by_field_name("property") or f.child_by_field_name("name")
            if name is not None:
                return self.text(name)
            return self.text(f) if f.type == "identifier" else None
        return None

    def loops(self, node) -> list:
        """Loops that repeat `node`, innermost first; [] when it sits in a function that may run at any time."""
        out: list = []
        for child, up in self.ancestors(node):
            if up.type in _LOOPS:
                source = up.child_by_field_name("right") or up.child_by_field_name("value")
                first = up.child_by_field_name("initializer") or up.child_by_field_name("init")
                if child.id not in {x.id for x in (source, first) if x is not None}:
                    out.append(up)
            elif up.type in FUNCTION_SCOPES and up.id != self.func.id:
                loop = self._callback_loop(up) if up.type in _CALLBACKS else None
                if loop is None:
                    return []
                out.append(loop)
        return out

    def reachable_loops_only(self, node) -> bool:
        """Not inside a nested function, unless that is a callback that runs immediately."""
        for _child, up in self.ancestors(node):
            if up.type in FUNCTION_SCOPES and up.id != self.func.id:
                if up.type not in _CALLBACKS or self._callback_loop(up) is None:
                    return False
        return True

    def is_fallback(self, node) -> bool:
        """Already rewritten: the `list.includes(x)` in `set ? set.has(x) : list.includes(x)`."""
        return any(
            up.type == "ternary_expression" and re.search(r"Lookup\d*$", self.text(up.child_by_field_name("condition")))
            for _child, up in self.ancestors(node))

    def in_nested_function(self, node) -> bool:
        return any(up.type in FUNCTION_SCOPES and up.id != self.func.id for _c, up in self.ancestors(node))

    def unchanged_in(self, name: str, decl, loop) -> bool:
        inside = list(walk(loop))
        ids = {n.id for n in inside}
        if decl.id in ids or any(n.type in _PAUSES for n in inside):
            return False
        if any(u.node.id in ids and u.kind not in {"lookup", "read"} for u in self.uses(name)):
            return False
        if self.is_private(name, decl):
            return True
        for n in inside:  # someone else may hold this list, so no unknown code may run
            if n.type in {"call_expression", "invocation_expression", "method_invocation"}:
                receiver = n.child_by_field_name("object")
                f = n.child_by_field_name("function")
                if receiver is None and f is not None:
                    receiver = f.child_by_field_name("object") or f.child_by_field_name("expression")
                if receiver is not None and receiver.type == "identifier" and self.is_new_container(self.text(receiver)):
                    continue
                method = self._method_name(n)
                if method is None or not _PURE.match(method):
                    return False
                if self.js and receiver is None and method not in {"String", "Number", "Boolean", "parseInt", "parseFloat"}:
                    return False
            elif n.type in {"new_expression", "object_creation_expression"}:
                made = n.child_by_field_name("constructor") or n.child_by_field_name("type")
                if made is None or not re.search(r"(Error|Exception|Set|Map|List|Dictionary|Date|StringBuilder)(<.*)?$",
                                                 self.text(made), re.S):
                    return False
            elif n.type in {"subscript_expression", "element_access_expression", "array_access"} and self._is_target(n):
                base = n.child_by_field_name("object") or n.child_by_field_name("expression") or \
                    n.child_by_field_name("array")
                if base is None or base.type != "identifier" or not self.is_new_container(self.text(base)):
                    return False
        return True

    # ---- places to insert code -------------------------------------------------------

    def statement(self, node):
        """The statement around `node` that sits directly in a block, else None."""
        for child, up in self.ancestors(node):
            if up.type in _BLOCKS:
                return child
            if up.type in FUNCTION_SCOPES and up.id != self.func.id:
                return None
        return None

    def indent(self, stmt) -> str:
        start = self.file.data.rfind(b"\n", 0, stmt.start_byte) + 1
        lead = self.file.data[start:stmt.start_byte].decode("utf-8")
        return lead if not lead.strip() else ""

    def before(self, node, code: str) -> list[tuple[int, int, str]] | None:
        """Edits that run `code` just before the statement (or expression body) holding `node`."""
        body = self.f.body
        if not self.f.is_block:
            if self.js:
                return [(body.start_byte, body.start_byte, f"{{ {code} return ("), (body.end_byte, body.end_byte, "); }")]
            if self.lang == "cs" and body.type == "arrow_expression_clause":
                kind = self.func.child_by_field_name("returns") or self.func.child_by_field_name("type")
                arrow, word = body.children[0], "" if self.text(kind) == "void" else "return"
                end = body.end_byte + (self.file.data[body.end_byte:body.end_byte + 1] == b";")
                return [(arrow.start_byte, arrow.end_byte, f"{{ {code} {word}"), (end, end, " }")]
            return None
        stmt = self.statement(node)
        if stmt is None:
            return None
        sep = self.newline + self.indent(stmt)
        return [(stmt.start_byte, stmt.start_byte, code + sep)]

    def after(self, stmt, code: str) -> tuple[int, int, str]:
        gap = "" if self.file.data[stmt.end_byte - 1:stmt.end_byte] in {b";", b"}"} else ";"
        return stmt.end_byte, stmt.end_byte, f"{gap}{self.newline}{self.indent(stmt)}{code}"

    def new_set(self, name: str, item: str, *, certain: bool) -> str:
        """Expression for a set holding the items of a list."""
        if self.lang == "js":
            return f"new Set({name})" if certain else f"Array.isArray({name}) ? new Set({name}) : null"
        if self.js:
            made = f"new Set<any>({name} as any)"
            return made if certain else f"Array.isArray({name}) ? {made} : null"
        if self.lang == "java":
            made = f"new java.util.HashSet<Object>({name})"
            return made if certain else f"{name} instanceof java.util.List ? {made} : {name}"
        made = f"new global::System.Collections.Generic.HashSet<{item}>({name})"
        return made if certain else f"{name} == null ? null : {made}"


def _lookup_edit(c: Context, call: Call, name: str, new: str, certain: bool) -> tuple[int, int, str] | None:
    """Rewrite one `list.contains(x)`; for indexOf the surrounding comparison goes too."""
    value = c.text(call.args[0])
    node, negate = call.node, ""
    if not c.js:
        method = "contains" if c.lang == "java" else "Contains"
        return node.start_byte, node.end_byte, f"{new}.{method}({value})"
    if call.method == "indexOf":
        node = call.node.parent
        if node.type != "binary_expression" or node.child_by_field_name("left").id != call.node.id:
            return None
        test = (node.child_by_field_name("operator").type, re.sub(r"\s", "", c.text(node.child_by_field_name("right"))))
        if test in {("===", "-1"), ("==", "-1"), ("<", "0")}:
            negate = "!"
        elif test not in {("!==", "-1"), ("!=", "-1"), (">", "-1"), (">=", "0")}:
            return None
    fast = f"{new}.has({value})"
    if not certain:
        fast = f"({new} ? {fast} : {name}.includes({value}))" if call.method == "includes" else \
            f"({new} ? {fast} : {name}.indexOf({value}) !== -1)"
    return node.start_byte, node.end_byte, negate + fast


_TEXT_METHOD = (r"(split|trim\w*|char(Code)?At|codePointAt|to(Lower|Upper)Case|substr(ing)?|replace(All)?|startsWith"
                r"|endsWith|match(All)?|pad(Start|End)|localeCompare)\s*\(")


def _is_text(c: Context, name: str, decl) -> bool:
    """The JavaScript variable is used as a string, or made by a string method."""
    value = c.value_of(decl)
    if value is not None and re.search(r"\.(?!split|match)" + _TEXT_METHOD + r"[^()]*\)$", c.text(value)):
        return True
    return bool(re.search(rf"(?<![\w.$]){re.escape(name)}\s*\??\.\s*{_TEXT_METHOD}", c.text(c.func)))


def list_lookup_to_set(c: Context) -> Edit | None:
    """A list searched again and again inside a loop that does not change it."""
    for name in list(c.by_name):
        decl = c.declaration(name)
        item = c.element_type(decl) if decl is not None else None
        if item is None or name.endswith("Lookup"):
            continue
        certain = c.is_new_list(decl)
        if not certain and not c.is_param(decl) and c.value_of(decl) is None:
            continue
        if c.js and _is_text(c, name, decl):
            continue
        if c.js and c.value_of(decl) is not None and not certain and c.value_of(decl).type in {"new_expression", "object"}:
            continue
        groups: dict[int, tuple[object, list[Call]]] = {}
        for use in c.uses(name):
            if use.kind != "lookup" or c.is_fallback(use.node):
                continue
            best = None
            for loop in c.loops(use.node):
                if not c.unchanged_in(name, decl, loop):
                    break
                best = loop
            if best is not None:
                groups.setdefault(best.id, (best, []))[1].append(use.call)
        for loop, calls in groups.values():
            new = c.fresh(f"{name}Lookup")
            edits = [_lookup_edit(c, call, name, new, certain) for call in calls]
            kind = {"java": "java.util.Collection<?>", "cs": "var"}.get(c.lang, "const")
            insert = c.before(loop, f"{kind} {new} = {c.new_set(name, item, certain=certain)};")
            if insert is None or None in edits:
                continue
            nan = c.js and any(call.method == "indexOf" for call in calls)
            return Edit([*insert, *edits], f"look up in a set instead of scanning the list `{name}`",
                        f"nobody searches `{name}` for NaN" if nan else "" if c.js else _HASHABLE.format(name))
    return None


def seen_list_to_set(c: Context) -> Edit | None:
    """`if (!seen.includes(x)) seen.push(x)`: keep a set next to the list."""
    for name in list(c.by_name):
        decl = c.declaration(name)
        item = c.element_type(decl) if decl is not None else None
        if item is None or not c.is_private(name, decl):
            continue
        uses = c.uses(name)
        lookups = [u.call for u in uses if u.kind == "lookup" and c.loops(u.node)]
        adds = [u.call for u in uses if u.kind == "add"]
        if not lookups or not adds or any(u.kind == "lookup" and not c.loops(u.node) for u in uses):
            continue
        simple = {"identifier", "string", "number", "string_literal", "decimal_integer_literal", "integer_literal"}
        if any(a.node.parent.type != "expression_statement" or a.args[0].type not in simple for a in adds):
            continue
        stmt = c.statement(decl)
        new = c.fresh(f"{name}Lookup")
        edits = [_lookup_edit(c, call, name, new, True) for call in lookups]
        if stmt is None or None in edits:
            continue
        kind = {"java": "java.util.Set<Object>", "cs": "var"}.get(c.lang, "const")
        edits.append(c.after(stmt, f"{kind} {new} = {c.new_set(name, item, certain=True)};"))
        for add in adds:
            line = add.node.parent
            method = "Add" if c.lang == "cs" else "add"
            more = f"{new}.{method}({c.text(add.args[0])});"
            if line.parent.type in _BLOCKS:
                edits.append(c.after(line, more))
            else:
                gap = "" if c.text(line).endswith(";") else ";"
                edits += [(line.start_byte, line.start_byte, "{ "), (line.end_byte, line.end_byte, f"{gap} {more} }}")]
        nan = c.js and any(call.method == "indexOf" for call in lookups)
        return Edit(edits, f"track the items of `{name}` in a set for fast lookups",
                    f"nobody searches `{name}` for NaN" if nan else "" if c.js else _HASHABLE.format(name))
    return None


def queue_to_head_index(c: Context) -> Edit | None:
    """Removing the first item shifts the whole list; moving a start index does not."""
    for name in list(c.by_name):
        decl = c.declaration(name)
        if decl is None or not c.is_new_list(decl) or c.lang == "java" and "ArrayList" not in c.text(c.value_of(decl)):
            continue
        head = c.fresh(f"{name}Head")
        edits: list[tuple[int, int, str]] = []
        removed = False
        for n in c.by_name[name]:
            if c._binds(n):
                continue
            call, up = c.call_on(n), n.parent
            zero = call is not None and len(call.args) == 1 and c.text(call.args[0]) == "0"
            if c.in_nested_function(n):
                break
            if call is not None and call.method == _ADD[c.lang] and len(call.args) == 1:
                continue
            if c.js:
                if call is not None and call.method == "shift" and not call.args and c.loops(n):
                    new = f"({head} < {name}.length ? {name}[{head}++] : undefined)"
                    edits.append((call.node.start_byte, call.node.end_byte, new))
                    removed = True
                    continue
                if call is None and up.type == "member_expression" and c.text(up) == f"{name}.length" and not c._is_target(up):
                    edits.append((up.start_byte, up.end_byte, f"({name}.length - {head})"))
                    continue
            elif c.lang == "java" and call is not None:
                if call.method == "remove" and zero and c.loops(n):
                    edits.append((call.node.start_byte, call.node.end_byte, f"{name}.get({head}++)"))
                    removed = True
                    continue
                if call.method == "size":
                    edits.append((call.node.start_byte, call.node.end_byte, f"({name}.size() - {head})"))
                    continue
                if call.method == "isEmpty":
                    edits.append((call.node.start_byte, call.node.end_byte, f"({name}.size() <= {head})"))
                    continue
            elif c.lang == "cs":
                if call is not None and call.method == "RemoveAt" and zero and c.loops(n) \
                        and call.node.parent.type == "expression_statement":
                    edits.append((call.node.start_byte, call.node.end_byte, f"{head}++"))
                    removed = True
                    continue
                if call is None and up.type == "member_access_expression" and c.text(up) == f"{name}.Count":
                    edits.append((up.start_byte, up.end_byte, f"({name}.Count - {head})"))
                    continue
                if up.type == "element_access_expression" and re.sub(r"\s", "", c.text(up)) == f"{name}[0]" \
                        and not c._is_target(up):
                    edits.append((up.start_byte, up.end_byte, f"{name}[{head}]"))
                    continue
            break
        else:
            stmt = c.statement(decl)
            if removed and stmt is not None:
                kind = "let" if c.js else "int"
                return Edit([*edits, c.after(stmt, f"{kind} {head} = 0;")],
                            f"move a start index instead of shifting the queue `{name}`",
                            f"the queue `{name}` may keep processed items in memory until the function ends")
    return None


def string_append_to_builder(c: Context) -> Edit | None:
    """`text += part` in a loop copies the whole text every time (Java and C#)."""
    if c.js or any(n.type == "try_statement" for n in c.nodes):
        return None
    for name in list(c.by_name):
        decl = c.declaration(name)
        if decl is None or c.value_of(decl) is None or c.value_of(decl).type != "string_literal":
            continue
        if c.type_of(decl) not in {"String", "string", "var"}:
            continue
        uses = [n for n in c.by_name[name] if not c._binds(n)]
        for use in uses:
            loops = [x for x in c.loops(use) if x.type in _LOOPS]
            if c.in_nested_function(use) or not loops:
                continue
            best, appends = None, []
            for loop in loops:
                inside = {n.id for n in walk(loop)}
                found = [n.parent for n in uses if n.id in inside]
                good = decl.id not in inside and all(
                    a.type == "assignment_expression" and c.text(a.child_by_field_name("left")) == name
                    and c.text(a.child_by_field_name("operator")) == "+=" and a.parent.type == "expression_statement"
                    for a in found)
                if not good:
                    break
                best, appends = loop, found
            if best is None or best.parent.type not in _BLOCKS:
                continue
            new = c.fresh(f"{name}Builder")
            java = c.lang == "java"
            kind = "StringBuilder" if java else "var"
            made = "new StringBuilder" if java else "new global::System.Text.StringBuilder"
            edits = [*c.before(best, f"{kind} {new} = {made}({name});"),
                     c.after(best, f"{name} = {new}.{'toString' if java else 'ToString'}();")]
            for a in appends:
                value = a.child_by_field_name("right")
                text = c.text(value)
                plain = value.type in {"string_literal", "character_literal", "interpolated_string_expression"} or (
                    value.type == "binary_expression" and any(x.type == "string_literal" for x in walk(value)))
                if java:
                    # append(char[]) would add the characters, while += adds the array's name.
                    arg = text if plain else f"String.valueOf((Object) ({text}))"
                    edits.append((a.start_byte, a.end_byte, f"{new}.append({arg})"))
                else:
                    edits.append((a.start_byte, a.end_byte, f"{new}.Append({text})"))
            return Edit(edits, f"build `{name}` with a StringBuilder")
    return None


def spread_copy_to_push(c: Context) -> Edit | None:
    """`list = [...list, x]` copies the whole list on every pass (JavaScript)."""
    if not c.js:
        return None
    for name in list(c.by_name):
        decl = c.declaration(name)
        if decl is None or not c.is_new_list(decl) or c.statement(decl) is None:
            continue
        uses = [n for n in c.by_name[name] if not c._binds(n)]
        copies, inner = [], set()
        for n in uses:
            a = n.parent
            if a.type != "assignment_expression" or a.child_by_field_name("left").id != n.id:
                continue
            value = a.child_by_field_name("right")
            items = value.named_children if value.type == "array" else []
            if a.parent.type != "expression_statement" or len(items) < 2 or items[0].type != "spread_element":
                continue
            first = items[0].named_children[0]
            if c.text(first) != name or any(i.type in {"spread_element", "comment"} for i in items[1:]):
                continue
            if c.text(value).count(",") and not c.loops(n):
                continue
            copies.append((a, items[1:]))
            inner |= {n.id, first.id}
        if not copies:
            continue
        end = max(max((x.end_byte for x in c.loops(a)), default=a.end_byte) for a, _ in copies)
        if any(n.id not in inner and n.start_byte < end for n in uses) or any(
                not c.reachable_loops_only(n) for n in uses):
            continue  # an older copy of the list could still be in use somewhere
        return Edit([(a.start_byte, a.end_byte, f"{name}.push({', '.join(c.text(i) for i in items)})")
                     for a, items in copies], f"append to `{name}` instead of copying it")
    return None


def reduce_copy_to_update(c: Context) -> Edit | None:
    """`reduce((all, x) => ({...all, [x.id]: x}), {})` copies everything for each item (JavaScript)."""
    if not c.js:
        return None
    for call in c.nodes:
        if call.type != "call_expression" or c._method_name(call) != "reduce":
            continue
        args = [a for a in call.child_by_field_name("arguments").named_children if a.type != "comment"]
        if len(args) != 2 or args[0].type != "arrow_function" or args[1].type not in {"object", "array"} \
                or args[1].named_children:
            continue
        params, body = args[0].child_by_field_name("parameters"), args[0].child_by_field_name("body")
        if params is None or not params.named_children:
            continue
        first = params.named_children[0]
        first = first.child_by_field_name("pattern") or first
        if first.type != "identifier":
            continue
        acc = c.text(first)
        made = body
        while made.type == "parenthesized_expression" and len(made.named_children) == 1:
            made = made.named_children[0]
        items = made.named_children
        if made.type != args[1].type or len(items) < 2 or items[0].type != "spread_element":
            continue
        if c.text(items[0].named_children[0]) != acc:
            continue
        if sum(n.type == "identifier" and c.text(n) == acc for n in walk(args[0])) != 2:
            continue
        target = acc if c.lang == "js" else f"({acc} as any)"
        code, note = [], ""
        for i in items[1:]:
            if made.type == "array" and i.type not in {"spread_element", "comment"}:
                code.append(f"{acc}.push({c.text(i)});" if c.lang == "js" else f"{target}.push({c.text(i)});")
                continue
            key = i.child_by_field_name("key") if i.type == "pair" else None
            value = c.text(i.child_by_field_name("value")) if key is not None else ""
            if key is not None and key.type == "computed_property_name":
                code.append(f"{target}[{c.text(key.named_children[0])}] = {value};")
                note = "no key is named `__proto__`"
            elif key is not None and key.type == "property_identifier" and c.text(key) != "__proto__":
                code.append(f"{target}.{c.text(key)} = {value};")
            else:
                break
        else:
            return Edit([(body.start_byte, body.end_byte, f"{{ {' '.join(code)} return {acc}; }}")],
                        f"update the result of reduce in place instead of copying it for each item", note)
    return None


Rule = Callable[[Context], "Edit | None"]
SYNTAX_RULES: dict[ApproachTag, tuple[Rule, ...]] = {
    "data_structure": (list_lookup_to_set, seen_list_to_set, queue_to_head_index),
    "avoid_allocation": (string_append_to_builder, spread_copy_to_push, reduce_copy_to_update),
}


# Every rule needs one of these, so most functions are skipped without a closer look.
_WORTH_A_LOOK = re.compile(r"\b(includes|indexOf|contains|Contains|shift|remove|RemoveAt)\s*\(|\+=|\.\.\.")


@lru_cache(maxsize=8)
def _parsed(rel: str, source: str) -> SourceFile:
    return SourceFile(rel, source)


def apply_syntax_rules(rel: str, source: str, qualname: str, strategies: list[ApproachTag]) -> TransformResult | None:
    """Apply every rule of the given strategies to one function; None if nothing fits."""
    file = _parsed(rel, source)
    if qualname not in file.functions or not _WORTH_A_LOOK.search(file.text(file.functions[qualname].node)):
        return None
    notes: list[str] = []
    assumptions: list[str] = []
    for strategy in strategies:
        for rule in SYNTAX_RULES.get(strategy, ()):
            for _ in range(10):
                file = _parsed(rel, source)
                if not file.valid or qualname not in file.functions:
                    return None
                edit = rule(Context(file, qualname))
                if edit is None:
                    break
                data = file.data
                for start, end, text in sorted(edit.edits, key=lambda e: (e[0], e[1]), reverse=True):
                    data = data[:start] + text.encode("utf-8") + data[end:]
                updated = data.decode("utf-8")
                if updated == source or not _parsed(rel, updated).valid:
                    break
                source = updated
                notes.append(edit.note)
                if edit.assumption and edit.assumption not in assumptions:
                    assumptions.append(edit.assumption)
    return TransformResult(source, notes, assumptions) if notes else None
