from optimization.sandbox.allowlists import validate_argv


def test_python_pytest_allowed_for_smoke():
    ok, _ = validate_argv("python", "smoke", ["pytest", "-q"])
    assert ok


def test_node_npm_allowed_for_install():
    ok, _ = validate_argv("node", "install", ["npm", "ci"])
    assert ok


def test_java_mvn_allowed_for_full_test():
    ok, _ = validate_argv("java", "full_test", ["mvn", "-q", "test"])
    assert ok


def test_dotnet_allowed_for_benchmark():
    ok, _ = validate_argv("dotnet", "benchmark", ["dotnet", "test"])
    assert ok


def test_disallowed_command_rejected():
    ok, reason = validate_argv("python", "smoke", ["curl", "http://evil"])
    assert not ok
    assert "not allowed" in reason