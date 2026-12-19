"""Checks for Ruff exclusion of generated app/autogen/ files (issue #14)."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"

F401_FIXTURE = "import os\n"
N815_FIXTURE = "class Order:\n    mixedCase = 1\n"
I001_FIXTURE = "import sys\nimport os\nprint(sys.version, os.name)\n"
COMBINED_FIXTURE = (
    "import sys\nimport os\n\n\nclass Order:\n    mixedCase = 1\n\n\nprint(sys.version)\n"
)
CLEAN_FIXTURE = "VALUE = 1\n"


def _copy_pyproject(project_dir: Path) -> Path:
    dest = project_dir / "pyproject.toml"
    shutil.copyfile(PYPROJECT, dest)
    return dest


def _write_fixture(project_dir: Path, relative_path: str, content: str) -> Path:
    path = project_dir / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _clean_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.startswith("RUFF_")}


def _run_ruff(project_dir: Path, *targets: str) -> tuple[int, list[tuple[str, str]]]:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--no-respect-gitignore",
            "--output-format=json",
            *targets,
        ],
        cwd=project_dir,
        env=_clean_env(),
        capture_output=True,
        text=True,
    )
    assert result.returncode != 2, f"Ruff config or execution error: {result.stderr}"
    raw_items = json.loads(result.stdout)
    assert isinstance(raw_items, list)
    base = project_dir.resolve()
    pairs: list[tuple[str, str]] = []
    for item in raw_items:
        code = str(item["code"])
        rel_path = Path(item["filename"]).resolve().relative_to(base).as_posix()
        pairs.append((code, rel_path))
    return result.returncode, pairs


def test_14_1_passes_ruff_check_dot_with_autogen_errors(tmp_path: Path) -> None:
    _copy_pyproject(tmp_path)
    fixtures = {
        "app/autogen/models/order.py": (F401_FIXTURE, "F401"),
        "app/autogen/schemas/order.py": (N815_FIXTURE, "N815"),
        "app/autogen/routers/order.py": (I001_FIXTURE, "I001"),
        "app/autogen/utils/query.py": (F401_FIXTURE, "F401"),
    }
    for rel_path, (content, expected_code) in fixtures.items():
        _write_fixture(tmp_path, rel_path, content)
        returncode, pairs = _run_ruff(tmp_path, rel_path)
        assert returncode == 1
        assert (expected_code, rel_path) in pairs

    returncode, pairs = _run_ruff(tmp_path, ".")
    assert returncode == 0
    assert pairs == []


def test_14_2_fails_ruff_check_dot_for_errors_outside_autogen(tmp_path: Path) -> None:
    _copy_pyproject(tmp_path)
    _write_fixture(tmp_path, "app/autogen/models/order.py", F401_FIXTURE)
    _write_fixture(tmp_path, "app/extensions/sample.py", F401_FIXTURE)
    _write_fixture(tmp_path, "tests/test_sample.py", F401_FIXTURE)

    returncode, pairs = _run_ruff(tmp_path, ".")
    assert returncode == 1
    assert ("F401", "app/extensions/sample.py") in pairs
    assert ("F401", "tests/test_sample.py") in pairs
    assert not any(path.startswith("app/autogen/") for _, path in pairs)


def test_14_3_ignores_autogen_when_checking_app_directly(tmp_path: Path) -> None:
    _copy_pyproject(tmp_path)
    model_path = "app/autogen/models/order.py"
    _write_fixture(tmp_path, model_path, COMBINED_FIXTURE)
    _write_fixture(tmp_path, "app/extensions/ok.py", CLEAN_FIXTURE)
    (tmp_path / "tests").mkdir(parents=True, exist_ok=True)

    returncode, pairs = _run_ruff(tmp_path, model_path)
    assert returncode == 1
    for code in ("F401", "N815", "I001"):
        assert (code, model_path) in pairs

    returncode, pairs = _run_ruff(tmp_path, "app")
    assert returncode == 0
    assert pairs == []

    returncode, pairs = _run_ruff(tmp_path, "app", "tests")
    assert returncode == 0
    assert pairs == []

    _write_fixture(tmp_path, "app/extensions/sample.py", F401_FIXTURE)
    _write_fixture(tmp_path, "tests/test_sample.py", F401_FIXTURE)

    returncode, pairs = _run_ruff(tmp_path, "app", "tests")
    assert returncode == 1
    assert ("F401", "app/extensions/sample.py") in pairs
    assert ("F401", "tests/test_sample.py") in pairs
    assert not any(path.startswith("app/autogen/") for _, path in pairs)


def test_14_4_preserves_default_ruff_excludes_alongside_autogen(tmp_path: Path) -> None:
    pyproject_copy = _copy_pyproject(tmp_path)
    venv_path = ".venv/lib/python3.12/site-packages/pkg.py"
    autogen_path = "app/autogen/models/order.py"
    _write_fixture(tmp_path, venv_path, F401_FIXTURE)
    _write_fixture(tmp_path, autogen_path, F401_FIXTURE)

    for rel_path in (venv_path, autogen_path):
        returncode, pairs = _run_ruff(tmp_path, rel_path)
        assert returncode == 1
        assert ("F401", rel_path) in pairs

    returncode, pairs = _run_ruff(tmp_path, ".")
    assert returncode == 0
    assert pairs == []

    original_text = pyproject_copy.read_text(encoding="utf-8")
    assert "extend-exclude" in original_text
    try:
        pyproject_copy.write_text(
            original_text.replace("extend-exclude", "exclude", 1),
            encoding="utf-8",
        )
        returncode, pairs = _run_ruff(tmp_path, ".")
    finally:
        pyproject_copy.write_text(original_text, encoding="utf-8")

    assert returncode == 1
    assert ("F401", venv_path) in pairs
    assert not any(path.startswith("app/autogen/") for _, path in pairs)
