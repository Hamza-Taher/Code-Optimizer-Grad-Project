# Optimization summary

No change was kept (3 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `usaddress/__init__.py:tokenFeatures` | prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `usaddress/__init__.py:tokenize` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `usaddress/__init__.py:trailingZeros` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `usaddress/__init__.py:parse` | 7.3% | 4964 | no known slow pattern |
| `usaddress/__init__.py:tokenFeatures` | 2.9% | 26791 | tried |
| `usaddress/__init__.py:tokens2features` | 0.8% | 4964 | no known slow pattern |
| `usaddress/__init__.py:tokenize` | 0.7% | 4996 | tried |
| `usaddress/__init__.py:digits` | 0.6% | 26791 | no known slow pattern |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `parse_scripts/parse.py:osmNaturalToTraining`: look up in the dict `osm_tags_to_addr_tags` itself instead of in a list of its keys
- `parse_scripts/parse.py:osmSyntheticToTraining`: look up in the dict `address` itself instead of in a list of its keys
