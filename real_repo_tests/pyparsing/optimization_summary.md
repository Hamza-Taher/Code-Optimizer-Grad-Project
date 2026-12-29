# Optimization summary

1 of 4 hotspots improved. All 2639 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `pyparsing/unicode.py`: `unicode_set._chars_for_ranges` | 1.10x (1.03 to 1.14) | collect the items in a list instead of a generator |

## Warnings

- 33 test(s) are skipped on this machine, so they check nothing
- 4 test(s) did not pass reliably on the original code and are ignored
- 1 test file(s) could not be loaded: tests/test_diagram.py

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `examples/inv_regex.py:count` | collect the items in a list instead of a generator | no measurable speedup |
| `pyparsing/util.py:make_compressed_re` | collect the items in a list instead of a generator | no measurable speedup |
| `pyparsing/unicode.py:unicode_set.identbodychars` | collect the items in a list instead of a generator | no measurable speedup |

6 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `pyparsing/core.py:ParserElement._parseNoCache` | 12.3% | 7971074 | no known slow pattern |
| `pyparsing/core.py:ParserElement._parseCache` | 8.8% | 3688473 | no known slow pattern |
| `pyparsing/util.py:_FifoCache.__init__.<locals>.set_` | 6.1% | 2574082 | no known slow pattern |
| `pyparsing/core.py:Regex.parseImpl` | 5.9% | 1006796 | no known slow pattern |
| `pyparsing/core.py:ParseElementEnhance.parseImpl` | 3.6% | 1971658 | no known slow pattern |
| `pyparsing/core.py:ParserElement.__hash__` | 3.2% | 9282429 | no known slow pattern |
| `pyparsing/util.py:_collapse_string_to_ranges` | 2.9% | 10848 | no known slow pattern |
| `pyparsing/util.py:_FifoCache.__init__.<locals>.get` | 2.7% | 2834123 | no known slow pattern |
| `pyparsing/core.py:And.parseImpl` | 2.4% | 1911382 | no known slow pattern |
| `pyparsing/core.py:ParserElement.preParse` | 2.3% | 4350644 | no known slow pattern |
| `pyparsing/results.py:ParseResults.__new__` | 2.1% | 2124542 | no known slow pattern |
| `pyparsing/util.py:_GroupConsecutive.__call__` | 1.7% | 6779933 | no known slow pattern |
| `examples/inv_regex.py:count` | 1.5% | 36 | tried |
| `pyparsing/core.py:ParserElement._skipIgnorables` | 1.4% | 510416 | no known slow pattern |
| `pyparsing/core.py:MatchFirst.parseImpl` | 1.3% | 464057 | no known slow pattern |

## Patch

```diff
--- a/pyparsing/unicode.py
+++ b/pyparsing/unicode.py
@@ -60,7 +60,7 @@
                 break
             for rr in getattr(cc, "_ranges", ()):
                 ret.extend(range(rr[0], rr[-1] + 1))
-        return sorted(chr(c) for c in set(ret))
+        return sorted([chr(c) for c in set(ret)])
 
     @_lazyclassproperty
     def printables(cls) -> str:
```
