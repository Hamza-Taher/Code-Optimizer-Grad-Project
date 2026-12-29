# Optimization summary

No change was kept (6 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `cron_descriptor/ExpressionParser.py:ExpressionParser.normalize_expression` | prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `cron_descriptor/ExpressionDescriptor.py:ExpressionDescriptor.get_segment_description` | look up in a set instead of scanning the list `expression` | no measurable speedup |
| `cron_descriptor/ExpressionDescriptor.py:ExpressionDescriptor.get_time_of_day_description` | look up in a set instead of scanning the list `minute_expression`; look up in a set instead of scanning the list `hour_expression`; look up in a set instead of scanning the list `seconds_expression` | no measurable speedup |
| `cron_descriptor/ExpressionParser.py:ExpressionParser._normalize_list` | prepare the regular expression once instead of looking it up on every call; collect the items in a list instead of a generator | no measurable speedup |
| `cron_descriptor/ExpressionParser.py:ExpressionParser._normalize_day_of_week_steps` | prepare the regular expression once instead of looking it up on every call | no measurable speedup |
| `cron_descriptor/ExpressionDescriptor.py:ExpressionDescriptor.get_day_of_week_description` | build the constant `keys` once instead of on every call; prepare the regular expression once instead of looking it up on every call; prepare the regular expression once instead of looking it up on every call | no measurable speedup |

4 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `cron_descriptor/ExpressionParser.py:ExpressionParser.normalize_expression` | 1.2% | 2491 | tried |
| `cron_descriptor/GetText.py:GetText.load_locale` | 1.0% | 2506 | no known slow pattern |
