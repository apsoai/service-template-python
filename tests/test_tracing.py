import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.observability import tracing


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    for v in (
        "OTEL_ENABLED",
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "APSO_TELEMETRY",
        "APSO_TRACE_SQL",
    ):
        monkeypatch.delenv(v, raising=False)
    yield
    tracing.shutdown_tracing()


def test_off_by_default():
    assert tracing._tracing_enabled() is False


def test_endpoint_enables_and_kill_switch_wins(monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318")
    assert tracing._tracing_enabled() is True
    monkeypatch.setenv("APSO_TELEMETRY", "off")
    assert tracing._tracing_enabled() is False


def test_identity_env_beats_apsorc(monkeypatch, tmp_path):
    (tmp_path / ".apsorc").write_text(
        '{"serviceName":"from-file","serviceId":"1","workspaceId":"9"}'
    )
    monkeypatch.setattr(
        tracing,
        "_read_apsorc",
        lambda: {"serviceName": "from-file", "serviceId": "1", "workspaceId": "9"},
    )
    for v in (
        "OTEL_SERVICE_NAME",
        "APP_NAME",
        "SERVICE_ID",
        "APSO_WORKSPACE_ID",
    ):
        monkeypatch.delenv(v, raising=False)
    assert tracing._service_name() == "from-file"
    assert tracing._identity_attributes()["apso.service.id"] == "1"
    assert tracing._identity_attributes()["apso.workspace.id"] == "9"
    monkeypatch.setenv("APSO_SERVICE_ID", "stack-id")  # access-token audience, not the id
    monkeypatch.setenv("SERVICE_ID", "42")
    assert tracing._identity_attributes()["apso.service.id"] == "42"


def test_request_produces_span_when_set_up_before_serving(monkeypatch):
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318")
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"ok": True}

    assert tracing.setup_tracing(app) is True
    mem = InMemorySpanExporter()
    tracing._provider.add_span_processor(SimpleSpanProcessor(mem))
    with TestClient(app) as c:
        assert c.get("/ping").status_code == 200
    assert any("/ping" in s.name for s in mem.get_finished_spans())


# --- Issue #9: SQL statement text stays off exported spans by default -------

ALICE = "alice@example.com"
PG_ERROR = "Key (email)=(alice@example.com) already exists"


@pytest.fixture
def otel(monkeypatch):
    """Run setup_tracing with an in-memory exporter in place of OTLPSpanExporter."""
    from opentelemetry.exporter.otlp.proto.http import trace_exporter
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import StaticPool

    mem = InMemorySpanExporter()
    monkeypatch.setattr(trace_exporter, "OTLPSpanExporter", lambda *a, **k: mem)
    monkeypatch.setenv("OTEL_ENABLED", "true")
    engine = create_engine(
        "sqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (email TEXT UNIQUE)"))

    class Harness:
        def __init__(self):
            self.mem = mem
            self.engine = engine
            self.app = FastAPI()

        def setup(self):
            assert tracing.setup_tracing(self.app, self.engine) is True

        def run(self, sql):
            with self.engine.begin() as conn:
                conn.execute(text(sql))

        def flush(self):
            assert tracing._provider.force_flush()
            return list(self.mem.get_finished_spans())

        def tracer(self, scope="tests.issue9"):
            return tracing._provider.get_tracer(scope)

    h = Harness()
    yield h
    SQLAlchemyInstrumentor().uninstrument()
    engine.dispose()


def _sql_spans(spans):
    """SQLite query spans, without the instrumentor's "connect" span."""
    return [
        s for s in spans
        if (s.attributes or {}).get("db.system") == "sqlite" and s.name != "connect"
    ]


def _values(span):
    """Every string the span would export: name, attributes, status, events."""
    out = [span.name]
    out += [str(v) for v in (span.attributes or {}).values()]
    if span.status.description:
        out.append(span.status.description)
    for event in span.events:
        out += [str(v) for v in (event.attributes or {}).values()]
    return out


def _error_span(tracer, name, attrs, description, exc=None):
    from opentelemetry.trace import Status, StatusCode

    with tracer.start_as_current_span(name, attributes=attrs) as span:
        if exc is not None:
            span.record_exception(exc)
        span.set_status(Status(StatusCode.ERROR, description))


def test_9_1_query_span_carries_no_statement_text_by_default(otel):
    otel.setup()
    otel.run(f"INSERT INTO users VALUES ('{ALICE}')")
    spans = _sql_spans(otel.flush())
    assert spans
    for span in spans:
        assert "db.statement" not in span.attributes
        assert "db.query.text" not in span.attributes
        assert not any(ALICE in v for v in map(str, span.attributes.values()))


def test_9_2_query_span_keeps_name_and_timing_by_default(otel):
    otel.setup()
    otel.run("SELECT email FROM users")
    [span] = _sql_spans(otel.flush())
    assert span.name == "SELECT :memory:"
    assert span.attributes["db.system"] == "sqlite"
    assert span.end_time >= span.start_time


def test_9_3_trace_sql_true_keeps_statement_and_error_text(otel, monkeypatch):
    monkeypatch.setenv("APSO_TRACE_SQL", "true")
    otel.setup()
    otel.run(f"INSERT INTO users VALUES ('{ALICE}')")
    _error_span(otel.tracer(), "INSERT apso_db", {"db.system": "postgresql"}, PG_ERROR)
    spans = otel.flush()
    [query] = _sql_spans(spans)
    assert ALICE in query.attributes["db.statement"]
    [pg] = [s for s in spans if s.attributes.get("db.system") == "postgresql"]
    assert pg.status.description == PG_ERROR


@pytest.mark.parametrize("value", ["false", "0", "no", "", "on", "random"])
def test_9_4_value_that_is_not_truthy_keeps_capture_off(otel, monkeypatch, value):
    monkeypatch.setenv("APSO_TRACE_SQL", value)
    otel.setup()
    otel.run(f"INSERT INTO users VALUES ('{ALICE}')")
    [span] = _sql_spans(otel.flush())
    assert "db.statement" not in span.attributes


@pytest.mark.parametrize("value", ["true", "TRUE", " Yes", "yes", "1"])
def test_9_5_every_truthy_value_turns_capture_on(otel, monkeypatch, value):
    monkeypatch.setenv("APSO_TRACE_SQL", value)
    otel.setup()
    otel.run(f"INSERT INTO users VALUES ('{ALICE}')")
    [span] = _sql_spans(otel.flush())
    assert ALICE in span.attributes["db.statement"]


def test_9_6_sql_error_text_stripped_from_db_and_request_spans(otel):
    from opentelemetry.trace import StatusCode
    from sqlalchemy import text

    @otel.app.get("/users")
    def create_twice():
        with otel.engine.begin() as conn:
            for _ in range(2):
                conn.execute(text("INSERT INTO users VALUES (:e)"), {"e": ALICE})
        return {"ok": True}

    otel.setup()
    client = TestClient(otel.app, raise_server_exceptions=False)
    assert client.get("/users").status_code == 500
    _error_span(
        otel.tracer(), "INSERT apso_db", {"db.system": "postgresql"}, PG_ERROR,
        exc=Exception(PG_ERROR),
    )
    spans = otel.flush()

    db_errors = [
        s for s in spans
        if tracing._is_db_span(s) and s.status.status_code is StatusCode.ERROR
    ]
    assert len(db_errors) >= 2
    for span in db_errors:
        assert span.status.description is None

    [request] = [s for s in spans if s.name == "GET /users"]
    assert request.status.status_code is StatusCode.ERROR
    assert request.status.description is None
    [event] = [e for e in request.events if e.name == "exception"]
    assert event.attributes["exception.type"] == "sqlalchemy.exc.IntegrityError"
    assert "exception.message" not in event.attributes
    assert "exception.stacktrace" not in event.attributes

    [pg] = [s for s in spans if s.attributes.get("db.system") == "postgresql"]
    [pg_event] = [e for e in pg.events if e.name == "exception"]
    assert "exception.type" in pg_event.attributes
    assert "exception.message" not in pg_event.attributes
    assert "exception.stacktrace" not in pg_event.attributes

    for span in spans:
        for value in _values(span):
            assert ALICE not in value
            assert "[SQL:" not in value


def test_9_7_db_span_name_never_carries_literal_from_compact_statement(otel):
    otel.setup()
    otel.run(f"SELECT('{ALICE}')")
    [span] = _sql_spans(otel.flush())
    assert span.name == "SELECT :memory:"
    assert ALICE not in span.name
    assert not any(ALICE in v for v in map(str, span.attributes.values()))


def test_9_8_spans_that_are_not_db_spans_keep_error_details(otel):
    otel.setup()
    _error_span(
        otel.tracer(), "GET /api/users", {"http.route": "/api/users"}, "boom",
        exc=ValueError("boom"),
    )
    [span] = otel.flush()
    assert span.attributes["http.route"] == "/api/users"
    assert span.status.description == "boom"
    [event] = [e for e in span.events if e.name == "exception"]
    assert event.attributes["exception.message"] == "boom"


def test_9_9_redacting_exporter_forwards_results_without_changing_originals():
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
    from opentelemetry.sdk.util.instrumentation import InstrumentationScope
    from opentelemetry.trace import SpanContext, SpanKind, TraceFlags

    class Inner(SpanExporter):
        def __init__(self):
            self.received = []
            self.shutdowns = 0

        def export(self, spans):
            self.received.extend(spans)
            return SpanExportResult.FAILURE

        def force_flush(self, timeout_millis=30000):
            return False

        def shutdown(self):
            self.shutdowns += 1

    def ctx(span_id):
        return SpanContext(0xABC, span_id, is_remote=False, trace_flags=TraceFlags(1))

    resource = Resource.create({"service.name": "t"})
    scope = InstrumentationScope("tests.issue9", "1.0")
    db = ReadableSpan(
        name="SELECT apso_db", context=ctx(2), parent=ctx(1), resource=resource,
        attributes={"db.statement": "SELECT 1", "db.system": "sqlite"},
        kind=SpanKind.CLIENT, start_time=10, end_time=20, instrumentation_scope=scope,
    )
    health = ReadableSpan(
        name="GET /health", context=ctx(3), parent=None, resource=resource,
        attributes={"http.route": "/health"},
        kind=SpanKind.SERVER, start_time=5, end_time=30, instrumentation_scope=scope,
    )
    inner = Inner()
    exporter = tracing.SqlRedactingSpanExporter(inner)

    assert exporter.export([db, health]) is SpanExportResult.FAILURE
    assert len(inner.received) == 2
    got_db, got_health = inner.received
    assert got_health.attributes["http.route"] == "/health"
    assert "db.statement" not in got_db.attributes
    assert db.attributes["db.statement"] == "SELECT 1"
    for got, orig in ((got_db, db), (got_health, health)):
        assert got.name == orig.name
        assert got.context == orig.context
        assert got.parent == orig.parent
        assert got.kind == orig.kind
        assert got.start_time == orig.start_time
        assert got.end_time == orig.end_time
        assert got.resource == orig.resource
        assert got.instrumentation_scope == orig.instrumentation_scope
    assert exporter.force_flush() is False
    exporter.shutdown()
    assert inner.shutdowns == 1


def test_9_10_stable_semconv_and_scope_only_db_spans_are_redacted(otel):
    otel.setup()
    with otel.tracer().start_as_current_span(
        "SELECT('alice@example.com') apso_db",
        attributes={
            "db.system.name": "postgresql",
            "db.query.text": f"SELECT '{ALICE}'",
            "db.query.parameter.0": ALICE,
            "db.operation.name": f"SELECT('{ALICE}')",
        },
    ):
        pass
    with otel.tracer("opentelemetry.instrumentation.sqlalchemy").start_as_current_span(
        "SELECT apso_db", attributes={"db.statement": f"SELECT '{ALICE}'"}
    ):
        pass
    first, second = otel.flush()
    for span in (first, second):
        for key in ("db.statement", "db.query.text", "db.query.parameter.0"):
            assert key not in span.attributes
        assert not any(ALICE in v for v in _values(span))
    assert first.attributes["db.operation.name"] == "SELECT"
    assert first.attributes["db.system.name"] == "postgresql"


@pytest.mark.parametrize(
    "orders_error",
    [
        f"IntegrityError: UNIQUE failed [SQL: INSERT INTO orders VALUES (?)] [parameters: ('{ALICE}',)]",
        f"IntegrityError: duplicate key {ALICE}",
        f"UniqueViolationError: duplicate key {ALICE}",
        f"(UniqueViolationError): duplicate key {ALICE}",
        f"NoResultFound: No row for {ALICE}",
    ],
)
def test_9_11_sql_error_text_stripped_from_chained_or_eventless_request_spans(
    otel, orders_error
):
    from opentelemetry.trace import Status, StatusCode

    otel.setup()
    tracer = otel.tracer()
    with tracer.start_as_current_span(
        "POST /users", attributes={"http.route": "/users"}
    ) as span:
        span.add_event(
            "exception",
            {
                "exception.type": "builtins.ValueError",
                "exception.message": "wrapped",
                "exception.stacktrace": (
                    "sqlalchemy.exc.IntegrityError: UNIQUE failed\n"
                    f"[SQL: INSERT INTO users VALUES (?)]\n[parameters: ('{ALICE}',)]"
                ),
            },
        )
        span.set_status(Status(StatusCode.ERROR, "ValueError: wrapped"))
    with tracer.start_as_current_span(
        "POST /orders", attributes={"http.route": "/orders"}
    ) as span:
        span.set_status(Status(StatusCode.ERROR, orders_error))
    spans = otel.flush()
    [users] = [s for s in spans if s.attributes.get("http.route") == "/users"]
    [event] = [e for e in users.events if e.name == "exception"]
    assert event.attributes["exception.type"] == "builtins.ValueError"
    assert "exception.message" not in event.attributes
    assert "exception.stacktrace" not in event.attributes
    [orders] = [s for s in spans if s.attributes.get("http.route") == "/orders"]
    assert orders.status.status_code is StatusCode.ERROR
    assert orders.status.description is None
    for span in spans:
        assert not any(ALICE in v for v in _values(span))
