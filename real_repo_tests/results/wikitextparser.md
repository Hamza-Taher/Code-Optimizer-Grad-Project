# Optimization summary

No change was kept (0 hotspots tried).


## Warnings

- 12 test(s) are skipped on this machine, so they check nothing

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `wikitextparser/_wikitext.py:WikiText.get_tags` | 6.5% | 156 | no known slow pattern |
| `wikitextparser/_spans.py:_parse_sub_spans` | 6.1% | 2019 | no known slow pattern |
| `wikitextparser/_spans.py:extract_tag_extensions` | 1.2% | 1849 | no known slow pattern |
| `wikitextparser/_spans.py:parse_to_spans` | 0.7% | 1671 | no known slow pattern |
| `wikitextparser/_argument.py:SubWikiTextWithArgs.arguments` | 0.5% | 410 | not tried |
