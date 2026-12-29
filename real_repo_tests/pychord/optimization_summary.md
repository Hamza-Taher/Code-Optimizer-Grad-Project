# Optimization summary

1 of 3 hotspots improved. All 115 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `pychord/quality.py`: `_parse_interval` | 1.69x (1.34 to 1.86) | remember results of `_parse_interval`, which depend only on its arguments |

Time inside all tests: 0.656 s before, 0.508 s after. This also depends on how busy the computer was, so it does not measure the changes.

## Check before merging

The tests agree with these, but they cannot be proven from the code:

- `_parse_interval` is called with the same arguments again in real use, as it is in the tests; the cache keeps up to 1024 results in memory

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `pychord/quality.py:Quality.components` | collect the items in a list instead of a generator | no measurable speedup |
| `pychord/quality.py:_degree` | remember results of `_degree`, which depend only on its arguments | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `pychord/quality.py:Quality.components` | 24.8% | 12552 | tried |
| `pychord/quality.py:_parse_interval` | 13.8% | 90751 | improved |
| `pychord/quality.py:_apply_modifiers` | 6.8% | 2374 | no known slow pattern |
| `pychord/quality.py:_get_interval_pitch` | 4.0% | 61819 | no known slow pattern |
| `pychord/analyzer.py:_can_omit` | 2.5% | 4444 | no known slow pattern |
| `pychord/quality.py:_degree` | 2.0% | 36950 | tried |
| `pychord/quality.py:_tokenize_modifiers` | 1.8% | 2374 | no known slow pattern |
| `pychord/quality.py:QualityManager._parse_quality` | 1.3% | 2362 | no known slow pattern |
| `pychord/quality.py:Quality.__init__` | 1.1% | 6828 | no known slow pattern |
| `pychord/quality.py:QualityManager.get_quality` | 0.6% | 2498 | no known slow pattern |
| `pychord/quality.py:QualityManager.find_quality_from_components` | 0.6% | 188 | no known slow pattern |
| `pychord/chord.py:Chord.__eq__` | 0.5% | 115 | not tried |

## Patch

```diff
--- a/pychord/quality.py
+++ b/pychord/quality.py
@@ -292,6 +292,7 @@
     return value
 
 
+@functools.lru_cache(maxsize=1024, typed=True)
 def _parse_interval(interval: str) -> tuple[str, int]:
     m = re.fullmatch(r"([b#]*)([1-9]\d*)", interval)
     if not m:
```
