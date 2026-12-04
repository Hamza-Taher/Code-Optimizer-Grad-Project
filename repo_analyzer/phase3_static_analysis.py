"""Phase 3: perform static source analysis and detect selected risk patterns."""
from __future__ import annotations

import ast
import re
from pathlib import Path, PurePosixPath

from .models import (
    AstFact,
    DiscoveryResult,
    FileAnalysisResult,
    SecurityRisk,
    StaticAnalysisResult,
)
from .phase2_discovery import SUFFIX_LANGUAGE
from .phase1_filter import read_text


_BRACE_LANG_PATTERNS: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {
    "JavaScript": (
        re.compile(r"\b(?:function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)"),
        re.compile(r"\bclass\s+([A-Za-z_$][\w$]*)"),
    ),
    "TypeScript": (
        re.compile(r"\b(?:function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)"),
        re.compile(r"\b(?:class|interface)\s+([A-Za-z_$][\w$]*)"),
    ),
    "Java": (
        re.compile(r"\b(?:public|private|protected|static|final|\s)+[\w<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"),
        re.compile(r"\b(?:class|interface|enum)\s+([A-Za-z_]\w*)"),
    ),
    "C/C++": (
        re.compile(r"\b(?:[\w:*&<>]+\s+)+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"),
        re.compile(r"\b(?:class|struct)\s+([A-Za-z_]\w*)"),
    ),
    "C#": (
        re.compile(r"\b(?:public|private|protected|internal|static|async|\s)+[\w<>\[\]?]+\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"),
        re.compile(r"\b(?:class|interface|struct|record)\s+([A-Za-z_]\w*)"),
    ),
    "Go": (
        re.compile(r"\bfunc\s+(?:\([^)]+\)\s*)?([A-Za-z_]\w*)\s*\("),
        re.compile(r"\btype\s+([A-Za-z_]\w*)\s+(?:struct|interface)\b"),
    ),
    "Rust": (
        re.compile(r"\b(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)\s*\("),
        re.compile(r"\b(?:pub\s+)?(?:struct|enum|trait)\s+([A-Za-z_]\w*)"),
    ),
    "PHP": (
        re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\("),
        re.compile(r"\b(?:class|interface|trait)\s+([A-Za-z_]\w*)"),
    ),
    "Ruby": (
        re.compile(r"^\s*def\s+(?:self\.)?([A-Za-z_]\w*[!?=]?)"),
        re.compile(r"^\s*(?:class|module)\s+([A-Za-z_][\w:]*)"),
    ),
    "Kotlin": (
        re.compile(r"\bfun\s+(?:<[^>]+>\s*)?([A-Za-z_]\w*)\s*\("),
        re.compile(r"\b(?:class|interface|object)\s+([A-Za-z_]\w*)"),
    ),
    "Swift": (
        re.compile(r"\bfunc\s+([A-Za-z_]\w*)\s*\("),
        re.compile(r"\b(?:class|struct|enum|protocol)\s+([A-Za-z_]\w*)"),
    ),
}

_LANGUAGE_RISK_RULES: dict[str, tuple[tuple[re.Pattern[str], str, str], ...]] = {
    "JavaScript": (
        (re.compile(r"\beval\s*\("), "Dangerous Execution", "Usage of dangerous function 'eval' detected."),
        (re.compile(r"\bnew\s+Function\s*\("), "Dangerous Execution", "Usage of 'new Function' detected."),
    ),
    "TypeScript": (
        (re.compile(r"\beval\s*\("), "Dangerous Execution", "Usage of dangerous function 'eval' detected."),
        (re.compile(r"\bnew\s+Function\s*\("), "Dangerous Execution", "Usage of 'new Function' detected."),
    ),
    "Java": (
        (re.compile(r"Runtime\.getRuntime\(\)\.exec\s*\("), "Command Injection", "Usage of 'Runtime.getRuntime().exec' detected."),
        (re.compile(r"\bProcessBuilder\s*\("), "Command Injection", "Usage of 'ProcessBuilder' detected."),
    ),
    "C/C++": (
        (re.compile(r"\b(?:system|popen)\s*\("), "Command Injection", "Usage of shell execution function detected."),
        (re.compile(r"\b(?:gets|strcpy|strcat|sprintf)\s*\("), "Buffer Overflow", "Usage of unsafe C memory function detected."),
    ),
    "C#": (
        (re.compile(r"\bProcess\.Start\s*\("), "Command Injection", "Usage of 'Process.Start' detected."),
    ),
    "Go": (
        (re.compile(r"\bexec\.Command\s*\("), "Command Injection", "Usage of 'exec.Command' detected."),
    ),
    "Rust": (
        (re.compile(r"\bCommand::new\s*\("), "Command Injection", "Usage of 'Command::new' detected."),
        (re.compile(r"\bunsafe\s*\{"), "Unsafe Block", "Usage of 'unsafe' block detected."),
    ),
    "PHP": (
        (re.compile(r"\b(?:eval|exec|shell_exec|system|passthru)\s*\("), "Dangerous Execution", "Usage of dangerous PHP execution function detected."),
    ),
    "Ruby": (
        (re.compile(r"\b(?:eval|system)\s*\("), "Dangerous Execution", "Usage of dangerous Ruby execution method detected."),
    ),
    "Kotlin": (
        (re.compile(r"Runtime\.getRuntime\(\)\.exec\s*\("), "Command Injection", "Usage of 'Runtime.getRuntime().exec' detected."),
    ),
    "Swift": (
        (re.compile(r"\bProcess\s*\("), "Command Injection", "Usage of 'Process' detected."),
    ),
}


class _PythonAstVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.facts: list[AstFact] = []
        self.risks: list[SecurityRisk] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.facts.append(AstFact(
            node_type="FunctionDef",
            name=node.name,
            lineno=node.lineno,
            col_offset=node.col_offset,
        ))
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.facts.append(AstFact(
            node_type="FunctionDef",
            name=node.name,
            lineno=node.lineno,
            col_offset=node.col_offset,
        ))
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.facts.append(AstFact(
            node_type="ClassDef",
            name=node.name,
            lineno=node.lineno,
            col_offset=node.col_offset,
        ))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
            self.risks.append(SecurityRisk(
                risk_type="Dangerous Execution",
                message=f"Usage of dangerous built-in function '{node.func.id}' detected.",
                lineno=node.lineno,
            ))
        self.generic_visit(node)


def _analyze_python_source(rel_path: str, source_code: str) -> FileAnalysisResult:
    try:
        tree = ast.parse(source_code, filename=rel_path)
    except SyntaxError as e:
        return FileAnalysisResult(
            file_path=rel_path,
            risks=[SecurityRisk(risk_type="SyntaxError", message=str(e), lineno=e.lineno or 1)],
        )

    visitor = _PythonAstVisitor()
    visitor.visit(tree)
    return FileAnalysisResult(
        file_path=rel_path,
        ast_facts=visitor.facts,
        risks=visitor.risks,
    )


def _analyze_generic_source(rel_path: str, language: str, source_code: str) -> FileAnalysisResult:
    facts: list[AstFact] = []
    risks: list[SecurityRisk] = []
    patterns = _BRACE_LANG_PATTERNS.get(language)
    risk_rules = _LANGUAGE_RISK_RULES.get(language, ())

    for lineno, line in enumerate(source_code.splitlines(), start=1):
        if patterns:
            fn_pat, cls_pat = patterns
            for match in cls_pat.finditer(line):
                name = next((g for g in match.groups() if g), "")
                if name:
                    facts.append(AstFact(
                        node_type="ClassDef",
                        name=name,
                        lineno=lineno,
                        col_offset=match.start(),
                    ))
            for match in fn_pat.finditer(line):
                name = next((g for g in match.groups() if g), "")
                if name and name not in {"if", "for", "while", "switch", "catch"}:
                    facts.append(AstFact(
                        node_type="FunctionDef",
                        name=name,
                        lineno=lineno,
                        col_offset=match.start(),
                    ))

        for risk_pat, risk_type, message in risk_rules:
            if risk_pat.search(line):
                risks.append(SecurityRisk(
                    risk_type=risk_type,
                    message=message,
                    lineno=lineno,
                ))

    return FileAnalysisResult(
        file_path=rel_path,
        ast_facts=facts,
        risks=risks,
    )


def analyze_file(repo_root: Path, rel_path: str) -> FileAnalysisResult:
    suffix = PurePosixPath(rel_path).suffix.lower()
    language = SUFFIX_LANGUAGE.get(suffix)
    if not language:
        return FileAnalysisResult(file_path=rel_path)

    try:
        source_code = read_text(repo_root, rel_path)
    except OSError:
        return FileAnalysisResult(file_path=rel_path)

    if language == "Python":
        return _analyze_python_source(rel_path, source_code)
    return _analyze_generic_source(rel_path, language, source_code)


def analyze_repository(discovery_result: DiscoveryResult) -> StaticAnalysisResult:
    """Run static analysis across all supported source files discovered in Phase 2."""
    repo_root = Path(discovery_result.root)
    file_results: list[FileAnalysisResult] = []
    warnings: list[str] = []

    supported_files: set[str] = set()
    for sp in discovery_result.sub_projects:
        for rel_path in sp.files:
            suffix = PurePosixPath(rel_path).suffix.lower()
            if suffix in SUFFIX_LANGUAGE:
                supported_files.add(rel_path)

    if not supported_files:
        warnings.append("No supported source files found for static analysis.")

    for rel_path in sorted(supported_files):
        file_results.append(analyze_file(repo_root, rel_path))

    return StaticAnalysisResult(
        root=discovery_result.root,
        file_results=file_results,
        warnings=warnings,
    )
