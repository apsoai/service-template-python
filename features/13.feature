@issue-13
Feature: CI workflow for Python template checks
  As a repository maintainer
  I want a GitHub Actions workflow that runs pytest and Ruff on pull requests and pushes to main
  So that failed checks appear on pull requests before merge

  Background:
    Given the repository root is "apsoai/service-template-python"
    And ".github/workflows/ci.yml" exists at ".github/workflows/ci.yml"

  @e2e @smoke @positive
  Scenario: [13.1] Configure pull request checks and verify successful isolated tools
    When I parse ".github/workflows/ci.yml" and run isolated clean fixtures
    Then the workflow name is "ci" and the only job is "check" on "ubuntu-latest"
    And job "check" sets "timeout-minutes" to 15 and omits "services" and "concurrency"
    And step 1 uses "actions/checkout@v4"
    And step 2 uses "actions/setup-python@v5" with "python-version" "3.12" and no cache keys
    And step 3 runs 'python -m pip install -e ".[dev]"'
    And step 4 runs "pytest -q" and step 5 runs "ruff check ."
    And the workflow defines exactly 5 steps in that order
    And job "check" and all 5 steps omit "if" and reject failure suppression
    And both isolated fixture commands exit with status 0
    And the isolated pytest command executes 1 fixture test

  @e2e @critical @positive
  Scenario: [13.2] Configure main push checks and keep secret scanning intact
    When I inspect the push trigger and run isolated clean fixtures
    Then "on.push" equals {"branches": ["main"]}
    And both isolated fixture commands exit with status 0
    And the isolated pytest command executes 1 fixture test
    And ".github/workflows/secret-scan.yml" exists at ".github/workflows/secret-scan.yml"
    And ".github/workflows/secret-scan.yml" defines job "secret-scan"
    And a separate git diff check confirms that ".github/workflows/secret-scan.yml" stays unchanged

  @e2e @critical @negative
  Scenario: [13.3] Preserve pytest failure status without suppression
    Given a clean isolated pytest fixture exits with status 0
    When I replace the fixture assertion with "assert False"
    Then step 4 runs "pytest -q" exactly
    And job "check" and step 4 omit "if" and reject failure suppression
    And the isolated pytest command exits with status 1 and reports the fixture AssertionError

  @e2e @critical @negative
  Scenario: [13.4] Preserve Ruff failure status without suppression
    Given a clean isolated Python fixture passes Ruff with status 0
    When I add an unused import to that fixture file
    Then step 5 runs "ruff check ." exactly
    And job "check" and step 5 omit "if" and reject failure suppression
    And the isolated Ruff command exits with status 1 and reports "F401"

  @e2e @regression @edge-case
  Scenario: [13.5] Limit push triggers to main, leave pull requests unfiltered, and restrict permissions
    When I inspect the trigger and permissions sections of ".github/workflows/ci.yml"
    Then the only trigger events are "pull_request" and "push"
    And "on.push" equals {"branches": ["main"]}
    And "on.pull_request" is null or an empty mapping
    And "permissions" equals {"contents": "read"}
