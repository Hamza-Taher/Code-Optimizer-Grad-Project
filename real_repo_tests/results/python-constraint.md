# Optimization summary

No change was kept (1 hotspots tried).


## Warnings

- the project is not pip-installable; running it from its folder instead
- 1 test(s) did not pass reliably on the original code and are ignored

## Slow functions without an automatic fix

- `constraint/solvers.py:OptimizedBacktrackingSolver.getSolutionIter`
- `constraint/problem.py:Problem.getSolutions`
- `constraint/solvers.py:OptimizedBacktrackingSolver.getSolutions`
- `constraint/constraints.py:FunctionConstraint.__call__`
- `constraint/problem.py:Problem.getSolutionsOrderedList`
- `constraint/domain.py:Domain.hideValue`
- `constraint/constraints.py:Constraint.forwardCheck`
- `constraint/constraints.py:VariableExactSumConstraint.__call__`
- `constraint/solvers.py:BacktrackingSolver.getSolutionIter`
- `constraint/problem.py:Problem.getSolutionsAsListDict`
- `examples/rooks/rooks.py:solve`
- `constraint/domain.py:Domain.popState`
- `constraint/domain.py:Domain.pushState`
- `examples/sudoku/sudoku.py:solve`
- `constraint/solvers.py:BacktrackingSolver.getSolutions`
