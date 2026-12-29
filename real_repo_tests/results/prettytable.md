# Optimization summary

No change was kept (3 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `src/prettytable/prettytable.py:_get_size` | collect the items in a list instead of a generator | no measurable speedup |
| `src/prettytable/prettytable.py:PrettyTable._stringify_row` | collect the items in a list instead of a generator | no measurable speedup |
| `src/prettytable/prettytable.py:PrettyTable._compute_widths` | collect the items in a list instead of a generator | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `src/prettytable/prettytable.py:_get_size` | 8.4% | 349 | tried |
| `src/prettytable/prettytable.py:PrettyTable._stringify_row` | 4.6% | 1501 | tried |
| `src/prettytable/prettytable.py:PrettyTable._get_options` | 4.5% | 728 | no known slow pattern |
| `src/prettytable/prettytable.py:PrettyTable._column_specific_args` | 2.4% | 992 | no known slow pattern |
| `src/prettytable/prettytable.py:PrettyTable._format_value` | 1.7% | 6306 | no known slow pattern |
| `src/prettytable/prettytable.py:PrettyTable._compute_widths` | 1.7% | 636 | tried |
| `src/prettytable/prettytable.py:PrettyTable._stringify_hrule` | 1.5% | 1981 | no known slow pattern |
| `src/prettytable/prettytable.py:PrettyTable.__init__` | 1.3% | 501 | no known slow pattern |
| `src/prettytable/prettytable.py:PrettyTable.get_string` | 0.9% | 641 | no known slow pattern |
| `src/prettytable/prettytable.py:PrettyTable._stringify_header` | 0.8% | 623 | no known slow pattern |
| `src/prettytable/prettytable.py:PrettyTable._justify` | 0.8% | 7014 | not tried |
| `src/prettytable/prettytable.py:ObservableDict.__setitem__` | 0.6% | 3817 | not tried |
