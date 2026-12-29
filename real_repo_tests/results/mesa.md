# Optimization summary

No change was kept (5 hotspots tried).


## Warnings

- 2 test(s) are skipped on this machine, so they check nothing
- 12 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `mesa/visualization/backends/altair_backend.py:AltairBackend.collect_agent_data` | build the constant `marker_to_shape_map` once instead of on every call | no measurable speedup |
| `mesa/examples/advanced/epstein_civil_violence/agents.py:Cop.step` | build `active_neighbors` with a list comprehension | no measurable speedup |
| `mesa/experimental/data_collection/recording_policy.py:find_grid_time` | remember results of `find_grid_time`, which depend only on its arguments | no measurable speedup |
| `mesa/experimental/scenarios/scenario.py:Scenario._fill_parameters` | look up in a set instead of scanning the list `accepted` | no measurable speedup |
| `mesa/visualization/space_drawers.py:_pop_line_mark_kwargs` | look up in a set instead of scanning the list `line_options`; look up in a set instead of scanning the list `kwargs` | no measurable speedup |

3 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `mesa/discrete_space/grid.py:Grid._connect_single_cell_nd` | 1.7% | 14137 | no known slow pattern |
| `mesa/examples/advanced/epstein_civil_violence/agents.py:Citizen.update_estimated_arrest_probability` | 1.6% | 68369 | no known slow pattern |
| `mesa/examples/advanced/epstein_civil_violence/agents.py:EpsteinAgent.move` | 1.1% | 73636 | no known slow pattern |
| `mesa/experimental/data_collection/snapshot.py:_array_from_python` | 0.9% | 121315 | no known slow pattern |
| `mesa/discrete_space/cell_collection.py:CellCollection.agents` | 0.8% | 178921 | no known slow pattern |
| `mesa/discrete_space/cell.py:Cell.is_empty` | 0.6% | 8071361 | no known slow pattern |
