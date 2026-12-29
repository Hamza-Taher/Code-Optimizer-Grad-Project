# Optimization summary

No change was kept (3 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `automata/fa/nfa.py:NFA.from_regex` | look up in a set instead of scanning the list `regex` | no measurable speedup |
| `automata/tm/mntm.py:MNTM._get_next_configuration` | collect the items in a list instead of a generator | no measurable speedup |
| `automata/tm/mntm.py:MNTM._read_current_tape_symbols` | collect the items in a list instead of a generator | no measurable speedup |

3 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `automata/base/utils.py:freeze_value` | 10.9% | 632568 | no known slow pattern |
| `automata/fa/dfa.py:DFA._expand_dfa` | 6.8% | 3412 | no known slow pattern |
| `automata/fa/dfa.py:DFA._cross_product.<locals>.expand_state_fn` | 6.7% | 393821 | no known slow pattern |
| `automata/fa/dfa.py:DFA._minify` | 5.5% | 4053 | no known slow pattern |
| `automata/fa/dfa.py:DFA.from_finite_language.<locals>.add_to_trie` | 5.1% | 5334 | no known slow pattern |
| `automata/tm/mntm.py:MNTM._get_next_configuration` | 4.2% | 20244 | tried |
| `automata/fa/dfa.py:DFA._bfs_edges` | 3.9% | 265446 | no known slow pattern |
| `automata/base/utils.py:PartitionRefinement.refine` | 3.9% | 20671 | no known slow pattern |
| `automata/fa/dfa.py:DFA.from_substring` | 3.7% | 2513 | no known slow pattern |
| `automata/fa/dfa.py:DFA.from_substrings` | 3.1% | 4 | no known slow pattern |
| `automata/fa/gnfa.py:GNFA.to_regex` | 2.8% | 1010 | no known slow pattern |
| `automata/fa/dfa.py:DFA._populate_word_cache_up_to_len` | 2.4% | 315 | no known slow pattern |
| `automata/base/utils.py:get_reachable_nodes` | 1.9% | 11450 | no known slow pattern |
| `automata/tm/tape.py:TMTape.__init__` | 1.7% | 121986 | no known slow pattern |
| `automata/fa/dfa.py:DFA._validate_transitions` | 1.4% | 139065 | no known slow pattern |
