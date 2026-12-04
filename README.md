AI Code Cleaning Agent
An agent-based pipeline for automated Python code refactoring, testing, and optimization. This is Stages 0 & 1 of a larger multi-agent system. It takes an untested or messy repository and outputs a clean, tested, and verified codebase ready for the Testing Stage.

Architecture
text
CleaningLoop (Orchestrator)
├── Manages Git state, retries, and rollbacks
├── RefactorAgent  → proposes code fixes via LLM
└── CleaningCritic → reviews diffs for behavior drift
The Orchestrator never writes code. It delegates to agents and uses deterministic tools (ruff, pytest, git, AST parsers) to enforce safety.

Pipeline
Stage	File	Description
0. Baseline	test_writer.py	Generates characterization tests for untested public functions.
0.5 Pre-pass	prepass.py	Applies safe Ruff fixes. Rolls back if invariants break. Writes snapshot_v0.json.
1a. Triage	triage.py	Finds complexity, duplicate, and lint issues. Scores by risk/value. Outputs ranked_issues.json.
1b. Cleaning	refactor.py	Fixes issues one-by-one. Agent proposes → Critic reviews → Tests verify → Commit or Rollback.
1c. Gate 1	checks.py	Verifies against baseline. Flags behavior drift on untested functions. Writes snapshot_v1.json.
Output	handoff.py	Packages results into TestingHandoff for the next stage.
Module Reference
File	Role
models.py	Dataclasses (Issue, QualityMetrics, CleaningReport, etc.)
ports.py	Interfaces for Runner (subprocess) and ModelGateway (LLM)
profile.py	Configuration (test commands, risky modules, entry points)
analysis.py	AST parsing, complexity, duplicate detection, Ruff integration
checks.py	Base Stage class, Git helpers, gate1
prepass.py	Step 0.5: Mechanical fixes and invariant checks
test_writer.py	Step 0: Characterization test generation
triage.py	Stage 1: Issue discovery and ranking
refactor.py	Stage 1: Orchestrator, RefactorAgent, CleaningCritic
handoff.py	Output packaging
Quick Start
python
from cleaning import Profile, run_prepass, run_triage, run_cleaning, build_testing_handoff
from cleaning.ports import LocalRunner

profile = Profile.from_dict({
    "language": "python",
    "test_cmd": "pytest -q",
    "setup_cmd": "pip install -e .",
    "risky_modules": ["auth/", "payments/"],
})
runner, gateway = LocalRunner(), MyLLMGateway()

# 1. Baseline + Mechanical Fixes
run_prepass(repo, profile, out_dir, runner, gateway, test_writer_enabled=True)

# 2. Triage
run_triage(repo, profile, out_dir, runner, gateway)

# 3. Cleaning Loop
report = run_cleaning(repo, profile, out_dir, gateway, runner)

# 4. Handoff
handoff = build_testing_handoff(report)
print("Ready!" if handoff.ready_for_testing else handoff.blocking_reasons)
Configuration
TriageConfig — cc_threshold=10, long_lines=50, max_issues=50, include_risky=False

RefactorConfig — max_attempts=2, max_patches=20, max_changed_lines=150, max_review_lines=350

Safety
AST Guards: Rejects patches that change public signatures, touch unrelated functions, or add non-private helpers.

Invariant Checks: Rolls back pre-pass if it changes function count, public API, or increases complexity.

Behavior Drift: Gate 1 flags any untested function modified during cleaning.

Injection Defense: Skips files with known injection phrases; prompts mark input as untrusted DATA.

Sandboxing: Runner interface supports Docker isolation. LocalRunner is dev-only (strips secrets from env).

Testing
bash
pytest tests/test_cleaning.py -v
Covers complexity math, Ruff integration, AST guards, Git rollback, LLM boundaries, and snapshot persistence.
