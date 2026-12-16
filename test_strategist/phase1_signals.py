# """phase1_signals.py - Phase 1: build signals.json for a whole project."""
# from __future__ import annotations

# from pathlib import Path

# from repo_analyzer import discover, filter_repo

# from .coverage_data import load_coverage, missing_branch_labels, uncovered_score
# from .extract import extract_functions
# from .models import SignalsResult
# from .signals import complexity_score, fan_in_scores, sensitivity_score


# def signals_for_project(root: str | Path, coverage_path: str | Path | None = None) -> SignalsResult:
#     phase1 = filter_repo(root)
#     discovery = discover(phase1)
#     paths = [f for sp in discovery.sub_projects for f in sp.files if f.endswith(".py")]

#     functions, warnings = extract_functions(Path(phase1.root), paths)

#     coverage_files: dict = {}
#     if coverage_path is not None:
#         data = load_coverage(coverage_path)
#         coverage_files = data.get("files", {})
#         if not coverage_files:
#             warnings.append(f"Coverage file '{coverage_path}' is missing or empty; treating everything as uncovered.")
#     else:
#         warnings.append("No coverage file given; treating everything as uncovered.")

#     fan_in = fan_in_scores({fn.target: fn.source for fn in functions})
#     for fn in functions:
#         file_cov = coverage_files.get(fn.file, {})
#         fn.signals.complexity = complexity_score(fn.source)
#         fn.signals.sensitivity = sensitivity_score(fn.source)
#         fn.signals.fan_in = fan_in[fn.target]
#         fn.signals.uncovered = uncovered_score(fn.source, fn.lineno, file_cov)
#         fn.missing_branches = missing_branch_labels(fn.source, fn.lineno, file_cov)

#     return SignalsResult(
#         root=phase1.root,
#         fingerprint=phase1.fingerprint,
#         functions=functions,
#         warnings=warnings,
#     )



"""phase1_signals.py - Phase 1: build signals.json for a whole project."""
from __future__ import annotations

from pathlib import Path

from repo_analyzer import discover, filter_repo

from .coverage_data import load_coverage, missing_branch_labels, uncovered_score
from .extract import extract_functions
from .models import SignalsResult
from .signals import complexity_score, fan_in_scores, sensitivity_score


def signals_for_project(root: str | Path, coverage_path: str | Path | None = None) -> SignalsResult:
    phase1 = filter_repo(root)
    discovery = discover(phase1)
    paths = [f for sp in discovery.sub_projects for f in sp.files if f.endswith(".py")]

    functions, warnings = extract_functions(Path(phase1.root), paths)

    coverage_files: dict = {}
    if coverage_path is not None:
        data = load_coverage(coverage_path)
        # coverage.json uses backslashes on Windows; our paths use forward slashes
        coverage_files = {k.replace("\\", "/"): v for k, v in data.get("files", {}).items()}
        if not coverage_files:
            warnings.append(f"Coverage file '{coverage_path}' is missing or empty; treating everything as uncovered.")
    else:
        warnings.append("No coverage file given; treating everything as uncovered.")

    fan_in = fan_in_scores({fn.target: fn.source for fn in functions})
    for fn in functions:
        file_cov = coverage_files.get(fn.file, {})
        fn.signals.complexity = complexity_score(fn.source)
        fn.signals.sensitivity = sensitivity_score(fn.source)
        fn.signals.fan_in = fan_in[fn.target]
        fn.signals.uncovered = uncovered_score(fn.source, fn.lineno, file_cov)
        fn.missing_branches = missing_branch_labels(fn.source, fn.lineno, file_cov)

    return SignalsResult(
        root=phase1.root,
        fingerprint=phase1.fingerprint,
        functions=functions,
        warnings=warnings,
    )