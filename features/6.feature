@issue-6
Feature: Agent guidance files for the Python service template
  As a coding agent working in a generated Python Apso service
  I want AGENTS.md, CLAUDE.md, and .github/copilot-instructions.md in the template
  So that I follow Apso rules without the MCP server connected

  @e2e @smoke @positive
  Scenario: [6.1] Add AGENTS.md, CLAUDE.md, and .github/copilot-instructions.md at template paths
    Given the repository root is "apsoai/service-template-python"
    When I inspect the committed files in the template
    Then "AGENTS.md" exists at the repository root
    And "CLAUDE.md" exists at the repository root
    And ".github/copilot-instructions.md" exists at ".github/copilot-instructions.md"
    And each file references "app/autogen/", "app/extensions/", and ".apsorc"
    And "features/6.feature" exists and contains this feature

  @e2e @critical @positive
  Scenario: [6.2] Reference verified CLI commands, MCP tools, resources, and https://docs.apso.ai/agents/rules
    Given "AGENTS.md", "CLAUDE.md", and ".github/copilot-instructions.md" exist
    When I inspect the commands, tools, resources, override warnings, and documentation links
    Then "AGENTS.md" lists "apso schema validate", "apso generate", "apso doctor", "apso migrate", "apso migrate sandbox --apply", "apso dev", and "apso deploy"
    And "AGENTS.md" states that "apso migrate sandbox --apply" updates the local snapshot only
    And "AGENTS.md" lists "design_schema", "validate_schema", "scaffold_api", "setup_auth", "start_dev_server", "deploy_api", "diagnose", and "report_issue"
    And "AGENTS.md" lists "apso://current-schema" and "apso://schema-guide"
    And all three files link to "https://docs.apso.ai/agents/rules"
    And "AGENTS.md" states that Python ignores "http": false and directs overrides to a custom APIRouter before "app.include_router(autogen_router)" in "app/main.py"
    And "AGENTS.md" warns that a custom APIRouter does not inherit "require_auth" or "require_permission" and overrides matching paths and methods only
    And "AGENTS.md" contains "Verified against apsoai/cli v1.4.0 on 2026-12-19"

  @e2e @critical @positive
  Scenario: [6.3] Record shipped Python scopeBy enforcement and pending apsoai/cli#156 guards
    Given "AGENTS.md" exists at the repository root
    When I inspect the tenant scoping rule in "AGENTS.md"
    Then "AGENTS.md" states that Python enforces "scopeBy" on generated routes
    And "AGENTS.md" cites closed "apsoai/cli#153" and open "apsoai/cli#156" for "app/extensions/"
    And "AGENTS.md" states that missing or invalid credentials return "401" before tenant checks
    And "AGENTS.md" states that authenticated service callers with "service_id" bypass tenant scoping independently of "bypassRoles"
    And "AGENTS.md" states that authenticated users matching "bypassRoles" bypass tenant scoping independently of "service_id"
    And "AGENTS.md" states that authenticated callers without an exemption who lack scope values return "403"

  @e2e @critical @negative
  Scenario: [6.4] Omit .cursor/rules/apso.mdc from the template repository
    Given the repository root is "apsoai/service-template-python"
    When I run "git ls-files .cursor/rules/apso.mdc"
    Then the command returns empty output

  @e2e @critical @negative
  Scenario: [6.5] Reject broken /rules URL and stale autogen, migrate, or scopeBy claims
    Given "AGENTS.md", "CLAUDE.md", and ".github/copilot-instructions.md" exist
    When I scan all three files for broken links, stale claims, and required rules
    Then no file contains "https://docs.apso.ai/rules"
    And no file contains "deleted and rewritten"
    And no file contains "not shipped yet"
    And no file contains "never deletes them"
    And no file contains "apso migrate --apply"
    And "AGENTS.md" mentions "Generated with Apso" stale cleanup when "entities" is non-empty and skipped when empty
    And "AGENTS.md" mentions "bi_directional": false for unidirectional "ManyToOne" and states self-references stay unidirectional
    And "AGENTS.md" warns against invented ".apsorc" syntax and destructive migration or "apso deploy" risk
    And "AGENTS.md" documents "enum" "values", SQL reserved word "table", "index": true on "ManyToOne", and lowercase module filenames for PascalCase singular entities

  @e2e @regression @edge-case
  Scenario: [6.6] Exclude em dash characters from all three guidance files
    Given "AGENTS.md", "CLAUDE.md", and ".github/copilot-instructions.md" exist
    When I inspect every character in all three files
    Then none of the three files contains the em dash character "\u2014"

  @e2e @regression @edge-case
  Scenario: [6.7] Keep CLAUDE.md as a short pointer to AGENTS.md with app/ paths
    Given "AGENTS.md", "CLAUDE.md", and ".github/copilot-instructions.md" exist
    When I inspect the length, content, and paths of all three files
    Then "CLAUDE.md" directs readers to "AGENTS.md"
    And "CLAUDE.md" has 25 lines or fewer
    And "CLAUDE.md" mentions "app/autogen/" overwrite and "Generated with Apso" stale cleanup
    And no file contains a bare "autogen/" or "extensions/" path outside fenced code blocks
