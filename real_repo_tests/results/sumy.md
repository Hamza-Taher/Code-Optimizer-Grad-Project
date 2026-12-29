# Optimization summary

No change was kept (0 hotspots tried).


## Warnings

- 2 test(s) are skipped on this machine, so they check nothing
- 103 test(s) did not pass reliably on the original code and are ignored
- 13 test file(s) could not be loaded: tests/test_html_parser.py, tests/test_models/test_dom.py, tests/test_summarizers/test_edmundson.py, tests/test_summarizers/test_kl.py, tests/test_summarizers/test_lex_rank.py

## Slow functions without an automatic fix

- `sumy/nlp/tokenizers.py:Tokenizer._get_sentence_tokenizer`
- `sumy/__main__.py:handle_arguments`
- `sumy/nlp/tokenizers.py:Tokenizer.__init__`
- `sumy/summarizers/_summarizer.py:AbstractSummarizer.normalize_word`
