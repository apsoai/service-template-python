@issue-22
Feature: Generated Python service with a storage declaration
  As a developer of a generated Python service
  I want the template to operate with a storage declaration and without one
  So that I can use Apso storage and keep provider credentials out of my service

  @e2e @smoke @positive
  Scenario: [22.1] Start a generated service that declares a storage bucket
    Given a temporary copy of the template has entity "Invoice" and storage bucket "invoices" with public false in ".apsorc"
    When I run "apso generate" in that directory
    Then the command exits with status 0
    When I start "uvicorn app.main:app" in that directory
    Then GET "/health" returns status 200 with JSON {"status": "ok"}
    And GET "/openapi.json" returns the path "/api/invoices"

  @e2e @critical @positive
  Scenario: [22.2] Start a generated service that declares no storage
    Given a temporary copy of the template has entity "Invoice" and no "storage" key in ".apsorc"
    When I run "apso generate" in that directory
    Then the command exits with status 0
    And ".apsorc" has no "storage" key
    When I start "uvicorn app.main:app" in that directory
    Then GET "/health" returns status 200 with JSON {"status": "ok"}
    And GET "/openapi.json" returns the path "/api/invoices"

  @e2e @critical @security
  Scenario: [22.3] Find no Cloudflare R2 setting name in the generated files
    Given a temporary copy of the template has entity "Invoice" and storage bucket "invoices" with public false in ".apsorc"
    When I run "apso generate" in that directory
    Then the command exits with status 0
    And "app/autogen/models/invoice.py" exists
    And no file in that directory contains "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_ACCOUNT_ID" or "R2_BUCKET"

  @e2e @regression @positive
  Scenario: [22.4] Keep the storage declaration after a second generation
    Given a temporary copy of the template has entity "Invoice" and storage bucket "invoices" with public false in ".apsorc"
    And I run "apso generate" in that directory
    And I add the text field "note" to entity "Invoice" in ".apsorc"
    And the test records the bytes of ".apsorc"
    When I run "apso generate" in that directory again
    Then the command exits with status 0
    And "app/autogen/models/invoice.py" contains the column "note: Mapped[str]"
    And ".apsorc" has the recorded bytes
    And the "storage" value in ".apsorc" is {"buckets": [{"name": "invoices", "public": false}]}

  @e2e @critical @negative @security
  Scenario: [22.5] Reject a storage declaration that contains a provider credential
    Given a temporary copy of the template has entity "Invoice" and storage bucket "invoices" with public false in ".apsorc"
    And that bucket has the property "credentials" with value {"token": "provider-secret-fixture"}
    And the test records the path and bytes of each file in that directory
    When I run "apso generate" in that directory
    Then the command exits with status 1
    And the command output contains "storage.buckets[0] has an unknown field"
    And the command output does not contain "provider-secret-fixture"
    And the files in that directory have the recorded paths and bytes

  @api @regression @positive
  Scenario: [22.6] Sign an application token that has the contract fields
    Given the test creates an ES256 key pair at run time
    When the test signs a token for service "10", environment "staging", subject "u1" and tenant "tenant-a"
    Then the public key verifies the token with algorithm "ES256"
    And "iss" is "apso:service:10:staging" and "aud" is "apso-storage"
    And "serviceId" is the string "10" and "environmentId" is "staging"
    And "sub" is "u1" and "tenantId" is "tenant-a"
    And "exp" is the integer that is 300 seconds after the time of signature

  @api @critical @negative @security
  Scenario: [22.7] Fail verification of an application token after its expiry time
    Given the test creates an ES256 key pair at run time
    And the test signs a token with the contract fields and an "exp" value 1 second before the current time
    When the public key verifies the token with a clock tolerance of 0 seconds
    Then the verification fails with "ExpiredSignatureError"
