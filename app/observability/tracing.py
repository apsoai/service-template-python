"""
OpenTelemetry tracing bootstrap.

Safe by default: tracing is a no-op unless it is explicitly enabled. With no
OTLP endpoint and no enable flag set, nothing is instrumented, nothing is
exported, and startup can never block on an unreachable collector.

Enable it by setting ``OTEL_EXPORTER_OTLP_ENDPOINT`` (and optionally
``OTEL_SERVICE_NAME``), or by setting ``OTEL_ENABLED=true``. Every step is
wrapped in try/except so telemetry can never take the application down.

This mirrors the built-in OpenTelemetry wiring in the Apso TypeScript template.
"""

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional, Sequence

logger = logging.getLogger("otel")

# Module-level handle to the provider so we can flush/shutdown on app shutdown.
_provider: Optional[Any] = None

# Truthy/falsy string sets for parsing OTEL_ENABLED.
_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"0", "false", "no", "off"}


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _tracing_enabled() -> bool:
    """
    Decide whether tracing should start.

    - ``APSO_TELEMETRY=off`` always wins (kill switch).
    - ``OTEL_ENABLED`` truthy/falsy overrides endpoint detection.
    - Otherwise, tracing is enabled only when an OTLP endpoint is configured.
    """
    if _env("APSO_TELEMETRY").lower() in _FALSY:
        return False
    flag = _env("OTEL_ENABLED").lower()
    if flag in _TRUTHY:
        return True
    if flag in _FALSY:
        return False
    return bool(_env("OTEL_EXPORTER_OTLP_ENDPOINT"))


# Values of APSO_TRACE_SQL that keep SQL text on exported spans. This set
# deliberately omits "on": SQL capture is opt-in for local debugging only.
_SQL_TRUTHY = {"1", "true", "yes"}

_SQLALCHEMY_SCOPE = "opentelemetry.instrumentation.sqlalchemy"
_DB_SYSTEM_KEYS = ("db.system", "db.system.name")
_DB_TEXT_KEYS = ("db.statement", "db.query.text")
_DB_TEXT_PREFIXES = ("db.query.parameter.",)
_DB_OPERATION_KEYS = ("db.operation", "db.operation.name")
_DB_NAME_KEYS = ("db.name", "db.namespace")
_EXCEPTION_TEXT_KEYS = ("exception.message", "exception.stacktrace")
_SQL_ERROR_TYPE_PREFIXES = ("sqlalchemy.", "asyncpg.")
_SQL_ERROR_NAME_RE = re.compile(r"^\(?(sqlalchemy|asyncpg)[.\w]*", re.IGNORECASE)
_SQL_MARKER = "[SQL:"
_LEADING_LETTERS_RE = re.compile(r"^[A-Za-z]*")


def _sql_capture_enabled() -> bool:
    """True only when APSO_TRACE_SQL is ``true``, ``1`` or ``yes`` (any case)."""
    return _env("APSO_TRACE_SQL").lower() in _SQL_TRUTHY


def _leading_letters(value: Any) -> str:
    match = _LEADING_LETTERS_RE.match(str(value))
    return match.group(0) if match else ""


def _is_db_span(span: Any) -> bool:
    attrs = span.attributes or {}
    if any(key in attrs for key in _DB_SYSTEM_KEYS):
        return True
    scope = getattr(span, "instrumentation_scope", None)
    return getattr(scope, "name", None) == _SQLALCHEMY_SCOPE


def _is_sql_error_event(event: Any) -> bool:
    if event.name != "exception":
        return False
    attrs = event.attributes or {}
    exc_type = str(attrs.get("exception.type") or "")
    if exc_type.startswith(_SQL_ERROR_TYPE_PREFIXES):
        return True
    return any(_SQL_MARKER in str(attrs.get(key) or "") for key in _EXCEPTION_TEXT_KEYS)


def _is_sql_error_text(description: Optional[str]) -> bool:
    if not description:
        return False
    if _SQL_MARKER in description or _SQL_ERROR_NAME_RE.match(description):
        return True

    from asyncpg import exceptions as asyncpg_errors
    from sqlalchemy import exc as sqlalchemy_errors

    match = re.match(r"^\(?([A-Za-z_]\w*)\b", description)
    if not match:
        return False
    for module in (sqlalchemy_errors, asyncpg_errors):
        error_type = getattr(module, match.group(1), None)
        if isinstance(error_type, type) and issubclass(error_type, Exception):
            return True
    return False


def _redacted_db_name(span: Any, attrs: dict) -> str:
    """Rebuild a DB span name as ``<operation letters> <db name>``, with no literal."""
    name = span.name or ""
    db_name = next((str(attrs[k]) for k in _DB_NAME_KEYS if attrs.get(k)), "")
    vendor = next((str(attrs[k]) for k in _DB_SYSTEM_KEYS if attrs.get(k)), "")
    if name and name in (db_name, vendor):
        return name
    first = name.split(" ", 1)[0]
    operation = _leading_letters(first)
    if operation and operation == first:
        # The instrumentor names a span "<operation> <db name>". A first token
        # of letters only holds no literal, so the name stays as it is.
        return name
    tail = db_name if db_name and name.endswith(" " + db_name) else ""
    return " ".join(part for part in (operation, tail) if part) or vendor or "db"


def _strip_exception_text(event: Any) -> Any:
    from opentelemetry.sdk.trace import Event

    attrs = {
        k: v for k, v in (event.attributes or {}).items() if k not in _EXCEPTION_TEXT_KEYS
    }
    return Event(event.name, attrs, event.timestamp)


def _redact_span(span: Any) -> Any:
    """
    Return a copy of ``span`` without SQL statement text or SQL error text.

    Return ``span`` itself when nothing needs to change. Never mutate ``span``.
    """
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.trace import Status

    is_db = _is_db_span(span)
    attrs = dict(span.attributes or {})
    events = list(span.events or ())
    status = span.status
    name = span.name
    changed = False

    if is_db:
        for key in list(attrs):
            if key in _DB_TEXT_KEYS or key.startswith(_DB_TEXT_PREFIXES):
                del attrs[key]
                changed = True
        for key in _DB_OPERATION_KEYS:
            if key in attrs:
                operation = _leading_letters(attrs[key])
                if operation:
                    attrs[key] = operation
                else:
                    del attrs[key]
                changed = True
        new_name = _redacted_db_name(span, attrs)
        if new_name != name:
            name = new_name
            changed = True

    has_sql_error = False
    for index, event in enumerate(events):
        if event.name != "exception":
            continue
        if is_db or _is_sql_error_event(event):
            has_sql_error = has_sql_error or _is_sql_error_event(event)
            if any(k in (event.attributes or {}) for k in _EXCEPTION_TEXT_KEYS):
                events[index] = _strip_exception_text(event)
                changed = True

    if status is not None and status.description:
        if is_db or has_sql_error or _is_sql_error_text(status.description):
            status = Status(status.status_code)
            changed = True

    if not changed:
        return span

    return ReadableSpan(
        name=name,
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes=attrs,
        events=events,
        links=span.links,
        kind=span.kind,
        status=status,
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


_exporter_cls: Optional[Any] = None


def _make_sql_redacting_exporter_class() -> Any:
    global _exporter_cls
    if _exporter_cls is not None:
        return _exporter_cls

    from opentelemetry.sdk.trace.export import SpanExporter

    class SqlRedactingSpanExporter(SpanExporter):
        """
        Wrap a span exporter and strip SQL statement text and SQL error text.

        Unless APSO_TRACE_SQL is truthy at export time, database spans lose
        ``db.statement``, ``db.query.text``, ``db.query.parameter.*``, status
        descriptions and exception messages, and any span with a SQL error
        loses that error text. Span names keep the operation and database name.
        """

        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def export(self, spans: Sequence[Any]) -> Any:
            if not _sql_capture_enabled():
                spans = [_redact_span(span) for span in spans]
            return self._inner.export(spans)

        def force_flush(self, timeout_millis: int = 30000) -> bool:
            return self._inner.force_flush(timeout_millis)

        def shutdown(self) -> None:
            return self._inner.shutdown()

    _exporter_cls = SqlRedactingSpanExporter
    return _exporter_cls


def __getattr__(name: str) -> Any:
    # Build the exporter class lazily so importing this module never imports
    # the OpenTelemetry SDK while tracing is off.
    if name == "SqlRedactingSpanExporter":
        return _make_sql_redacting_exporter_class()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _service_name() -> str:
    """
    Resolve the reported ``service.name``.

    Order: OTEL_SERVICE_NAME -> APP_NAME -> .apsorc serviceName -> package name.
    """
    for var in ("OTEL_SERVICE_NAME", "APP_NAME"):
        value = _env(var)
        if value:
            return value

    name = str(_read_apsorc().get("serviceName") or "").strip()
    return name or "apso-service"


def _read_apsorc() -> dict:
    """Identity the CLI wrote into .apsorc at registration. {} if unreadable."""
    try:
        apsorc = Path(__file__).resolve().parents[2] / ".apsorc"
        if apsorc.is_file():
            data = json.loads(apsorc.read_text())
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _identity_attributes() -> dict:
    """
    Apso ids attached to every trace. Deploy env wins over .apsorc, so a hosted
    deploy is authoritative and a forked repo carrying the original's ids is
    overridden.
    """
    apsorc = _read_apsorc()

    def first(*vals: Any) -> str:
        for v in vals:
            s = str(v or "").strip()
            if s:
                return s
        return ""

    attrs = {
        "apso.service.id": first(
            _env("SERVICE_ID"), apsorc.get("serviceId")
        ),
        "apso.workspace.id": first(_env("APSO_WORKSPACE_ID"), apsorc.get("workspaceId")),
        "deployment.environment": first(_env("APSO_ENVIRONMENT"), _env("ENV")),
    }
    return {k: v for k, v in attrs.items() if v}


def _service_version() -> str:
    for var in ("OTEL_SERVICE_VERSION", "APP_VERSION"):
        value = _env(var)
        if value:
            return value
    return "0.0.0"


def setup_tracing(app: Any, engine: Any = None) -> bool:
    """
    Configure OpenTelemetry tracing and auto-instrument FastAPI + SQLAlchemy.

    Returns ``True`` if tracing was enabled and wired, ``False`` otherwise.
    Never raises: any failure is logged and swallowed so it cannot take the
    application down.

    Args:
        app: The FastAPI application instance.
        engine: The SQLAlchemy engine (sync or async). Optional.
    """
    global _provider

    if not _tracing_enabled():
        logger.debug("[otel] tracing disabled (no endpoint / OTEL_ENABLED not set)")
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        service_name = _service_name()
        service_version = _service_version()

        resource = Resource.create(
            {
                "service.name": service_name,
                "service.version": service_version,
                **_identity_attributes(),
            }
        )

        provider = TracerProvider(resource=resource)

        # OTLPSpanExporter reads OTEL_EXPORTER_OTLP_ENDPOINT (and the
        # signal-specific *_TRACES_ENDPOINT / headers) from the environment.
        # BatchSpanProcessor exports on a background thread, so an unreachable
        # collector never blocks request handling or startup.
        # SqlRedactingSpanExporter strips SQL statement text and SQL error
        # text before export unless APSO_TRACE_SQL opts in.
        exporter = _make_sql_redacting_exporter_class()(OTLPSpanExporter())
        provider.add_span_processor(BatchSpanProcessor(exporter))

        trace.set_tracer_provider(provider)
        _provider = provider

        # Instrument the FastAPI app.
        try:
            FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("[otel] FastAPI instrumentation failed: %s", exc)

        # Instrument the SQLAlchemy engine. Async engines expose the underlying
        # sync engine via ``.sync_engine``, which is what the instrumentor needs.
        if engine is not None:
            try:
                target = getattr(engine, "sync_engine", engine)
                SQLAlchemyInstrumentor().instrument(engine=target, tracer_provider=provider)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("[otel] SQLAlchemy instrumentation failed: %s", exc)

        endpoint = _env("OTEL_EXPORTER_OTLP_ENDPOINT") or "(default OTLP endpoint)"
        logger.info(
            "[otel] tracing enabled (service.name=%s, endpoint=%s)",
            service_name,
            endpoint,
        )
        return True
    except Exception as exc:
        # Never let telemetry setup crash the app.
        logger.warning("[otel] tracing setup failed, continuing without it: %s", exc)
        _provider = None
        return False


def shutdown_tracing() -> None:
    """Flush and shut down the tracer provider so in-flight spans are exported."""
    global _provider

    provider = _provider
    if provider is None:
        return

    try:
        # force_flush then shutdown; both are best-effort.
        flush = getattr(provider, "force_flush", None)
        if callable(flush):
            flush()
        shutdown = getattr(provider, "shutdown", None)
        if callable(shutdown):
            shutdown()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("[otel] tracing shutdown failed: %s", exc)
    finally:
        _provider = None
