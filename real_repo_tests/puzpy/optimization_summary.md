# Optimization summary

1 of 3 hotspots improved. All 118 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `puz.py`: `data_cksum` | 1.40x (1.37 to 1.58) | remember results of `data_cksum`, which depend only on its arguments |

Time inside all tests: 0.436 s before, 0.332 s after. This also depends on how busy the computer was, so it does not measure the changes.

## Check before merging

The tests agree with these, but they cannot be proven from the code:

- `data_cksum` is called with the same arguments again in real use, as it is in the tests; the cache keeps up to 1024 results in memory

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `puz.py:shift` | collect the items in a list instead of a generator | no measurable speedup |
| `puz.py:from_text_format` | collect the items in a list instead of a generator | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `puz.py:data_cksum` | 23.2% | 27123 | improved |
| `puz.py:is_blacksquare` | 4.0% | 50571 | no known slow pattern |
| `puz.py:read` | 3.7% | 85 | no known slow pattern |
| `puz.py:get_grid_numbering` | 2.7% | 41 | no known slow pattern |
| `puz.py:Puzzle.text_cksum` | 2.6% | 310 | no known slow pattern |
| `puz.py:Puzzle.encode` | 2.6% | 26721 | no known slow pattern |
| `puz.py:shift` | 1.5% | 52 | tried |
| `puz.py:PuzzleBuffer.read_until` | 1.3% | 9386 | no known slow pattern |
| `puz.py:PuzzleBuffer.seek_to` | 1.0% | 9491 | no known slow pattern |
| `puz_viewer.py:main` | 1.0% | 7 | no known slow pattern |
| `puz.py:Puzzle.load` | 1.0% | 105 | no known slow pattern |
| `puz.py:get_grid_numbering.<locals>.len_down` | 0.9% | 2484 | no known slow pattern |
| `puz.py:PuzzleBuffer.write_string` | 0.9% | 5313 | not tried |
| `puz.py:get_grid_numbering.<locals>.len_across` | 0.9% | 2384 | no known slow pattern |
| `puz.py:from_text_format` | 0.6% | 15 | tried |

## Patch

```diff
--- a/puz.py
+++ b/puz.py
@@ -1,4 +1,5 @@
 from __future__ import annotations  # for Python 3.9 and earlier
+import functools
 
 import importlib.metadata
 import string
@@ -1020,6 +1021,7 @@
 
 
 # helper functions for cksums and scrambling
+@functools.lru_cache(maxsize=1024, typed=True)
 def data_cksum(data: bytes, cksum: int = 0) -> int:
     for b in data:
         # right-shift one with wrap-around
```
