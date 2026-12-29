# Optimization summary

No change was kept (10 hotspots tried).


## Warnings

- 2 test(s) did not pass reliably on the original code and are ignored

## Slow functions without an automatic fix

- `src/mistune/core.py:BaseRenderer.render_tokens`
- `src/mistune/markdown.py:Markdown.render_state`
- `src/mistune/markdown.py:Markdown.parse`
- `src/mistune/inline_parser.py:InlineParser.render`
- `src/mistune/markdown.py:Markdown.__call__`
- `src/mistune/markdown.py:Markdown._iter_render`
- `src/mistune/inline_parser.py:InlineParser.parse`
- `src/mistune/core.py:BaseRenderer.iter_tokens`
- `src/mistune/core.py:BaseRenderer.__call__`
- `src/mistune/inline_parser.py:InlineParser.__call__`
- `src/mistune/helpers.py:_parse_link_href`
- `src/mistune/_inline/links.py:_close_bracket`
- `src/mistune/_inline/delimiters.py:DelimiterScanner.find`
- `src/mistune/core.py:Parser.parse_method`
- `src/mistune/_inline/emphasis.py:finalize_emphasis_tokens`
