# Optimization summary

No change was kept (1 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `src/jinja2/loaders.py:FileSystemLoader.get_source` | collect the items in a list instead of a generator | no measurable speedup |

1 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `src/jinja2/lexer.py:TokenStream.__next__` | 7.8% | 24727 | no known slow pattern |
| `src/jinja2/lexer.py:Lexer.tokeniter` | 5.9% | 38155 | no known slow pattern |
| `src/jinja2/environment.py:Environment._compile` | 5.1% | 1086 | no known slow pattern |
| `src/jinja2/nodes.py:Node.iter_child_nodes` | 4.8% | 220019 | no known slow pattern |
| `src/jinja2/nodes.py:Node.iter_fields` | 2.6% | 369111 | no known slow pattern |
| `src/jinja2/parser.py:Parser.subparse` | 2.4% | 2779 | no known slow pattern |
| `src/jinja2/utils.py:generate_lorem_ipsum` | 2.4% | 152 | no known slow pattern |
| `src/jinja2/lexer.py:TokenStream.expect` | 2.3% | 7198 | no known slow pattern |
| `src/jinja2/parser.py:Parser.parse_primary` | 1.8% | 5333 | no known slow pattern |
| `src/jinja2/environment.py:Template.render` | 1.8% | 942 | no known slow pattern |
| `src/jinja2/nodes.py:Node.__init__` | 1.7% | 18890 | no known slow pattern |
| `src/jinja2/nodes.py:Node.set_environment` | 1.6% | 1159 | no known slow pattern |
| `src/jinja2/visitor.py:NodeVisitor.visit` | 1.5% | 69591 | no known slow pattern |
| `src/jinja2/nodes.py:Node.find_all` | 1.3% | 56341 | no known slow pattern |
| `src/jinja2/visitor.py:NodeVisitor.get_visitor` | 1.1% | 69591 | no known slow pattern |
