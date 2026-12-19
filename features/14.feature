@issue-14
Feature: Exclude generated app/autogen/ files from ruff checks
  As a developer who uses a generated Python Apso service
  I want ruff to exclude app/autogen/ from lint checks
  So that ruff check . exits 0 after apso generate and still checks custom code

  Background:
    Given the repository root is "apsoai/service-template-python"
    And Ruff reads the copied "pyproject.toml" without cache or Git ignore rules
    And the temporary project has no Git metadata, ignore files, or nested Ruff configs

  @e2e @smoke @positive
  Scenario: [14.1] Pass ruff check . when app/autogen/ contains generated lint errors
    Given a temporary project copies "pyproject.toml" from the repository root
    And "app/autogen/models/order.py" contains an unused import that triggers "F401"
    And "app/autogen/schemas/order.py" contains a mixed-case class attribute that triggers "N815"
    And "app/autogen/routers/order.py" contains unsorted imports that trigger "I001"
    And "app/autogen/utils/query.py" contains an unused import that triggers "F401"
    And direct file checks confirm each fixture reports its stated rule code
    When I run "python -m ruff check ." in the temporary project
    Then the command exits with status 0
    And Ruff reports no lint diagnostics

  @e2e @critical @negative
  Scenario: [14.2] Fail ruff check . when code outside app/autogen/ has lint errors
    Given a temporary project copies "pyproject.toml" from the repository root
    And "app/autogen/models/order.py" contains an unused import that triggers "F401"
    And "app/extensions/sample.py" contains an unused import that triggers "F401"
    And "tests/test_sample.py" contains an unused import that triggers "F401"
    When I run "python -m ruff check ." in the temporary project
    Then the command exits with status 1
    And the diagnostics contain "F401" for "app/extensions/sample.py"
    And the diagnostics contain "F401" for "tests/test_sample.py"
    And the diagnostics contain no paths under "app/autogen/"

  @e2e @regression @edge-case
  Scenario: [14.3] Ignore app/autogen/ when ruff checks the app directory directly
    Given a temporary project copies "pyproject.toml" from the repository root
    And "app/autogen/models/order.py" contains "F401", "N815", and "I001" violations
    And "app/extensions/ok.py" contains no lint errors
    And an empty "tests" directory exists
    And a direct file check confirms "F401", "N815", and "I001" in "app/autogen/models/order.py"
    When I run "python -m ruff check app" in the temporary project
    Then the command exits with status 0
    And Ruff reports no lint diagnostics
    When I run "python -m ruff check app tests" in the temporary project
    Then the command exits with status 0
    And Ruff reports no lint diagnostics
    Given "app/extensions/sample.py" contains an unused import that triggers "F401"
    And "tests/test_sample.py" contains an unused import that triggers "F401"
    When I run "python -m ruff check app tests" in the temporary project
    Then the command exits with status 1
    And the diagnostics contain "F401" for "app/extensions/sample.py"
    And the diagnostics contain "F401" for "tests/test_sample.py"
    And the diagnostics contain no paths under "app/autogen/"

  @e2e @regression @edge-case
  Scenario: [14.4] Preserve default ruff excludes such as .venv/ alongside app/autogen/
    Given a temporary project copies "pyproject.toml" from the repository root
    And ".venv/lib/python3.12/site-packages/pkg.py" contains an unused import that triggers "F401"
    And "app/autogen/models/order.py" contains an unused import that triggers "F401"
    And direct file checks confirm each fixture reports its stated rule code
    When I run "python -m ruff check ." in the temporary project
    Then the command exits with status 0
    And Ruff reports no lint diagnostics
    When the temporary "pyproject.toml" replaces "extend-exclude" with "exclude"
    And I run "python -m ruff check ." in the temporary project
    Then the command exits with status 1
    And the diagnostics contain "F401" for ".venv/lib/python3.12/site-packages/pkg.py"
    And the diagnostics contain no paths under "app/autogen/"
