# Optimization summary

No change was kept (1 hotspots tried).


## Warnings

- the project is not pip-installable; running it from its folder instead
- 13 test file(s) could not be loaded: pyeda/boolalg/test/test_bdd.py, pyeda/boolalg/test/test_bfarray.py, pyeda/boolalg/test/test_boolfunc.py, pyeda/boolalg/test/test_espresso.py, pyeda/boolalg/test/test_expr.py

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `pyeda/parsing/lex.py:RegexLexer._compile_rules` | collect the items in a list instead of a generator | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `pyeda/parsing/lex.py:RegexLexer.__next__` | 6.8% | 182 | no known slow pattern |
| `pyeda/parsing/dimacs.py:_expect_token` | 6.8% | 141 | no known slow pattern |
| `pyeda/parsing/lex.py:RegexLexer._iter_tokens` | 4.2% | 143 | no known slow pattern |
| `pyeda/parsing/lex.py:RegexLexer._compile_rules` | 2.9% | 18 | tried |
| `pyeda/parsing/lex.py:RegexLexer.peek_token` | 1.1% | 24 | no known slow pattern |
| `pyeda/parsing/dimacs.py:_clauses` | 0.9% | 17 | no known slow pattern |
| `pyeda/parsing/dimacs.py:_formulas` | 0.6% | 24 | no known slow pattern |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `pyeda/boolalg/bdd.py:BinaryDecisionDiagram.inputs`: track the items of `inputs_` in a set for fast lookups
