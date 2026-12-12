from pathlib import Path

from helpers import write
from optimization.patch_apply import apply_file_content, diff_hash, static_patch_gates


def test_static_gate_rejects_test_path(tmp_path):
    diff = "--- a/tests/t.py\n+++ b/tests/t.py\n@@\n+x\n"
    ok, reasons = static_patch_gates(diff)
    assert not ok
    assert any("forbidden" in r for r in reasons)


def test_apply_file_content_writes_file(tmp_path):
    ok, msg = apply_file_content(tmp_path, "src/a.py", "x = 1\n")
    assert ok
    assert (tmp_path / "src" / "a.py").read_text() == "x = 1\n"
    assert msg == "written"


def test_diff_hash_stable():
    assert diff_hash("a\n") == diff_hash("a\n")
    assert diff_hash("a\n") != diff_hash("b\n")