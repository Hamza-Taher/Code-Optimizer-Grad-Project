# Optimization summary

No change was kept (4 hotspots tried).


## Warnings

- 113 test(s) are skipped on this machine, so they check nothing
- 1 test file(s) could not be loaded: tests/test_syntax/extensions/test_md_in_html.py::TestSuite

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `markdown/extensions/toc.py:slugify` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `markdown/extensions/toc.py:unique` | look up in a set instead of scanning the list `ids` | no measurable speedup |
| `markdown/preprocessors.py:NormalizeWhitespace.run` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `markdown/extensions/md_in_html.py:HTMLExtractorExtra.handle_endtag` | use a deque for the queue `last` | no measurable speedup |

2 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `markdown/treeprocessors.py:InlineProcessor.__applyPattern` | 20.3% | 1531085 | no known slow pattern |
| `markdown/util.py:Registry.__getitem__` | 6.0% | 1657878 | not tried |
| `markdown/serializers.py:_serialize_html` | 5.0% | 11599 | no known slow pattern |
| `markdown/treeprocessors.py:InlineProcessor.__handleInline` | 3.8% | 107147 | no known slow pattern |
| `markdown/inlinepatterns.py:LinkInlineProcessor._findBracketEnds` | 2.9% | 145942 | no known slow pattern |
| `markdown/inlinepatterns.py:LinkInlineProcessor.getText` | 2.8% | 271011 | no known slow pattern |
| `markdown/treeprocessors.py:InlineProcessor.__processPlaceholders` | 2.6% | 127738 | no known slow pattern |
| `markdown/htmlparser.py:HTMLExtractor.handle_data` | 2.2% | 608843 | no known slow pattern |
| `markdown/treeprocessors.py:InlineProcessor.run` | 2.1% | 1359 | no known slow pattern |
| `markdown/blockprocessors.py:HRProcessor.test` | 1.6% | 14886 | no known slow pattern |
| `markdown/inlinepatterns.py:LinkInlineProcessor.getLink` | 1.4% | 80398 | no known slow pattern |
| `markdown/core.py:Markdown.is_block_level` | 1.3% | 249982 | no known slow pattern |
| `markdown/htmlparser.py:HTMLExtractor.check_for_whole_start_tag` | 1.3% | 166509 | no known slow pattern |
| `markdown/inlinepatterns.py:DelimiterProcessor._handle_match` | 1.2% | 10787 | no known slow pattern |
| `markdown/inlinepatterns.py:BacktickInlineProcessor.handleMatch` | 1.0% | 40554 | no known slow pattern |
