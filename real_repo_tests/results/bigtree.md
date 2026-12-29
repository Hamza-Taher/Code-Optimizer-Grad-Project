# Optimization summary

No change was kept (2 hotspots tried).


## Warnings

- 12 test(s) are skipped on this machine, so they check nothing
- 49 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `bigtree/tree/modify.py:copy_or_shift_logic` | let `all` stop at the first answer instead of building a list; let `all` stop at the first answer instead of building a list | no measurable speedup |
| `bigtree/tree/modify.py:replace_logic` | let `all` stop at the first answer instead of building a list; let `all` stop at the first answer instead of building a list | no measurable speedup |

1 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `bigtree/node/basenode.py:BaseNode.__check_parent_loop` | 2.7% | 17425 | no known slow pattern |
| `bigtree/node/basenode.py:BaseNode.ancestors` | 0.9% | 559796 | no known slow pattern |
| `bigtree/utils/iterators.py:preorder_iter` | 0.5% | 74021 | no known slow pattern |
