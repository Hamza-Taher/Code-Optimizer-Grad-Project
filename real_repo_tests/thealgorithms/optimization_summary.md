# Optimization summary

2 of 2 hotspots improved. All 469 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `strings/edit_distance.py`: `edit_distance` | 1.93x (1.77 to 2.00) | remember results of the recursive function `edit_distance` |
| `dynamic_programming/matrix_chain_multiplication.py`: `matrix_chain_order.<locals>.a` | 1.07x (1.03 to 1.13) | collect the items in a list instead of a generator |

Time inside all tests: 22.306 s before, 22.026 s after. This also depends on how busy the computer was, so it does not measure the changes.

## Check before merging

The tests agree with these, but they cannot be proven from the code:

- the arguments of `edit_distance` are hashable; the cache may keep up to 65536 results in memory

## Warnings

- the project is not pip-installable; running it from its folder instead
- 1 test(s) did not pass reliably on the original code and are ignored
- 8 test file(s) could not be loaded: ciphers/affine_cipher.py, ciphers/cryptomath_module.py, ciphers/elgamal_key_generator.py, ciphers/hill_cipher.py, ciphers/rsa_cipher.py

1 more function(s) have a known slow pattern, but are too small a part of every test to make one measurably faster.

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `strings/edit_distance.py:edit_distance` | 2.6% | 378338 | improved |
| `dynamic_programming/integer_partition.py:partition` | 1.6% | 7 | no known slow pattern |
| `dynamic_programming/matrix_chain_multiplication.py:matrix_chain_order.<locals>.a` | 0.8% | 4866 | improved |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `ciphers/des_ecb.py:Des.key_schedule`: look up in a set instead of scanning the list `shift_list`
- `ciphers/diffie.py:find_primitive`: track the items of `li` in a set for fast lookups
- `ciphers/mixed_keyword_cypher.py:mixed_keyword`: look up in a set instead of scanning the list `unique_chars`
- `ciphers/shuffled_shift_cipher.py:ShuffledShiftCipher.__make_key_list`: look up in a set instead of scanning the list `breakpoints`
- `data_structures/arrays/product_sum.py:product_sum_iterative`: use a deque for the queue `queue`
- `data_structures/binary_tree/diff_views_of_binary_tree.py:binary_tree_top_side_view.<locals>.breadth_first_search`: use a deque for the queue `queue`
- `data_structures/binary_tree/diff_views_of_binary_tree.py:binary_tree_bottom_side_view.<locals>.breadth_first_search`: use a deque for the queue `queue`
- `data_structures/linked_list/floyds_cycle_detection.py:LinkedList.__iter__`: track the items of `visited` in a set for fast lookups
- `graphs/breadth_first_search_shortest_path.py:Graph.breath_first_search`: use a deque for the queue `queue`
- `graphs/graph_adjacency_list.py:TestGraphAdjacencyList.test_add_and_remove_edges_repeatedly`: track the items of `more_random_edges` in a set for fast lookups
- `graphs/graph_adjacency_list.py:TestGraphAdjacencyList.test_remove_edge_exception_check`: track the items of `more_random_edges` in a set for fast lookups
- `graphs/graph_adjacency_matrix.py:TestGraphMatrix.test_add_and_remove_edges_repeatedly`: track the items of `more_random_edges` in a set for fast lookups
- `graphs/graph_adjacency_matrix.py:TestGraphMatrix.test_remove_edge_exception_check`: track the items of `more_random_edges` in a set for fast lookups
- `graphs/kahns_algorithm_long.py:longest_distance`: use a deque for the queue `queue`
- `maths/primelib.py:kg_v`: track the items of `done` in a set for fast lookups
- `networking_flow/ford_fulkerson.py:breadth_first_search`: use a deque for the queue `queue`
- `networking_flow/minimum_cut.py:bfs`: use a deque for the queue `queue`
- `other/davis_putnam_logemann_loveland.py:find_pure_symbols`: look up in a set instead of scanning the list `literals`; look up in a set instead of scanning the list `literals`
- `project_euler/problem_026/sol1.py:solution`: track the items of `has_been_divided` in a set for fast lookups
- `scheduling/cpuschedulingalgorithms.py:SchedulerEngine._simulate_rr`: use a deque for the queue `q`
- and 2 more in `optimization_report.json`

## Patch

```diff
--- a/dynamic_programming/matrix_chain_multiplication.py
+++ b/dynamic_programming/matrix_chain_multiplication.py
@@ -120,7 +120,7 @@
     @cache
     def a(i: int, j: int) -> int:
         return min(
-            (a(i, k) + dims[i] * dims[k] * dims[j] + a(k, j) for k in range(i + 1, j)),
+            [a(i, k) + dims[i] * dims[k] * dims[j] + a(k, j) for k in range(i + 1, j)],
             default=0,
         )
 
--- a/strings/edit_distance.py
+++ b/strings/edit_distance.py
@@ -1,3 +1,7 @@
+import functools
+
+
+@functools.lru_cache(maxsize=65536, typed=True)
 def edit_distance(source: str, target: str) -> int:
     """
     Edit distance algorithm is a string metric, i.e., it is a way of quantifying how
```
