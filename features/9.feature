@issue-9
Feature: SQL statement text stays off exported spans by default
  As an Apso service owner whose traces go to an Apso collector
  I want exported spans to carry no SQL statement text or SQL error literals unless I set APSO_TRACE_SQL
  So that customer data in SQL literals does not leave the service in traces

  Background:
    Given setup_tracing runs with OTEL_ENABLED "true" and OTLPSpanExporter replaced by an in-memory exporter
    And a sync SQLAlchemy engine on "sqlite:///:memory:" with StaticPool and check_same_thread False is passed to setup_tracing
    And the engine has table "users" with a unique text column "email"

  @api @critical @security
  Scenario: [9.1] A query span carries no statement text by default
    Given APSO_TRACE_SQL is unset
    When the engine runs "INSERT INTO users VALUES ('alice@example.com')"
    And the tracer provider is flushed
    Then the exported span has no "db.statement" attribute
    And the exported span has no "db.query.text" attribute
    And no exported span attribute value contains "alice@example.com"

  @api @smoke @positive
  Scenario: [9.2] A query span keeps its name and timing by default
    Given APSO_TRACE_SQL is unset
    When the engine runs "SELECT email FROM users"
    And the tracer provider is flushed
    Then the exported span is named "SELECT :memory:"
    And the exported span has "db.system" "sqlite"
    And the exported span end time is not before its start time

  @api @critical @positive
  Scenario: [9.3] APSO_TRACE_SQL=true keeps statement text and database error text
    Given APSO_TRACE_SQL is "true"
    When the engine runs "INSERT INTO users VALUES ('alice@example.com')"
    And a span with attribute "db.system" "postgresql" has error status "Key (email)=(alice@example.com) already exists" and is exported
    Then the exported query span has a "db.statement" attribute containing "alice@example.com"
    And the exported "postgresql" span keeps the status description "Key (email)=(alice@example.com) already exists"

  @api @regression @negative
  Scenario Outline: [9.4] A value that is not truthy keeps statement capture off
    Given APSO_TRACE_SQL is "<value>"
    When the engine runs "INSERT INTO users VALUES ('alice@example.com')"
    And the tracer provider is flushed
    Then the exported span has no "db.statement" attribute

    Examples:
      | value  |
      | false  |
      | 0      |
      | no     |
      |        |
      | on     |
      | random |

  @api @regression @edge-case
  Scenario Outline: [9.5] Every truthy value turns statement capture on
    Given APSO_TRACE_SQL is "<value>"
    When the engine runs "INSERT INTO users VALUES ('alice@example.com')"
    And the tracer provider is flushed
    Then the exported span has a "db.statement" attribute containing "alice@example.com"

    Examples:
      | value  |
      | true   |
      | TRUE   |
      |  Yes   |
      | yes    |
      | 1      |

  @api @critical @security
  Scenario: [9.6] SQL error text is stripped from database spans and from the request span by default
    Given APSO_TRACE_SQL is unset
    And a FastAPI app passed to setup_tracing has route "/users" that inserts "alice@example.com" twice with a bound parameter
    And a span with attribute "db.system" "postgresql" has error status "Key (email)=(alice@example.com) already exists" and an exception event for that text
    When I GET "/users" with TestClient raise_server_exceptions False and the response status is 500
    And the "postgresql" span is exported
    And the tracer provider is flushed
    Then every exported database span with error status keeps status code ERROR with no status description
    And the "GET /users" span keeps status code ERROR with no status description
    And the "GET /users" exception event keeps "exception.type" "sqlalchemy.exc.IntegrityError" and has no "exception.message" or "exception.stacktrace"
    And the "postgresql" span exception event keeps "exception.type" and has no "exception.message" or "exception.stacktrace"
    And no exported span name, attribute value, status description or event attribute value contains "alice@example.com" or "[SQL:"

  @api @critical @security
  Scenario: [9.7] A database span name never carries a literal from a compact statement
    Given APSO_TRACE_SQL is unset
    When the engine runs "SELECT('alice@example.com')"
    And the tracer provider is flushed
    Then the exported span is named "SELECT :memory:"
    And no exported span name or attribute value contains "alice@example.com"

  @api @regression @edge-case
  Scenario: [9.8] Spans that are not database spans keep their error details
    Given APSO_TRACE_SQL is unset
    When a span with attribute "http.route" "/api/users", error status "boom" and an exception event for ValueError("boom") is exported
    Then the exported span keeps "http.route" "/api/users"
    And the exported span keeps the status description "boom"
    And the exported exception event keeps "exception.message" "boom"

  @api @regression @edge-case
  Scenario: [9.9] The redacting exporter forwards results without changing the original spans
    Given APSO_TRACE_SQL is unset
    And an inner exporter returns SpanExportResult.FAILURE from export, False from force_flush and records each shutdown call
    When the redacting exporter exports a batch of one span with "db.statement" "SELECT 1" and "db.system" "sqlite" and one span with only "http.route" "/health"
    Then the inner exporter receives 2 spans
    And the received "/health" span keeps "http.route" "/health"
    And the received database span has no "db.statement" attribute
    And the original database span still has "db.statement" "SELECT 1"
    And each received span has the same name, context, parent, kind, start time, end time, resource and instrumentation scope as its original
    And export returns SpanExportResult.FAILURE
    And force_flush returns False
    And shutdown calls the inner exporter shutdown once

  @api @critical @security
  Scenario: [9.10] Stable semantic convention attributes and scope-only database spans are redacted
    Given APSO_TRACE_SQL is unset
    When a span with "db.system.name" "postgresql", "db.query.text" "SELECT 'alice@example.com'", "db.query.parameter.0" "alice@example.com" and "db.operation.name" "SELECT('alice@example.com')" is exported
    And a span from instrumentation scope "opentelemetry.instrumentation.sqlalchemy" with no "db.system" attribute and "db.statement" "SELECT 'alice@example.com'" is exported
    Then neither exported span has a "db.statement", "db.query.text" or "db.query.parameter.0" attribute
    And the first exported span has "db.operation.name" "SELECT"
    And the first exported span keeps "db.system.name" "postgresql"

  @api @critical @security
  Scenario: [9.11] SQL error text is stripped from request spans with a chained error or with no exception event
    Given APSO_TRACE_SQL is unset
    When a span with "http.route" "/users" has an exception event of type "builtins.ValueError" whose "exception.stacktrace" contains "[SQL: INSERT INTO users VALUES (?)]" and "alice@example.com"
    And a span with "http.route" "/orders" has error status "IntegrityError: UNIQUE failed [SQL: INSERT INTO orders VALUES (?)] [parameters: ('alice@example.com',)]" and no events
    And request spans have bare "IntegrityError", "UniqueViolationError" and "NoResultFound" status descriptions with "alice@example.com" and no events
    And all spans are exported
    Then the "/users" exception event keeps "exception.type" "builtins.ValueError" and has no "exception.message" or "exception.stacktrace"
    And the "/orders" span keeps status code ERROR with no status description
    And no exported value contains "alice@example.com"
