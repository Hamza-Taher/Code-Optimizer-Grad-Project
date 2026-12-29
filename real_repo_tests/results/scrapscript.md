# Optimization summary

No change was kept (2 hotspots tried).


## Warnings

- the project is not pip-installable; running it from its folder instead
- 5 test(s) are skipped on this machine, so they check nothing
- 33 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `scrapscript.py:Lexer._starts_operator` | return from a plain loop instead of a generator | no measurable speedup |
| `scrapscript.py:num_bytes_as_utf8` | remember results of `num_bytes_as_utf8`, which depend only on its arguments | no measurable speedup |

2 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `scrapscript.py:Peekable.__next__` | 48.8% | 82500 | no known slow pattern |
| `scrapscript.py:Peekable.peek` | 31.0% | 43022 | no known slow pattern |
| `scrapscript.py:parse_unary` | 18.6% | 21136 | no known slow pattern |
| `scrapscript.py:Lexer._starts_operator` | 4.8% | 21708 | tried |
| `scrapscript.py:Serializer.serialize` | 3.1% | 132704 | no known slow pattern |
| `scrapscript.py:Serializer._short` | 2.9% | 132133 | no known slow pattern |
| `scrapscript.py:Deserializer.read` | 2.8% | 507947 | no known slow pattern |
| `scrapscript.py:Deserializer._short` | 2.2% | 131127 | no known slow pattern |
| `scrapscript.py:Lexer.read_token` | 1.8% | 39482 | no known slow pattern |
| `scrapscript.py:Deserializer.parse` | 1.6% | 131134 | no known slow pattern |
| `scrapscript.py:Deserializer.read_tag` | 1.5% | 131134 | no known slow pattern |
| `scrapscript.py:Serializer.emit` | 1.5% | 264144 | no known slow pattern |
| `scrapscript.py:parse_binary` | 1.4% | 21136 | no known slow pattern |
| `scrapscript.py:free_in` | 1.4% | 52458 | no known slow pattern |
| `scrapscript.py:Lexer.read_char` | 1.3% | 106495 | no known slow pattern |
