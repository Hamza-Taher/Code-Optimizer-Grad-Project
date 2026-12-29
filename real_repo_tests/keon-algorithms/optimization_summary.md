# Optimization summary

3 of 3 hotspots improved. All 600 tests that passed before still pass.

Speedup is for the tests that spend the largest part of their time in the function, with a 95% interval.

| Function | Speedup | Change |
|---|---|---|
| `algorithms/math/diffie_hellman_key_exchange.py`: `_find_order` | 9.43x (9.03 to 9.94) | use the three-argument `pow`, which never builds the huge power |
| `algorithms/dynamic_programming/fib.py`: `fib_recursive` | 867.72x (614.63 to 1003.64) | remember results of the recursive function `fib_recursive` |
| `algorithms/string/min_distance.py`: `_lcs` | 177.87x (96.16 to 186.90) | remember results of the recursive function `_lcs` |

Time inside all tests: 8.775 s before, 2.093 s after. This also depends on how busy the computer was, so it does not measure the changes.

## Check before merging

The tests agree with these, but they cannot be proven from the code:

- the arguments of `fib_recursive` are hashable; the cache may keep up to 65536 results in memory
- the arguments of `_lcs` are hashable; the cache may keep up to 65536 results in memory

## Where the time goes

The functions that do the most work themselves, without the project functions they call.

| Function | Share of the test time | Calls | Result |
|---|---|---|---|
| `algorithms/math/diffie_hellman_key_exchange.py:_find_order` | 43.6% | 1532 | improved |
| `algorithms/dynamic_programming/fib.py:fib_recursive` | 12.2% | 2692714 | improved |
| `algorithms/string/min_distance.py:_lcs` | 5.7% | 805569 | improved |
| `algorithms/data_structures/b_tree.py:BTree._insert_to_nonfull_node` | 4.0% | 218102 | no known slow pattern |
| `algorithms/data_structures/b_tree.py:BTree._remove_key` | 3.2% | 104152 | no known slow pattern |
| `algorithms/data_structures/b_tree.py:Node.is_leaf` | 2.2% | 445664 | no known slow pattern |
| `algorithms/math/num_perfect_squares.py:num_perfect_squares` | 1.5% | 8 | no known slow pattern |
| `algorithms/data_structures/b_tree.py:BTree.find` | 1.1% | 15929 | no known slow pattern |
| `algorithms/compression/huffman_coding.py:HuffmanReader.get_bit` | 0.7% | 80497 | no known slow pattern |
| `algorithms/data_structures/b_tree.py:BTree._repair_tree` | 0.7% | 89203 | no known slow pattern |
| `algorithms/compression/huffman_coding.py:HuffmanReader._load_byte` | 0.7% | 80753 | no known slow pattern |
| `algorithms/compression/huffman_coding.py:HuffmanCoding._get_char_frequency` | 0.6% | 1 | no known slow pattern |
| `algorithms/compression/huffman_coding.py:HuffmanCoding._decode_and_write_signs_to_file` | 0.6% | 1 | no known slow pattern |

## Possible slow code that the tests do not measure

These have a pattern that gets slower with more data, but the tests spend almost no time in them. Nothing was changed or checked here. A test with more data would let the optimizer try them.

- `algorithms/array/remove_duplicates.py:remove_duplicates`: track the items of `unique_array` in a set for fast lookups
- `algorithms/graph/prims_minimum_spanning.py:prims_minimum_spanning`: look up in a set instead of scanning the list `vis`; track the items of `vis` in a set for fast lookups
- `algorithms/greedy/gale_shapley.py:gale_shapley`: use a deque for the queue `men_available`
- `algorithms/math/find_order_simple.py:find_order`: use the three-argument `pow`, which never builds the huge power
- `algorithms/math/find_primitive_root_simple.py:_find_order`: use the three-argument `pow`, which never builds the huge power
- `algorithms/matrix/sudoku_validator.py:valid_solution_set`: join the lists in one pass instead of with `sum`
- `algorithms/string/unique_morse.py:unique_morse`: track the items of `unique_transformations` in a set for fast lookups

## Patch

```diff
--- a/algorithms/dynamic_programming/fib.py
+++ b/algorithms/dynamic_programming/fib.py
@@ -19,8 +19,10 @@
 """
 
 from __future__ import annotations
+import functools
 
 
+@functools.lru_cache(maxsize=65536, typed=True)
 def fib_recursive(n: int) -> int:
     """Compute the n-th Fibonacci number recursively.
 
--- a/algorithms/math/diffie_hellman_key_exchange.py
+++ b/algorithms/math/diffie_hellman_key_exchange.py
@@ -61,7 +61,7 @@
     if math.gcd(a, n) != 1:
         return -1
     for i in range(1, n):
-        if pow(a, i) % n == 1:
+        if pow(a, i, n) == 1:
             return i
     return -1
 
--- a/algorithms/string/min_distance.py
+++ b/algorithms/string/min_distance.py
@@ -12,6 +12,7 @@
 """
 
 from __future__ import annotations
+import functools
 
 
 def min_distance(word1: str, word2: str) -> int:
@@ -31,6 +32,7 @@
     return len(word1) + len(word2) - 2 * _lcs(word1, word2, len(word1), len(word2))
 
 
+@functools.lru_cache(maxsize=65536, typed=True)
 def _lcs(word1: str, word2: str, length1: int, length2: int) -> int:
     """Compute the length of the longest common subsequence recursively.
```
