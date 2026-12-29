# Optimization summary

1 of 6 hotspots improved. All 362 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `chess/syzygy.py`: `normalize_tablename` | 1.29x (1.21 to 1.40) | remember results of `normalize_tablename`, which depend only on its arguments |

Time inside all tests: 7.662 s before, 7.248 s after. This also depends on how busy the computer was, so it does not measure the changes.

## Check before merging

The tests agree with these, but they cannot be proven from the code:

- `normalize_tablename` is called with the same arguments again in real use, as it is in the tests; the cache keeps up to 1024 results in memory

## Warnings

- 25 test(s) are skipped on this machine, so they check nothing

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `chess/polyglot.py:MemoryMappedReader.__contains__` | return from a plain loop instead of a generator | no measurable speedup |
| `chess/syzygy.py:Tablebase.add_directory` | collect the items in a list instead of a generator | no measurable speedup |
| `chess/chesstb.py:_exists_case_exact` | return from a plain loop instead of a generator | no measurable speedup |
| `chess/__init__.py:BaseBoard.chess960_pos` | build the constant `n0s` once instead of on every call | no measurable speedup |
| `chess/svg.py:board` | collect the items in a list instead of a generator | no measurable speedup |

1 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `chess/polyglot.py:MemoryMappedReader.__contains__` | 33.3% | 92954 | tried |
| `chess/polyglot.py:MemoryMappedReader.bisect_key_left` | 19.0% | 93004 | no known slow pattern |
| `chess/polyglot.py:MemoryMappedReader.__len__` | 10.5% | 186021 | no known slow pattern |
| `chess/polyglot.py:MemoryMappedReader.find_all` | 7.4% | 113832 | no known slow pattern |
| `chess/polyglot.py:MemoryMappedReader.__getitem__` | 7.1% | 299754 | no known slow pattern |
| `chess/syzygy.py:all_dependencies` | 7.0% | 10458 | no known slow pattern |
| `chess/syzygy.py:normalize_tablename` | 5.2% | 73286 | improved |
| `chess/__init__.py:Move.from_packed` | 2.4% | 131080 | no known slow pattern |
| `chess/syzygy.py:_Table.decompress_pairs` | 2.3% | 1522 | no known slow pattern |
| `chess/chesstb.py:_lz4_decompress_block_python` | 2.2% | 8 | no known slow pattern |
| `chess/__init__.py:Board.push` | 2.2% | 28312 | no known slow pattern |
| `chess/syzygy.py:_dependencies` | 1.2% | 81209 | no known slow pattern |
| `chess/syzygy.py:_Table.calc_symlen` | 1.1% | 127303 | no known slow pattern |
| `chess/syzygy.py:_Table.read_uint16` | 1.1% | 178604 | no known slow pattern |
| `chess/syzygy.py:Tablebase.add_directory` | 1.0% | 10 | tried |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `chess/__init__.py:BaseBoard._set_chess960_pos`: look up in a set instead of scanning the list `used`

## Patch

```diff
--- a/chess/syzygy.py
+++ b/chess/syzygy.py
@@ -1,4 +1,5 @@
 from __future__ import annotations
+import functools
 
 import collections
 import math
@@ -396,6 +397,7 @@
     return all_dependencies(targets, one_king=one_king)
 
 
+@functools.lru_cache(maxsize=1024, typed=True)
 def normalize_tablename(name: str, *, mirror: bool = False) -> str:
     w, b = name.split("v", 1)
     w = "".join(sorted(w, key=_PCHR.index))
```
