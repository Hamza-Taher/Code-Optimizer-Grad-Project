# Optimization summary

No change was kept (7 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `pyformlang/regular_expression/regex_reader.py:_pre_process_regex` | prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `pyformlang/regular_expression/regex_reader.py:RegexReader._setup_balanced_regex` | collect the items in a list instead of a generator | no measurable speedup |
| `pyformlang/regular_expression/regex_objects.py:to_node` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `pyformlang/cfg/cfg.py:CFG.remove_useless_symbols` | look up in a set instead of scanning the list `reachables`; look up in a set instead of scanning the list `generating` | no measurable speedup |
| `pyformlang/finite_automaton/deterministic_finite_automaton.py:DeterministicFiniteAutomaton.minimize` | look up in a set instead of scanning the list `states`; collect the items in a list instead of a generator | no measurable speedup |
| `pyformlang/indexed_grammar/indexed_grammar.py:IndexedGrammar.remove_useless_rules` | look up in a set instead of scanning the list `generating`; look up in a set instead of scanning the list `reachables`; look up in a set instead of scanning the list `generating`; look up in a set instead of scanning the list `reachables`; look up in a set instead of scanning the list `generating`; look up in a set instead of scanning the list `reachables` | no measurable speedup |
| `pyformlang/cfg/llone_parser.py:LLOneParser.get_llone_parsing_table` | look up in a set instead of scanning the list `nullables` | no measurable speedup |

3 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `pyformlang/finite_automaton/nondeterministic_transition_function.py:NondeterministicTransitionFunction.__call__` | 12.2% | 550929 | no known slow pattern |
| `pyformlang/finite_automaton/epsilon_nfa.py:EpsilonNFA.eclose` | 11.5% | 7438 | no known slow pattern |
| `pyformlang/regular_expression/regex_reader.py:RegexReader._get_parenthesis_depths` | 5.9% | 8420 | no known slow pattern |
| `pyformlang/regular_expression/regex_reader.py:_pre_process_regex` | 3.8% | 28887 | tried |
| `pyformlang/finite_automaton/epsilon.py:Epsilon.__init__` | 3.2% | 627110 | no known slow pattern |
| `pyformlang/indexed_grammar/rules.py:Rules.__init__` | 3.2% | 113 | no known slow pattern |
| `pyformlang/finite_automaton/state.py:State.__hash__` | 2.8% | 2884175 | no known slow pattern |
| `pyformlang/finite_automaton/epsilon.py:Epsilon.__hash__` | 2.7% | 855617 | no known slow pattern |
| `pyformlang/regular_expression/regex_reader.py:_get_regex_componants` | 2.5% | 28887 | no known slow pattern |
| `pyformlang/regular_expression/regex_reader.py:RegexReader._setup_balanced_regex` | 2.4% | 14362 | tried |
| `pyformlang/cfg/recursive_decent_parser.py:RecursiveDecentParser._match` | 2.4% | 234134 | no known slow pattern |
| `pyformlang/pda/cfg_variable_converter.py:CFGVariableConverter.is_valid_and_get` | 2.3% | 193245 | no known slow pattern |
| `pyformlang/finite_automaton/finite_automaton.py:FiniteAutomaton.add_transition` | 2.3% | 66197 | no known slow pattern |
| `pyformlang/finite_automaton/epsilon.py:Epsilon.__eq__` | 2.1% | 692714 | no known slow pattern |
| `pyformlang/indexed_grammar/duplication_rule.py:DuplicationRule.__eq__` | 1.7% | 461221 | no known slow pattern |
