# Optimization summary

No change was kept (2 hotspots tried).


## Warnings

- 16 test(s) are skipped on this machine, so they check nothing

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `inflect/__init__.py:engine.enword` | collect the items in a list instead of a generator | no measurable speedup |
| `inflect/__init__.py:engine._pl_check_plurals_N` | collect the items in a list instead of a generator | no measurable speedup |

1 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `inflect/__init__.py:engine._plnoun` | 7.9% | 7513 | no known slow pattern |
| `inflect/__init__.py:engine.postprocess` | 2.7% | 10534 | no known slow pattern |
| `inflect/__init__.py:engine._sinoun` | 1.8% | 1615 | no known slow pattern |
| `inflect/__init__.py:engine.partition_word` | 1.3% | 10546 | no known slow pattern |
| `inflect/__init__.py:engine._pl_special_verb` | 1.2% | 3233 | no known slow pattern |
| `inflect/__init__.py:Words.__init__` | 0.9% | 12487 | no known slow pattern |
| `inflect/_types.py:_WordMeta.__instancecheck__` | 0.9% | 33009 | no known slow pattern |
| `inflect/__init__.py:engine._recase` | 0.6% | 11177 | no known slow pattern |
| `inflect/__init__.py:engine._handle_prepositional_phrase` | 0.5% | 9095 | not tried |
