import json
from pathlib import Path

from optimization.preflight import EXIT_NOT_READY, run_preflight, write_preflight_json
from tests.helpers import write


def _write_artifacts(root: Path, *, gate2: bool) -> None:
    write(root, "testing_report.json", json.dumps({"schema_version": "1.0", "gate2_passed": gate2}))
    write(
        root,
        "baseline_report.json",
        json.dumps({"schema_version": "1.0", "timings": [{"key": "sym_a", "median_wall_s": 1.0, "share": 0.2}]}),
    )
    write(
        root,
        "code_map.json",
        json.dumps(
            {
                "schema_version": "1.0",
                "symbols": {"sym_a": {"symbol_id": "sym_a", "file_id": "f1"}},
                "edges": [],
            }
        ),
    )
    write(root, "profile.json", json.dumps({"schema_version": "1.0"}))


def test_preflight_blocked_without_gate2(tmp_path: Path):
    _write_artifacts(tmp_path, gate2=False)
    result = run_preflight(tmp_path)
    assert not result.ready
    assert any("gate2" in r for r in result.blocked_reasons)


def test_preflight_ready_with_artifacts(tmp_path: Path):
    _write_artifacts(tmp_path, gate2=True)
    result = run_preflight(tmp_path)
    assert result.ready
    assert result.gate2_passed


def test_preflight_writes_json(tmp_path: Path):
    _write_artifacts(tmp_path, gate2=True)
    preflight = run_preflight(tmp_path)
    out = tmp_path / "optimization_preflight.json"
    write_preflight_json(preflight, out)
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["ready"] is True


def test_exit_not_ready_constant():
    assert EXIT_NOT_READY == 1