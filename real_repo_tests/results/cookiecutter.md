# Optimization summary

No change was kept (1 hotspots tried).


## Warnings

- 6 test(s) are skipped on this machine, so they check nothing

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `cookiecutter/vcs.py:clone` | look up in a set instead of scanning the list `output` | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `cookiecutter/generate.py:generate_file` | 1.4% | 116 | no known slow pattern |
