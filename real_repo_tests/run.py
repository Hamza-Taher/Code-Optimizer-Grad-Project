"""Run Stage 3 on one of the real projects from the report.

    python real_repo_tests/run.py            list the projects
    python real_repo_tests/run.py pycipher   download, optimize a copy, show the changes and the speed

Everything goes to a folder named `demo` next to this repository: the original, a copy with the
changes ("-optimized") and the results. The project's own code runs on this computer.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEMO = ROOT.parent / "demo"
COMPARE = {"faker", "keon", "networkx", "puzpy", "pychord", "pycipher", "pyparsing", "pyphonetics", "python-chess",
           "python-qrcode", "thealgorithms"}


def main() -> int:
    projects = {p["name"]: p for p in json.loads((HERE / "projects.json").read_text(encoding="utf-8"))}
    if len(sys.argv) != 2 or sys.argv[1] not in projects:
        for p in projects.values():
            print(f"{p['name']:<18}{p['topic']}")
        print("\nUsage: python real_repo_tests/run.py NAME")
        return 0 if len(sys.argv) == 1 else 2
    project = projects[sys.argv[1]]
    original, copy = DEMO / project["name"], DEMO / f"{project['name']}-optimized"
    results = DEMO / f"{project['name']}-results"
    if copy.exists():
        print(f"{copy} already exists. Delete it to run again.")
        return 2
    if not original.exists():
        DEMO.mkdir(exist_ok=True)
        subprocess.run(["git", "clone", project["url"], str(original)], check=True)
        subprocess.run(["git", "-C", str(original), "checkout", "-q", project["commit"]], check=True)
    subprocess.run(["git", "clone", "-q", str(original), str(copy)], check=True)

    code = subprocess.run([sys.executable, "-m", "optimization", str(copy), "--output-dir", str(results),
                           "--timeout", "1800", "--apply", *project.get("args", [])], cwd=ROOT).returncode
    if code:
        return code
    print("\nChanges:", flush=True)
    subprocess.run(["git", "--no-pager", "-C", str(copy), "diff"])
    if project["name"] in COMPARE:
        print("\nSpeed, measured without the optimizer:", flush=True)
        subprocess.run([sys.executable, str(HERE / "compare.py"), project["name"], str(original), str(copy)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
