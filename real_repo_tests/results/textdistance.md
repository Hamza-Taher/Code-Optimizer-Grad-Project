# Optimization summary

No change was kept (4 hotspots tried).


## Warnings

- 31 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `textdistance/algorithms/compression_based.py:BWTRLENCD._compress` | collect the items in a list instead of a generator | no measurable speedup |
| `textdistance/algorithms/phonetic.py:MRA._calc_mra` | collect the items in a list instead of a generator | no measurable speedup |
| `textdistance/algorithms/token_based.py:Bag.__call__` | collect the items in a list instead of a generator | no measurable speedup |
| `textdistance/algorithms/sequence_based.py:LCSSeq._recursive` | collect the items in a list instead of a generator | no measurable speedup |

4 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `textdistance/algorithms/compression_based.py:ArithNCD._compress` | 1.1% | 2117 | no known slow pattern |
| `textdistance/algorithms/compression_based.py:BZ2NCD._compress` | 1.0% | 5220 | no known slow pattern |
| `textdistance/algorithms/base.py:Base._ident` | 0.9% | 274523 | no known slow pattern |
| `textdistance/algorithms/phonetic.py:Editex.r_cost` | 0.5% | 47612 | no known slow pattern |
| `textdistance/algorithms/edit_based.py:DamerauLevenshtein._pure_python_restricted` | 0.5% | 14381 | no known slow pattern |
