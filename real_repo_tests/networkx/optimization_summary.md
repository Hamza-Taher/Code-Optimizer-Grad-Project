# Optimization summary

2 of 21 hotspots improved. All 8196 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `networkx/generators/community.py`: `_hurwitz_zeta` | 17.05x (15.04 to 20.67) | remember results of `_hurwitz_zeta`, which depend only on its arguments |
| `networkx/generators/random_graphs.py`: `extended_barabasi_albert_graph` | 1.81x (1.62 to 2.11) | look up in a set instead of scanning the list `prohibited_nodes`; look up in a set instead of scanning the list `nbr_nodes` |

## Check before merging

The tests agree with these, but they cannot be proven from the code:

- `_hurwitz_zeta` is called with the same arguments again in real use, as it is in the tests; the cache keeps up to 1024 results in memory
- the values looked up in `prohibited_nodes` are hashable, and equal items have equal hashes
- the values looked up in `nbr_nodes` are hashable, and equal items have equal hashes

## Warnings

- 1088 test(s) are skipped on this machine, so they check nothing
- 9 function(s) were not tried, because the 60 minutes for trying changes were over. Raise --max-minutes to try them

## Tried, but the original was kept

| Function | Change | Why not |
|---|---|---|
| `networkx/algorithms/bipartite/extendability.py:maximal_extendability` | look up in a set instead of scanning the list `pm`; collect the items in a list instead of a generator | no measurable speedup |
| `networkx/algorithms/community/community_utils.py:is_partition` | look up in a set instead of scanning the list `G`; collect the items in a list instead of a generator | no measurable speedup |
| `networkx/generators/joint_degree_seq.py:is_valid_directed_joint_degree` | loop over `in_degrees` directly instead of by index; return from a plain loop instead of a generator | no measurable speedup |
| `networkx/classes/digraph.py:_CachedPropertyResetterAdjAndSucc.__set__` | build the constant `props` once instead of on every call | no measurable speedup |
| `networkx/generators/social.py:karate_club_graph` | build the constant `club1` once instead of on every call | no measurable speedup |
| `networkx/readwrite/gml.py:parse_gml_lines.<locals>.tokenize` | build the constant `patterns` once instead of on every call; collect the items in a list instead of a generator | no measurable speedup |
| `networkx/algorithms/cycles.py:minimum_cycle_basis` | join the lists in one pass instead of with `sum` | no measurable speedup |
| `networkx/algorithms/boundary.py:node_boundary` | look up in a set instead of scanning the list `G` | no measurable speedup |
| `networkx/algorithms/coloring/greedy_coloring.py:strategy_saturation_largest_first` | look up in a set instead of scanning the list `colors` | no measurable speedup |
| `networkx/generators/directed.py:scale_free_graph` | join the lists in one pass instead of with `sum`; join the lists in one pass instead of with `sum`; collect the items in a list instead of a generator | no measurable speedup |
| `networkx/generators/lattice.py:hexagonal_lattice_graph` | look up in a set instead of scanning the list `G` | no measurable speedup |
| `networkx/readwrite/gml.py:parse_gml_lines` | build the constant `patterns` once instead of on every call; collect the items in a list instead of a generator | no measurable speedup |
| `networkx/generators/lattice.py:triangular_lattice_graph` | look up in a set instead of scanning the list `H` | no measurable speedup |
| `networkx/algorithms/shortest_paths/weighted.py:negative_edge_cycle` | look up in a set instead of scanning the list `G` | no measurable speedup |
| `networkx/algorithms/cycles.py:_min_cycle_basis` | look up in a set instead of scanning the list `base`; collect the items in a list instead of a generator | no measurable speedup |
| `networkx/algorithms/community/infomap.py:_best_hierarchy` | collect the items in a list instead of a generator | no measurable speedup |
| `networkx/algorithms/community/infomap.py:_best_two_level` | collect the items in a list instead of a generator | no measurable speedup |
| `networkx/algorithms/community/quality.py:modularity` | collect the items in a list instead of a generator | no measurable speedup |
| `networkx/algorithms/flow/utils.py:build_residual_network` | collect the items in a list instead of a generator | no measurable speedup |

22 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `networkx/algorithms/shortest_paths/weighted.py:_dijkstra_multisource` | 7.0% | 122182 | no known slow pattern |
| `networkx/generators/community.py:_hurwitz_zeta` | 5.3% | 115105 | improved |
| `networkx/algorithms/approximation/connectivity.py:_bidirectional_pred_succ` | 4.6% | 76421 | no known slow pattern |
| `networkx/algorithms/isomorphism/ismags.py:make_partition` | 3.5% | 15753 | no known slow pattern |
| `networkx/algorithms/graph_hashing.py:_neighborhood_aggregate_undirected` | 3.5% | 182832 | no known slow pattern |
| `networkx/algorithms/community/infomap.py:_best_hierarchy` | 3.1% | 1268 | tried |
| `networkx/classes/coreviews.py:AdjacencyView.__getitem__` | 3.1% | 14451385 | no known slow pattern |
| `networkx/classes/digraph.py:DiGraph.add_edge` | 2.8% | 3065024 | no known slow pattern |
| `networkx/algorithms/community/infomap.py:_best_two_level` | 2.4% | 1301 | tried |
| `networkx/classes/coreviews.py:FilterAdjacency.__getitem__.<locals>.new_node_ok` | 1.9% | 6089780 | no known slow pattern |
| `networkx/classes/graph.py:Graph.add_edges_from` | 1.9% | 53157 | no known slow pattern |
| `networkx/algorithms/community/quality.py:modularity` | 1.6% | 10270 | tried |
| `networkx/algorithms/flow/utils.py:build_residual_network` | 1.4% | 12700 | tried |
| `networkx/classes/graph.py:Graph.neighbors` | 1.4% | 2060945 | no known slow pattern |
| `networkx/classes/graph.py:Graph.__getitem__` | 1.4% | 10882256 | no known slow pattern |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `networkx/convert_matrix.py:from_pandas_edgelist`: look up in a set instead of scanning the list `reserved_columns`

## Patch

```diff
--- a/networkx/generators/community.py
+++ b/networkx/generators/community.py
@@ -1,4 +1,5 @@
 """Generators for classes of graphs used in studying social networks."""
+import functools
 
 import itertools
 import math
@@ -702,6 +703,7 @@
     raise nx.ExceededMaxIterations("Could not create power law sequence")
 
 
+@functools.lru_cache(maxsize=1024, typed=True)
 def _hurwitz_zeta(x, q, tolerance):
     """The Hurwitz zeta function, or the Riemann zeta function of two arguments.
 
--- a/networkx/generators/random_graphs.py
+++ b/networkx/generators/random_graphs.py
@@ -936,8 +936,12 @@
                 prohibited_nodes = list(G[src_node])
                 prohibited_nodes.append(src_node)
                 # This will raise an exception if the sequence is empty
+                try:
+                    prohibited_nodes_lookup = set(prohibited_nodes)
+                except TypeError:
+                    prohibited_nodes_lookup = prohibited_nodes
                 dest_node = seed.choice(
-                    [nd for nd in attachment_preference if nd not in prohibited_nodes]
+                    [nd for nd in attachment_preference if nd not in prohibited_nodes_lookup]
                 )
                 # Adding the new edge
                 G.add_edge(src_node, dest_node)
@@ -971,8 +975,12 @@
                 # Picking a target node that is not 'node' or
                 # neighbor with 'node', with preferential attachment
                 nbr_nodes.append(node)
+                try:
+                    nbr_nodes_lookup = set(nbr_nodes)
+                except TypeError:
+                    nbr_nodes_lookup = nbr_nodes
                 dest_node = seed.choice(
-                    [nd for nd in attachment_preference if nd not in nbr_nodes]
+                    [nd for nd in attachment_preference if nd not in nbr_nodes_lookup]
                 )
                 # Rewire
                 G.remove_edge(node, src_node)
```
