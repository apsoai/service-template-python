"""Checks for the agent guidance files (issue #6, features/6.feature).

These test the template itself. Once a user's .apsorc has entities, the repo is theirs,
so the module skips and their own suite never fails on these checks.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ["AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md"]
EM_DASH = "—"


def _has_user_schema() -> bool:
    try:
        return bool(json.loads((ROOT / ".apsorc").read_text()).get("entities"))
    except (OSError, ValueError):
        return False


pytestmark = pytest.mark.skipif(
    _has_user_schema(), reason="template guidance checks; .apsorc holds a user schema"
)


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_6_1_template_ships_the_three_guidance_files():
    for name in GUIDES:
        assert (ROOT / name).is_file(), name


def test_6_2_template_does_not_ship_a_cursor_rules_file():
    assert not (ROOT / ".cursor/rules/apso.mdc").exists()


def test_6_3_claude_md_is_a_short_pointer_to_agents_md():
    text = read("CLAUDE.md")
    assert "Read `AGENTS.md`" in text
    assert len(text.splitlines()) <= 30


def test_6_4_guidance_files_contain_no_em_dashes():
    for name in GUIDES:
        assert EM_DASH not in read(name), name


ALLOWED_COMMANDS = {
    "schema validate",
    "generate",
    "doctor",
    "migrate",
    "dev",
    "deploy",
    "mcp serve",
}


def apso_invocations(text: str) -> list[str]:
    """Every 'apso ...' phrase inside fenced code blocks and backtick spans."""
    found = []
    blocks = re.findall(r"^```[^\n]*\n(.*?)^```", text, flags=re.S | re.M)
    for block in blocks:
        for line in block.splitlines():
            found += re.findall(r"\bapso\s+([^#\n]*)", line)
    prose = re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)
    for span in re.findall(r"`([^`\n]+)`", prose):
        found += re.findall(r"\bapso\s+([^#]*)", span)
    return [f.strip() for f in found]


def test_6_5_every_apso_command_named_exists_in_the_cli():
    for name in GUIDES:
        text = read(name)
        assert "apso migrate --apply" not in text, name
        calls = apso_invocations(text)
        assert calls, name
        for call in calls:
            tokens = call.split()
            command = " ".join(t for t in tokens if not t.startswith("-"))
            flags = [t for t in tokens if t.startswith("-")]
            assert command in ALLOWED_COMMANDS, (name, call)
            assert flags in ([], ["--docker"]), (name, call)
            if flags:
                assert command == "dev", (name, call)


def test_6_6_agents_md_lists_the_real_mcp_tools_and_resource():
    text = read("AGENTS.md")
    tools = [
        "design_schema",
        "validate_schema",
        "scaffold_api",
        "setup_auth",
        "start_dev_server",
        "deploy_api",
        "diagnose",
        "report_issue",
        "get_schema",
        "add_entity",
        "add_field",
        "apso://current-schema",
    ]
    for tool in tools:
        assert f"`{tool}`" in text, tool


def test_6_7_rules_link_points_at_the_page_that_resolves():
    for name in GUIDES:
        text = read(name)
        assert "https://docs.apso.ai/agents/rules" in text, name
        assert "https://docs.apso.ai/rules" not in text, name


def test_6_8_scopeby_rule_states_the_shipped_python_enforcement():
    for name in ["AGENTS.md", ".github/copilot-instructions.md"]:
        text = " ".join(read(name).split())
        assert "enforce `scopeBy`" in text and "when auth is configured" in text, name
        assert "`app/extensions/`" in text and "tenant access by hand" in text, name
        assert "not shipped yet" not in text, name


def test_6_9_paths_named_match_the_template_layout():
    for name in GUIDES:
        text = read(name)
        assert "app/autogen/" in text and "app/extensions/" in text, name
        assert "src/autogen" not in text and "src/extensions" not in text, name
    for d in ["models", "routers", "schemas", "services"]:
        assert (ROOT / "app/autogen" / d).is_dir(), d
    assert (ROOT / "app/extensions/middleware").is_dir()
    apsorc = json.loads(read(".apsorc"))
    assert apsorc["rootFolder"] == "app" and apsorc["autogenFolder"] == "autogen"


def test_6_10_no_typescript_leftovers_or_stale_claims():
    for name in GUIDES:
        text = " ".join(read(name).split())
        for stale in ["deleted and rewritten", "controllers", "DTOs", "then build"]:
            assert stale not in text, (name, stale)
    assert "start the app" in read(".github/copilot-instructions.md")


def test_6_11_agents_md_explains_migrations_and_route_overrides():
    text = " ".join(read("AGENTS.md").split())
    assert "alembic upgrade head" in text
    assert "`apso deploy` applies" in text
    assert "`APIRouter`" in text
    assert "before `autogen_router` in `app/main.py`" in text


def test_6_12_guidance_tests_skip_once_the_repo_holds_a_users_schema(tmp_path):
    (tmp_path / "tests").mkdir()
    shutil.copy(__file__, tmp_path / "tests" / Path(__file__).name)
    (tmp_path / ".apsorc").write_text(json.dumps({"entities": [{"name": "Todo"}]}))
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout
    assert "12 skipped" in result.stdout, result.stdout
