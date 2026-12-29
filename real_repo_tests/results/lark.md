# Optimization summary

No change was kept (1 hotspots tried).


## Warnings

- 148 test(s) are skipped on this machine, so they check nothing

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `lark/parsers/xearley.py:Parser._parse.<locals>.scan` | collect the items in a list instead of a generator | no measurable speedup |

6 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `lark/parsers/grammar_analysis.py:calculate_sets` | 23.1% | 1489 | no known slow pattern |
| `lark/grammar.py:Symbol.__hash__` | 14.2% | 14311194 | no known slow pattern |
| `lark/parsers/lalr_parser_state.py:ParserState.feed_token` | 4.2% | 124067 | no known slow pattern |
| `lark/tree.py:Tree.iter_subtrees` | 4.0% | 71296 | no known slow pattern |
| `lark/parsers/earley_forest.py:ForestVisitor.visit` | 3.9% | 1281 | no known slow pattern |
| `lark/visitors.py:Transformer._call_userfunc` | 2.1% | 264114 | no known slow pattern |
| `lark/parsers/earley.py:Parser.predict_and_complete` | 1.6% | 15174 | no known slow pattern |
| `lark/parse_tree_builder.py:PropagatePositions.__call__` | 1.2% | 36362 | no known slow pattern |
| `lark/lexer.py:Scanner.match` | 1.2% | 155677 | no known slow pattern |
| `lark/lexer.py:BasicLexer.next_token` | 1.0% | 132644 | no known slow pattern |
| `lark/parsers/earley_forest.py:SymbolNode.children` | 0.9% | 70983 | no known slow pattern |
| `lark/grammar.py:Symbol.__eq__` | 0.9% | 246113 | no known slow pattern |
| `lark/visitors.py:Transformer._transform_children` | 0.8% | 478750 | no known slow pattern |
| `lark/visitors.py:Transformer_NonRecursive.transform` | 0.8% | 7023 | no known slow pattern |
| `lark/visitors.py:Transformer_InPlace.transform` | 0.7% | 18079 | no known slow pattern |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `lark/parse_tree_builder.py:AmbiguousExpander.__call__`: look up in a set instead of scanning the list `ambiguous`
- `lark/visitors.py:CollapseAmbiguities._ambig`: join the lists in one pass instead of with `sum`
