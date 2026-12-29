# Optimization summary

No change was kept (1 hotspots tried).


## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `treelib/tree.py:Tree.paths_to_leaves` | build `res` with a list comprehension | no measurable speedup |

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `treelib/tree.py:Tree.expand_tree` | 21.6% | 293960 | no known slow pattern |
| `treelib/tree.py:Tree.add_node` | 13.0% | 126768 | no known slow pattern |
| `treelib/node.py:Node.update_successors` | 10.5% | 126708 | no known slow pattern |
| `treelib/tree.py:Tree.__getitem__` | 3.8% | 916288 | no known slow pattern |
| `treelib/tree.py:Tree.create_node` | 3.4% | 126745 | no known slow pattern |
| `treelib/tree.py:Tree.__update_fpointer` | 3.0% | 127103 | no known slow pattern |
| `treelib/node.py:Node.successors` | 2.5% | 454026 | no known slow pattern |
| `treelib/node.py:Node.update_successors.<locals>._manipulator_append` | 2.3% | 126475 | no known slow pattern |
| `treelib/node.py:Node.__init__` | 2.2% | 126897 | no known slow pattern |
| `treelib/tree.py:Tree.__update_bpointer` | 1.7% | 126880 | no known slow pattern |
| `treelib/tree.py:Tree.to_dict` | 0.9% | 7138 | no known slow pattern |
| `treelib/node.py:Node.__lt__` | 0.9% | 90200 | no known slow pattern |
| `treelib/tree.py:Tree.rsearch` | 0.6% | 28901 | no known slow pattern |
| `treelib/node.py:Node.set_predecessor` | 0.5% | 131649 | no known slow pattern |
| `treelib/tree.py:Tree.contains` | 0.5% | 134843 | no known slow pattern |
