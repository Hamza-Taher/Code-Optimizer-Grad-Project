# Optimization summary

No change was kept (2 hotspots tried).


## Warnings

- 8 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `fire/docstrings.py:_matches_section_title` | remember results of `_matches_section_title`, which depend only on its arguments | no measurable speedup |
| `fire/core.py:_IsSingleCharFlag` | prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call; remember results of `_IsSingleCharFlag`, which depend only on its arguments | no measurable speedup |

2 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `fire/docstrings.py:_matches_section_title` | 1.1% | 39394 | tried |
| `fire/docstrings.py:parse` | 1.0% | 1384 | no known slow pattern |
| `fire/docstrings.py:Namespace.__getattr__` | 0.9% | 142209 | no known slow pattern |
| `fire/docstrings.py:_create_line_info` | 0.6% | 2879 | no known slow pattern |
| `fire/docstrings.py:_consume_line` | 0.5% | 2879 | no known slow pattern |
