# Optimization summary

No change was kept (2 hotspots tried).


## Warnings

- 33 test(s) are skipped on this machine, so they check nothing
- 5 test(s) did not pass reliably on the original code and are ignored

## Slow functions without an automatic fix

- `chempy/units.py:to_unitless`
- `chempy/kinetics/ode.py:get_odesys`
- `chempy/chemistry.py:balance_stoichiometry`
- `chempy/equilibria.py:EqSystem._SymbolicSys_from_NumSys`
- `chempy/util/_expr.py:Expr._sympy_format`
- `chempy/util/parsing.py:formula_to_composition`
- `chempy/chemistry.py:balance_stoichiometry.<locals>.remove`
- `chempy/util/_expr.py:Expr.latex`
- `chempy/util/parsing.py:_parse_stoich`
- `chempy/units.py:simplified`
- `chempy/chemistry.py:_solve_balancing_ilp_pulp`
- `chempy/equilibria.py:EqSystem.root`
- `chempy/equilibria.py:EqSystem.get_neqsys_chained_conditional.<locals>.mk_factory.<locals>.factory`
- `chempy/chemistry.py:Substance.from_formula`
