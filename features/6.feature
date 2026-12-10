@issue-6
Feature: Agent guidance files in the Python service template
  As a developer who scaffolds an Apso Python service
  I want AGENTS.md, CLAUDE.md and Copilot instructions in the generated repo
  So that a coding agent edits .apsorc and app/extensions/ instead of generated code

  @api @smoke @positive
  Scenario: [6.1] The template ships the three guidance files
    Given the template repository at the branch head
    Then the file "AGENTS.md" exists at the repository root
    And the file "CLAUDE.md" exists at the repository root
    And the file ".github/copilot-instructions.md" exists

  @api @critical @negative
  Scenario: [6.2] The template does not ship a Cursor rules file
    Given the template repository at the branch head
    Then the file ".cursor/rules/apso.mdc" does not exist

  @api @critical @positive
  Scenario: [6.3] CLAUDE.md is a short pointer to AGENTS.md
    When I read "CLAUDE.md"
    Then it contains "Read `AGENTS.md`"
    And it has at most 30 lines

  @api @critical @negative
  Scenario: [6.4] The guidance files contain no em dashes
    When I read "AGENTS.md", "CLAUDE.md" and ".github/copilot-instructions.md"
    Then none of them contains the character U+2014

  @api @critical @negative
  Scenario: [6.5] Every apso command named in the files exists in the CLI
    When I collect every "apso <command>" phrase inside backtick spans and fenced code blocks of the three files
    Then each command is one of "schema validate", "generate", "doctor", "migrate", "dev", "deploy", "mcp serve"
    And the only flag given to any command is "--docker" on "apso dev"
    And no file contains "apso migrate --apply"

  @api @critical @positive
  Scenario: [6.6] AGENTS.md lists the real MCP tools and resource
    When I read "AGENTS.md"
    Then it names the tools "design_schema", "validate_schema", "scaffold_api", "setup_auth", "start_dev_server", "deploy_api", "diagnose" and "report_issue"
    And it names the schema tools "get_schema", "add_entity" and "add_field"
    And it names the resource "apso://current-schema"

  @api @critical @negative
  Scenario: [6.7] The rules link points at the page that resolves
    When I read "AGENTS.md", "CLAUDE.md" and ".github/copilot-instructions.md"
    Then each links to "https://docs.apso.ai/agents/rules"
    And none contains "https://docs.apso.ai/rules"

  @api @critical @positive
  Scenario: [6.8] The scopeBy rule states the shipped Python enforcement
    When I read "AGENTS.md" and ".github/copilot-instructions.md"
    Then each says generated services enforce "scopeBy" when auth is configured
    And each says code in "app/extensions/" checks tenant access by hand
    And neither contains "not shipped yet"

  @api @regression @edge-case
  Scenario: [6.9] Paths named in the files match the template layout
    When I read "AGENTS.md", "CLAUDE.md" and ".github/copilot-instructions.md"
    Then each names "app/autogen/" and "app/extensions/"
    And none contains "src/autogen" or "src/extensions"
    And the directories "app/autogen/models", "app/autogen/routers", "app/autogen/schemas", "app/autogen/services" and "app/extensions/middleware" exist in the template
    And ".apsorc" has "rootFolder" "app" and "autogenFolder" "autogen"

  @api @regression @negative
  Scenario: [6.10] No TypeScript leftovers or stale claims remain
    When I read "AGENTS.md", "CLAUDE.md" and ".github/copilot-instructions.md"
    Then none contains "deleted and rewritten", "controllers", "DTOs" or "then build"
    And ".github/copilot-instructions.md" contains "start the app"

  @api @regression @positive
  Scenario: [6.11] AGENTS.md explains migrations and route overrides for Python
    When I read "AGENTS.md"
    Then it contains "alembic upgrade head"
    And it says "apso deploy" applies migrations
    And it says to register your own APIRouter before "autogen_router" in "app/main.py"

  @api @regression @edge-case
  Scenario: [6.12] The guidance tests skip once the repo holds a user's schema
    Given ".apsorc" has a non-empty "entities" list
    When I run "python3 -m pytest -q"
    Then the tests in "tests/test_agent_guidance.py" are reported as skipped
