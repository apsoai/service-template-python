"""Checks for the agent guidance files (issue #6, features/6.feature)."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ("AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md")
DOCS_RULES_URL = "https://docs.apso.ai/agents/rules"
MCP_TOOLS = (
    "design_schema",
    "validate_schema",
    "scaffold_api",
    "setup_auth",
    "start_dev_server",
    "deploy_api",
    "diagnose",
    "report_issue",
)
FENCED_BLOCK_RE = re.compile(r"^```.*?^```", flags=re.DOTALL | re.MULTILINE)
BARE_PATH_RE = re.compile(r"(?<!app/)\b(autogen|extensions)/")


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_6_1_adds_guidance_files_at_template_paths() -> None:
    for name in (*GUIDES, "features/6.feature"):
        assert (ROOT / name).is_file(), name

    for name in GUIDES:
        text = _read(name)
        for token in ("app/autogen/", "app/extensions/", ".apsorc"):
            assert token in text, (name, token)

    feature = _read("features/6.feature")
    assert "@issue-6" in feature
    for index in range(1, 8):
        assert f"[6.{index}]" in feature


def test_6_2_references_verified_cli_mcp_and_docs_url() -> None:
    agents = _read("AGENTS.md")
    required_tokens = (
        "apso schema validate",
        "apso generate",
        "apso doctor",
        "apso migrate",
        "apso migrate sandbox --apply",
        "local snapshot",
        "apso dev",
        "apso deploy",
        *MCP_TOOLS,
        "apso://current-schema",
        "apso://schema-guide",
        '"http": false',
        "APIRouter",
        "app.include_router(autogen_router)",
        "app/main.py",
        "require_auth",
        "require_permission",
        "Verified against apsoai/cli v1.4.0 on 2026-12-19",
    )
    for token in required_tokens:
        assert token in agents, token

    for name in GUIDES:
        assert DOCS_RULES_URL in _read(name), name


def test_6_3_records_shipped_scopeby_and_open_issue_156() -> None:
    agents = _read("AGENTS.md")
    for token in (
        "scopeBy",
        "apsoai/cli#153",
        "apsoai/cli#156",
        "401",
        "service_id",
        "bypassRoles",
        "independently",
        "403",
    ):
        assert token in agents, token


def test_6_4_omits_cursor_rules_file() -> None:
    tracked = subprocess.check_output(
        ["git", "ls-files", ".cursor/rules/apso.mdc"],
        cwd=ROOT,
        text=True,
    )
    assert tracked.strip() == ""


def test_6_5_rejects_broken_url_and_stale_claims() -> None:
    forbidden = (
        "https://docs.apso.ai/rules",
        "deleted and rewritten",
        "not shipped yet",
        "never deletes them",
        "apso migrate --apply",
    )
    for name in GUIDES:
        text = _read(name)
        for phrase in forbidden:
            assert phrase not in text, (name, phrase)

    agents = _read("AGENTS.md")
    for token in (
        "Generated with Apso",
        "entities",
        "bi_directional",
        "false",
        "apso deploy",
        "enum",
        "values",
        '"table"',
        '"index": true',
        "ManyToOne",
        "PascalCase",
    ):
        assert token in agents, token


def test_6_6_excludes_em_dash_characters() -> None:
    for name in GUIDES:
        assert "\u2014" not in _read(name), name


def test_6_7_keeps_claude_md_short_pointer_with_app_paths() -> None:
    claude = _read("CLAUDE.md")
    for token in ("AGENTS.md", "app/autogen/", "app/extensions/", "Generated with Apso"):
        assert token in claude, token
    assert len(claude.splitlines()) <= 25

    for name in GUIDES:
        stripped = FENCED_BLOCK_RE.sub("", _read(name))
        assert BARE_PATH_RE.search(stripped) is None, name
