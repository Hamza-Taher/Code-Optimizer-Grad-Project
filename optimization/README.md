# Stage 3 — Optimization module

Entry point:

```bash
python -m optimization --artifacts-dir path/to/artifacts --repo-path path/to/repo
```

## Artifacts expected (`--artifacts-dir`)

| File | Purpose |
|------|---------|
| `testing_report.json` | Gate 2 (`gate2_passed`) |
| `baseline_report.json` | Benchmark keys + median wall times |
| `code_map.json` | Symbols, files, dependency edges |
| `profile.json` | Repo analyzer handoff / recipes |
| `profiler_bundles/*.json` | Optional; captured from `--repo-path` if missing |

## Outputs

- `optimization_preflight.json`, `hotspot_plan.json`
- `candidate_batch_{id}.json`, `critic_verdict_{id}.json`
- `optimization_report.json`, `optimization_llm_view.json`

## Flags

- `--plan-only` — O0 + O1 only
- `--strict` — require `min_profiler_runs` profiler bundles on disk
- `--skip-human-approval` — run hotspots flagged high security risk