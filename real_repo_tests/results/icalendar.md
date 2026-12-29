# Optimization summary

No change was kept (4 hotspots tried).


## Warnings

- the project is not pip-installable; running it from its folder instead
- 650 test(s) are skipped on this machine, so they check nothing
- 9 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `src/icalendar/parser/string.py:_escape_string` | remember results of `_escape_string`, which depend only on its arguments | no measurable speedup |
| `src/icalendar/parser/string.py:_unescape_string` | remember results of `_unescape_string`, which depend only on its arguments | no measurable speedup |
| `src/icalendar/prop/dt/list.py:vDDDLists.from_jcal` | build `dts` with a list comprehension | no measurable speedup |
| `src/icalendar/parser/xcal/base.py:XCalParser.ensure_tag_is_present` | look up in a set instead of scanning the list `tags` | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `src/icalendar/cal/timezone.py:Timezone.from_tzinfo` | 5.3% | 137 | no known slow pattern |
| `src/icalendar/caselessdict.py:CaselessDict.__getitem__` | 2.2% | 2906121 | no known slow pattern |
| `src/icalendar/cal/component.py:Component.__eq__` | 1.9% | 81089 | no known slow pattern |
| `src/icalendar/parser/parameter.py:Parameters.__init__` | 1.6% | 1272234 | no known slow pattern |
| `src/icalendar/parser/content_line.py:Contentline.raw_parts` | 1.3% | 285282 | no known slow pattern |
| `src/icalendar/parser_tools.py:to_unicode` | 1.3% | 6347815 | no known slow pattern |
| `src/icalendar/caselessdict.py:CaselessDict.__eq__` | 1.3% | 212295 | no known slow pattern |
| `src/icalendar/cal/component.py:Component.__repr__` | 1.3% | 80767 | no known slow pattern |
| `src/icalendar/caselessdict.py:CaselessDict.__init__` | 1.2% | 1384241 | no known slow pattern |
| `src/icalendar/prop/dt/base.py:TimeBase.__repr__` | 0.9% | 559051 | no known slow pattern |
| `src/icalendar/caselessdict.py:CaselessDict.__repr__` | 0.8% | 641359 | no known slow pattern |
| `src/icalendar/caselessdict.py:CaselessDict.get` | 0.8% | 1045685 | no known slow pattern |
| `src/icalendar/parser/string.py:_escape_char` | 0.8% | 377803 | no known slow pattern |
| `src/icalendar/parser/content_line.py:Contentlines.to_ical` | 0.6% | 1401 | no known slow pattern |
| `src/icalendar/parser/string.py:_foldline` | 0.6% | 39741 | no known slow pattern |
