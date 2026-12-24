"""Checks for the GitHub Actions CI workflow (issue #13, features/13.feature)."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
SECRET_SCAN_WORKFLOW = ROOT / ".github" / "workflows" / "secret-scan.yml"
SUBPROCESS_TIMEOUT_SECONDS = 30
FORBIDDEN_SHELL_PATTERNS = ("|| true", "|| :", "set +e")


def _load_workflow(path: Path) -> dict[Any, Any]:
    assert path.is_file(), f"Missing workflow file: {path}"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"Workflow must be a YAML mapping: {path}"
    return data


def _get_triggers(workflow: dict[Any, Any]) -> dict[Any, Any]:
    # Handle YAML 1.1 parsing of unquoted "on" as boolean True.
    triggers = workflow["on"] if "on" in workflow else workflow.get(True)
    assert isinstance(triggers, dict), "Workflow triggers must be a mapping"
    return triggers


def _get_check_job(workflow: dict[Any, Any]) -> dict[str, Any]:
    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict), "Workflow jobs must be a mapping"
    check_job = jobs.get("check")
    assert isinstance(check_job, dict), "Job 'check' must be a mapping"
    return check_job


def _get_steps(check_job: dict[str, Any]) -> list[dict[str, Any]]:
    steps = check_job.get("steps")
    assert isinstance(steps, list) and len(steps) == 7, "Job 'check' must define 7 steps"
    for index, step in enumerate(steps, start=1):
        assert isinstance(step, dict), f"Step {index} must be a mapping"
    return steps


def _assert_no_failure_suppression(mapping: dict[str, Any], label: str) -> None:
    assert "if" not in mapping, f"{label} must omit 'if'"
    if "continue-on-error" in mapping:
        assert mapping["continue-on-error"] is False, (
            f"{label} must not set continue-on-error to a truthy or dynamic value"
        )


def _assert_exact_run_step(step: dict[str, Any], expected_command: str, label: str) -> None:
    assert "uses" not in step, f"{label} must not use an action"
    assert "shell" not in step, f"{label} must use the default shell"
    assert "working-directory" not in step, f"{label} must run at the repository root"
    command = step.get("run")
    assert command == expected_command, f"{label} must run {expected_command!r}, got {command!r}"
    for pattern in FORBIDDEN_SHELL_PATTERNS:
        assert pattern not in command, f"{label} must not include {pattern!r}"


def _isolated_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
        env.pop(key, None)
    return env


def _create_fixture_configs(fixture_dir: Path) -> tuple[Path, Path]:
    fixture_dir.mkdir(parents=True, exist_ok=True)
    pytest_ini = fixture_dir / "pytest.ini"
    pytest_ini.write_text("[pytest]\n", encoding="utf-8")
    ruff_toml = fixture_dir / "ruff.toml"
    ruff_toml.write_text('[lint]\nselect = ["F401"]\n', encoding="utf-8")
    return pytest_ini, ruff_toml


def _run_isolated_pytest(
    cwd: Path, fixture_dir: Path, pytest_ini: Path, test_file: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(pytest_ini),
            f"--confcutdir={fixture_dir}",
            "-p",
            "no:cacheprovider",
            "-q",
            str(test_file),
        ],
        cwd=cwd,
        env=_isolated_env(),
        capture_output=True,
        text=True,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
    )


def _run_isolated_ruff(
    cwd: Path, ruff_toml: Path, target_dir: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--config",
            str(ruff_toml),
            "--no-cache",
            str(target_dir),
        ],
        cwd=cwd,
        env=_isolated_env(),
        capture_output=True,
        text=True,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
    )


def _run_clean_fixtures(tmp_path: Path) -> tuple[subprocess.CompletedProcess[str], subprocess.CompletedProcess[str]]:
    fixture_dir = tmp_path / "fixture"
    pytest_ini, ruff_toml = _create_fixture_configs(fixture_dir)
    test_file = fixture_dir / "test_sample.py"
    test_file.write_text("def test_fixture_passes() -> None:\n    assert True\n", encoding="utf-8")

    pytest_result = _run_isolated_pytest(tmp_path, fixture_dir, pytest_ini, test_file)
    ruff_result = _run_isolated_ruff(tmp_path, ruff_toml, fixture_dir)
    return pytest_result, ruff_result


def test_13_1_configures_pr_checks_and_isolated_tools(tmp_path: Path) -> None:
    workflow = _load_workflow(CI_WORKFLOW)
    assert workflow.get("name") == "ci"

    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict) and list(jobs.keys()) == ["check"]
    check_job = _get_check_job(workflow)
    assert check_job.get("runs-on") == "ubuntu-latest"
    timeout_minutes = check_job.get("timeout-minutes")
    assert type(timeout_minutes) is int and timeout_minutes == 15
    assert "services" not in check_job
    assert "concurrency" not in check_job
    assert "concurrency" not in workflow
    _assert_no_failure_suppression(check_job, "job check")

    steps = _get_steps(check_job)
    for index, step in enumerate(steps, start=1):
        _assert_no_failure_suppression(step, f"step {index}")

    step_1, step_2, step_3, setup_node, verify_drift, pytest_step, ruff_step = steps
    assert step_1.get("uses") == "actions/checkout@v4"
    assert "run" not in step_1

    assert step_2.get("uses") == "actions/setup-python@v5"
    assert "run" not in step_2
    step_2_with = step_2.get("with")
    assert isinstance(step_2_with, dict)
    assert step_2_with.get("python-version") == "3.12"
    assert not any("cache" in str(key).lower() for key in step_2_with)

    _assert_exact_run_step(step_3, 'python -m pip install -e ".[dev]"', "step 3")
    assert setup_node.get("uses") == "actions/setup-node@v4"
    assert setup_node.get("with") == {"node-version": "24"}
    assert "run" not in setup_node
    _assert_exact_run_step(verify_drift, "npx --yes --package=@apso/cli@latest apso generate --verify", "drift check")
    _assert_exact_run_step(pytest_step, "pytest -q", "pytest step")
    _assert_exact_run_step(ruff_step, "ruff check .", "Ruff step")

    pytest_result, ruff_result = _run_clean_fixtures(tmp_path)
    assert pytest_result.returncode == 0, pytest_result.stdout + pytest_result.stderr
    assert "1 passed" in pytest_result.stdout, pytest_result.stdout
    assert ruff_result.returncode == 0, ruff_result.stdout + ruff_result.stderr


def test_13_2_configures_main_push_and_keeps_secret_scan(tmp_path: Path) -> None:
    workflow = _load_workflow(CI_WORKFLOW)
    triggers = _get_triggers(workflow)
    assert triggers.get("push") == {"branches": ["main"]}

    pytest_result, ruff_result = _run_clean_fixtures(tmp_path)
    assert pytest_result.returncode == 0, pytest_result.stdout + pytest_result.stderr
    assert "1 passed" in pytest_result.stdout, pytest_result.stdout
    assert ruff_result.returncode == 0, ruff_result.stdout + ruff_result.stderr

    secret_workflow = _load_workflow(SECRET_SCAN_WORKFLOW)
    secret_jobs = secret_workflow.get("jobs")
    assert isinstance(secret_jobs, dict) and "secret-scan" in secret_jobs


def test_13_3_preserves_pytest_failure_status(tmp_path: Path) -> None:
    fixture_dir = tmp_path / "fixture"
    pytest_ini, _ = _create_fixture_configs(fixture_dir)
    test_file = fixture_dir / "test_failure_probe.py"
    test_name = "test_fixture_assertion"
    test_file.write_text(f"def {test_name}() -> None:\n    assert True\n", encoding="utf-8")

    clean_result = _run_isolated_pytest(tmp_path, fixture_dir, pytest_ini, test_file)
    assert clean_result.returncode == 0, clean_result.stdout + clean_result.stderr
    assert "1 passed" in clean_result.stdout, clean_result.stdout

    test_file.write_text(f"def {test_name}() -> None:\n    assert False\n", encoding="utf-8")

    workflow = _load_workflow(CI_WORKFLOW)
    check_job = _get_check_job(workflow)
    steps = _get_steps(check_job)
    _assert_no_failure_suppression(check_job, "job check")
    pytest_step = steps[-2]
    _assert_no_failure_suppression(pytest_step, "pytest step")
    _assert_exact_run_step(pytest_step, "pytest -q", "pytest step")

    failed_result = _run_isolated_pytest(tmp_path, fixture_dir, pytest_ini, test_file)
    output = failed_result.stdout + failed_result.stderr
    assert failed_result.returncode == 1, output
    assert test_name in output, output
    assert "AssertionError" in output, output


def test_13_4_preserves_ruff_failure_status(tmp_path: Path) -> None:
    fixture_dir = tmp_path / "fixture"
    _, ruff_toml = _create_fixture_configs(fixture_dir)
    sample_file = fixture_dir / "sample.py"
    sample_file.write_text("VALUE = 1\n", encoding="utf-8")

    clean_result = _run_isolated_ruff(tmp_path, ruff_toml, fixture_dir)
    assert clean_result.returncode == 0, clean_result.stdout + clean_result.stderr

    sample_file.write_text("import os\n\nVALUE = 1\n", encoding="utf-8")

    workflow = _load_workflow(CI_WORKFLOW)
    check_job = _get_check_job(workflow)
    steps = _get_steps(check_job)
    _assert_no_failure_suppression(check_job, "job check")
    ruff_step = steps[-1]
    _assert_no_failure_suppression(ruff_step, "Ruff step")
    _assert_exact_run_step(ruff_step, "ruff check .", "Ruff step")

    failed_result = _run_isolated_ruff(tmp_path, ruff_toml, fixture_dir)
    output = failed_result.stdout + failed_result.stderr
    assert failed_result.returncode == 1, output
    assert "F401" in output, output


def test_13_5_limits_triggers_and_restricts_permissions() -> None:
    workflow = _load_workflow(CI_WORKFLOW)
    triggers = _get_triggers(workflow)
    assert set(triggers.keys()) == {"pull_request", "push"}
    assert triggers["push"] == {"branches": ["main"]}
    assert "pull_request" in triggers
    assert triggers["pull_request"] is None or triggers["pull_request"] == {}
    assert workflow.get("permissions") == {"contents": "read"}
