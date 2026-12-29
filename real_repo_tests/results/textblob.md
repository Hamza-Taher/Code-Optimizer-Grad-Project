# Optimization summary

No change was kept (0 hotspots tried).


## Warnings

- 1 test(s) are skipped on this machine, so they check nothing
- 53 test(s) did not pass reliably on the original code and are ignored
- 1 test file(s) could not be loaded: tests/test_blob.py

1 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `src/textblob/_text.py:Lexicon.load` | 36.3% | 1 | not tried |
| `src/textblob/classifiers.py:_get_words_from_dataset` | 23.4% | 34 | not tried |
| `src/textblob/_text.py:_read` | 13.7% | 94119 | not tried |
| `src/textblob/_text.py:decode_string` | 8.0% | 94137 | not tried |
| `src/textblob/_text.py:Sentiment.load` | 3.1% | 1 | no known slow pattern |
| `src/textblob/_text.py:avg` | 1.1% | 16296 | no known slow pattern |
| `src/textblob/en/inflect.py:pluralize` | 0.8% | 162 | not tried |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `src/textblob/en/inflect.py:singularize`: look up in the dict `custom` itself instead of in a list of its keys
