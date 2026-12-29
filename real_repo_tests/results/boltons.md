# Optimization summary

No change was kept (1 hotspots tried).


## Warnings

- 1 test(s) are skipped on this machine, so they check nothing
- 1 test(s) did not pass reliably on the original code and are ignored

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `boltons/listutils.py:BarrelList._translate_index` | loop over `lists` directly instead of by index | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `boltons/iterutils.py:GUIDerator.reseed` | 15.1% | 10003 | no known slow pattern |
| `boltons/listutils.py:BarrelList.__len__` | 2.9% | 75958 | no known slow pattern |
| `boltons/listutils.py:BarrelList._cur_size_limit` | 2.5% | 34903 | no known slow pattern |
| `boltons/listutils.py:BarrelList.insert` | 2.3% | 11230 | no known slow pattern |
| `boltons/iterutils.py:SequentialGUIDerator.reseed` | 1.7% | 10001 | no known slow pattern |
| `boltons/socketutils.py:BufferedSocket.recv_until` | 1.1% | 4059 | no known slow pattern |
| `boltons/listutils.py:BarrelList.pop` | 1.1% | 23311 | no known slow pattern |
| `boltons/socketutils.py:BufferedSocket.recv_size` | 1.1% | 4033 | no known slow pattern |
| `boltons/cacheutils.py:MinIDMap._clean` | 1.0% | 900 | no known slow pattern |
| `boltons/listutils.py:BarrelList._translate_index` | 1.0% | 33613 | tried |
| `boltons/gcutils.py:get_all` | 0.9% | 4 | no known slow pattern |
| `boltons/socketutils.py:BufferedSocket.recv` | 0.7% | 4014 | no known slow pattern |
| `boltons/setutils.py:IndexedSet.update` | 0.7% | 13139 | no known slow pattern |
| `boltons/socketutils.py:BufferedSocket.send` | 0.7% | 4017 | no known slow pattern |
| `boltons/fileutils.py:rotate_file` | 0.7% | 7 | no known slow pattern |
