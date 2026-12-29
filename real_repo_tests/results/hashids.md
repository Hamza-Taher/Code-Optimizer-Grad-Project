# Optimization summary

No change was kept (1 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `hashids.py:Hashids.__init__` | look up in a set instead of scanning the list `alphabet`; look up in a set instead of scanning the list `separators`; collect the items in a list instead of a generator | no measurable speedup |

2 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `hashids.py:_reorder` | 10.4% | 767 | no known slow pattern |
| `hashids.py:Hashids.__init__` | 3.6% | 66 | tried |
| `hashids.py:_encode` | 1.2% | 152 | not tried |
| `hashids.py:Hashids.encode` | 0.6% | 159 | no known slow pattern |
| `hashids.py:_deprecated.<locals>.with_warning` | 0.6% | 77 | no known slow pattern |
