# Stage 3: Optimization

Finds the slow functions of a Python, JavaScript, TypeScript, Java or .NET project, tries faster versions, and keeps only those
that are measurably faster and pass every test that passed before. It needs nothing from
the other stages.

```bash
pip install -r requirements.txt
python -m optimization path/to/repo
```

The project must have tests, and its tools must be installed. Python 3.11+ is always needed.
For Python projects, the test packages that the project lists (extras, dependency groups,
requirements files) are installed too.

| Project | Found by | Tools | Tests |
|---|---|---|---|
| Python | `pyproject.toml`, `requirements.txt`, `setup.py` | | pytest, unittest |
| JavaScript, TypeScript | `package.json` | Node.js, npm | jest, vitest, mocha, `node --test`; others by exit code |
| Java | `pom.xml`, `build.gradle` | JDK, Maven or Gradle | whatever Maven or Gradle runs |
| .NET (C#) | `.sln`, `.csproj` | .NET SDK | whatever `dotnet test` runs |

Your repository is only read. The result is a patch in `./optimization_output`; add `--apply`
to write the changes to the repository as well.

## What happens

1. The repository is copied to a temporary folder and its dependencies are installed.
2. The tests run twice. Tests that do not pass both times are ignored from here on. In Python
   projects, tests that take over two minutes are stopped and ignored too.
3. The tests are profiled to find the hot functions: those that take at least 20 ms, or 2% of the time.
4. For each hot function, several versions are generated. Functions that are under 1% of every
   test are left out, because no change to them could be measured.
5. A version is accepted only if
   - the tests that use the function pass, and the function returned the same results for the
     same recorded inputs,
   - it is faster in alternating benchmark runs, by more than 2% at the low end of a 95%
     confidence interval,
   - the whole test suite passes.
6. The combined result is tested again. If something fails, the newest change is undone.

Python functions are timed through the tests that spend the largest part of their time in
them, and no single test over 0.5 ms may get more than 10% slower. For other languages, timers are written into a copy of
the source and the whole test suite runs each time. This works with any test framework, but
functions that take under 1 ms in the whole run, and async functions, are not measured.

## What it can improve

| Pattern | Change | Languages |
|---|---|---|
| searching a list inside a loop, `filter`, stream or LINQ query | look up in a set | all |
| "add to the list if it is not in it yet" | keep a set next to the list | all |
| removing the first item of a list as a queue | `deque`, or a moving start index | all |
| `text += part` in a loop | `StringBuilder` | Java, C# |
| `list = [...list, x]`, or spread inside `reduce` | update in place | JavaScript, TypeScript |
| `sum(items)`, `max(items)`... recomputed in a loop | compute once | Python |
| `for i in range(len(items))` | loop over the items | Python |
| a loop that only appends | list comprehension | Python |
| a pure function that calls itself repeatedly | `functools.lru_cache` | Python |
| a small function whose result depends only on its simple arguments | `functools.lru_cache` | Python |
| a constant table built again on every call | build it once, outside the function | Python |
| `sum(lists, [])` | `itertools.chain.from_iterable` | Python |
| `pow(a, b) % n`, `a ** b % n` with whole numbers | `pow(a, b, n)` | Python |
| `re.match("...", text)` on every call | prepare the pattern once with `re.compile` | Python |
| `out = out + [x]` in a loop | `out.append(x)` | Python |
| `sorted(items)[0]` | `min(items)` | Python |
| `x in list(d.keys())` | `x in d` | Python |
| `any([...])`, `all([...])` | stop at the first answer | Python |
| `return any(test(x) for x in items)` | a plain loop | Python |
| `sum(...)`, `"".join(...)`, `tuple(...)` over a generator | the same over a list | Python |

Well-tuned projects may contain none of these; the run then ends with no change, and the
summary lists the slow functions it could not improve. Other ideas can come from a language
model: pass `ModelRouter(callback)` to `run_optimization_stage`. The callback receives
`("optimize_function", {"language", "function", "code", "hypothesis", "max_versions"})` and returns
`{"versions": [new function source, ...]}`. No model is connected by default.

## Large projects

These need no settings, and apply to Python projects:

- **Slow test suites** (over a minute) run in up to 3 processes, split by test file. Files that
  fail this way run alone. Speed is still measured with nothing else running.
- **Endless tests** no longer stop the run: they are interrupted and listed in the warnings.
- **Suites longer than `--timeout`** are used up to that point. The summary says how many tests
  were left out; raise `--timeout` to use them all.
- **Trying changes** ends after `--max-minutes`. Changes that can give a large gain go first, then the
  biggest functions.

For every project, the summary also shows where the time goes (in Python without counting the
functions that only call slow ones), why each tried change was rejected, and slow patterns in code that the
tests do not measure. Those last ones are hints: nothing was changed or checked there.

## Options

| Option | Meaning |
|---|---|
| `--apply` | write accepted changes to the repository |
| `--plan-only` | only find and rank hotspots |
| `--output-dir DIR` | where results go |
| `--subdir DIR` | the project is in this folder of the repository |
| `--language NAME` | `python`, `node`, `java` or `dotnet`, if a folder holds several |
| `--python EXE` | Python: use an environment that already has the dependencies and pytest |
| `--test-args "ARGS"` | extra arguments for the test command, e.g. `"-m 'not slow'"` |
| `--timeout SECONDS` | limit for one test run (default 900) |
| `--max-minutes MINUTES` | time for trying changes (default 60) |
| `--skip-human-approval` | also change security-related functions |
| `--artifacts-dir DIR` | use `profile.json` and `testing_report.json` of earlier stages if present |

## Results

- `optimization_summary.md`: read this first
- `optimized.patch`: apply with `git apply`
- `optimization_report.json`, `optimization_llm_view.json`: for the other stages
- `hotspot_plan.json`, `candidate_batch_*.json`, `critic_verdict_*.json`, `baseline_report.json`,
  `code_map.json`, `profiler_bundles/`: details

## Limits

- One project per run. If a repository holds several, the message lists the `--subdir` choices.
- The project's tests and install scripts run as normal processes on your machine, without
  a container. Environment variables that look like secrets are removed, but this is not a
  security boundary: only run it on repositories you trust.
- Results are as reliable as the tests. Read "Check before merging" in the summary.
- A run needs roughly 7 to 25 test runs per hotspot, so slow suites take a while.
