# Optimization summary

No change was kept (2 hotspots tried).


## Warnings

- 4 test(s) are skipped on this machine, so they check nothing

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `textstat/backend/counts/_count_syllables.py:count_syllables` | collect the items in a list instead of a generator | no measurable speedup |
| `textstat/backend/selections/_list_words.py:list_words` | prepare the regular expression once instead of looking it up on every call | a change could not be timed: a test failed while being timed |
