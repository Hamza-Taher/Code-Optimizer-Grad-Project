# Optimization summary

No change was kept (2 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `lexrank/utils/text.py:clean_text` | look up in a set instead of scanning the list `allowed_chars`; collect the items in a list instead of a generator | no measurable speedup |
| `lexrank/utils/text.py:contains_numbers` | return from a plain loop instead of a generator | no measurable speedup |

2 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `lexrank/utils/text.py:clean_text` | 12.5% | 191915 | tried |
| `lexrank/utils/text.py:tokenize` | 8.4% | 5011 | no known slow pattern |
| `lexrank/utils/text.py:contains_numbers` | 7.7% | 187055 | tried |
| `lexrank/lexrank.py:LexRank._calculate_idf` | 3.7% | 5 | not tried |
| `lexrank/utils/text.py:contains_letters` | 3.2% | 192312 | not tried |
| `lexrank/utils/text.py:separate_punctuation` | 2.2% | 191915 | no known slow pattern |
| `lexrank/utils/text.py:filter_words` | 2.0% | 191915 | no known slow pattern |
| `lexrank/algorithms/power_method.py:_power_method` | 1.2% | 309 | no known slow pattern |
