# Optimization summary

No change was kept (0 hotspots tried).


## Warnings

- 5 test(s) did not pass reliably on the original code and are ignored

## Slow functions without an automatic fix

- `platypus/core.py:Algorithm.run`
- `platypus/__main__.py:main`
- `platypus/algorithms.py:NSGAII.step`
- `platypus/algorithms.py:NSGAII.iterate`
- `platypus/core.py:nondominated_sort`
- `platypus/algorithms.py:AbstractGeneticAlgorithm.step`
- `platypus/core.py:ParetoDominance.compare`
- `platypus/algorithms.py:SPEA2._assign_fitness`
- `platypus/operators.py:GAOperator.evolve`
- `platypus/core.py:Solution.__deepcopy__`
- `platypus/core.py:Archive.__iadd__`
- `platypus/operators.py:SBX.evolve`
- `platypus/operators.py:PM.mutate`
- `platypus/core.py:Archive.add`
- `platypus/distance.py:euclidean_dist`
