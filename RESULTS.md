# Test run on mahmoud/boltons

Base commit: d31d821d56c8f7756af9c30a864077f2e5855321
Command: `python run_pipeline.py boltons` (no options, offline engine, no Docker)

| | |
|---|---|
| Time | 120 s (one-core sandbox) |
| Lint warnings | 339 -> 319 |
| Kept | 1 whitespace commit and 8 fixes (10 files, 18 lines added, 18 removed) |
| Set aside (no test runs a changed line) | 14 commits |
| Left as they are | 118 issues, many need a model |
| Python 3.7 | not verified |

Tests before and after on Python 3.8 to 3.14: see python_versions.txt.

## Files
- kept_fixes.diff: apply to the base commit with `git apply kept_fixes.diff`
- held_for_review.diff: apply after the kept diff; review before using
- testing_handoff.json, ranked_issues.json, run.log, console_output.txt: the tool's own output

Not tested: a real model, Docker.
