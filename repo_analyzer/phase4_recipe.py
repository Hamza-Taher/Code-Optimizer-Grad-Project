"""
Phase 4: Recipe Extraction.

Read-only phase.

Analyzes the kept files of each sub-project and identifies
possible installation and testing commands.

Python support only for now.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from .models import (
    DiscoveryResult,
    Recipe,
    RecipeResult,
    SubProject,
)


# =========================================================
# Path Helpers
# =========================================================

def _relative_to_subproject(sp: SubProject, file_path: str) -> str | None:
    """
    Return `file_path` relative to the sub-project root, or None if the
    file is not inside it.

    Only a leading "./" is removed. (The old `.lstrip("./")` removed every
    leading "." and "/" character, so ".github/x" became "github/x".)
    """

    normalized = file_path.replace("\\", "/")

    while normalized.startswith("./"):
        normalized = normalized[2:]

    root = sp.path.replace("\\", "/").strip("/")

    if not root:
        return normalized

    prefix = root + "/"

    if not normalized.startswith(prefix):
        return None

    return normalized[len(prefix):]


# =========================================================
# Test File Detection
# =========================================================

def _is_test_file(path: str) -> bool:
    """
    Check whether a file is a likely Python test file.

    Recognizes (Python files only):
    - test_example.py
    - example_test.py
    - conftest.py
    - any .py file inside a test/ or tests/ directory.

    A JavaScript or JSON file inside tests/ is NOT a Python test.
    """

    normalized = path.replace("\\", "/")
    file_path = PurePosixPath(normalized)

    filename = file_path.name
    folders = file_path.parts[:-1]

    if not filename.endswith(".py"):
        return False

    is_python_test_name = (
        filename.startswith("test_")
        or filename.endswith("_test.py")
        or filename == "conftest.py"
    )

    is_test_directory = any(
        folder.lower() in {"test", "tests"}
        for folder in folders
    )

    return is_python_test_name or is_test_directory


# =========================================================
# Sub-project File Helpers
# =========================================================

def _get_root_files(sp: SubProject) -> set[str]:
    """
    Get filenames located directly inside the sub-project root.

    Example:
        project/requirements.txt -> requirements.txt
        project/src/main.py      -> not included
    """

    names = set()

    for file_path in sp.files:

        relative_path = _relative_to_subproject(sp, file_path)

        if relative_path is None:
            continue

        # Only files directly inside the sub-project root.
        if "/" not in relative_path:
            names.add(relative_path)

    return names


def _has_test_files(sp: SubProject) -> bool:
    """
    True if the sub-project has Python test files.

    The check uses the path INSIDE the sub-project, so a sub-project that
    merely lives under a folder called "tests/" is not counted as having tests.
    """

    for file_path in sp.files:

        relative_path = _relative_to_subproject(sp, file_path)

        if relative_path is not None and _is_test_file(relative_path):
            return True

    return False


# =========================================================
# Python Recipe Extraction
# =========================================================

def _python_recipe(sp: SubProject) -> Recipe | None:
    """
    Extract installation and testing commands for a Python project.
    """

    # Check whether this sub-project contains Python code.
    is_python = any(
        language.language == "Python"
        for language in sp.languages
    )

    if not is_python:
        return None

    root_files = _get_root_files(sp)

    install_commands: list[str] = []
    test_commands: list[str] = []
    evidence: list[str] = []

    # -----------------------------------------------------
    # Installation Commands
    # -----------------------------------------------------

    if "requirements.txt" in root_files:

        install_commands.append(
            "pip install -r requirements.txt"
        )

        evidence.append(
            "Found requirements.txt"
        )

    if (
        "pyproject.toml" in root_files
        or "setup.py" in root_files
    ):

        install_commands.append(
            "pip install ."
        )

        evidence.append(
            "Found pyproject.toml or setup.py"
        )

    # -----------------------------------------------------
    # Testing Commands
    # -----------------------------------------------------

    if _has_test_files(sp):

        test_commands.append("pytest")

        evidence.append(
            "Found Python test files or test directories"
        )

    # -----------------------------------------------------
    # Confidence Level
    # -----------------------------------------------------

    if install_commands and test_commands:

        confidence = "high"

    elif install_commands or test_commands:

        confidence = "medium"

    else:

        confidence = "low"

        evidence.append(
            "No installation files and no test files found"
        )

    # -----------------------------------------------------
    # Build Recipe
    # -----------------------------------------------------

    return Recipe(
        sub_project=sp.path,
        ecosystem="python",
        install_commands=install_commands,
        test_commands=test_commands,
        confidence=confidence,
        evidence=evidence,
    )


# =========================================================
# Phase 4 Main Function
# =========================================================

def extract_recipes(discovery: DiscoveryResult) -> RecipeResult:
    """
    Extract installation and testing recipes for all sub-projects.

    Input:
        DiscoveryResult from Phase 2.

    Output:
        RecipeResult containing extracted recipes and warnings.
    """

    recipes: list[Recipe] = []
    warnings: list[str] = []

    for sub_project in discovery.sub_projects:

        recipe = _python_recipe(sub_project)

        if recipe is None:

            warnings.append(
                f"No recipe support yet for sub-project "
                f"'{sub_project.path or '(root)'}'"
            )

            continue

        recipes.append(recipe)

    return RecipeResult(
        root=discovery.root,
        fingerprint=discovery.fingerprint,
        recipes=recipes,
        warnings=warnings,
    )