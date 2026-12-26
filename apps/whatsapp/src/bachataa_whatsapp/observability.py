"""Logging: Loguru for the whole process, exported in the OpenTelemetry log data model.

Never log message text, keys or phone numbers: with an endpoint set, logs leave this computer.
"""

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from bachataa_agent import BaseConfig
from loguru import logger
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor, LogRecordExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from pydantic import AnyHttpUrl, SecretStr

if TYPE_CHECKING:
    from loguru import Message, Record

CONSOLE_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> <level>{level: <8}</level> "
    "<cyan>{name}</cyan> {extra[trace_id]} <level>{message}</level>"
)
# From the OpenTelemetry log data model, by Loguru level number.
SEVERITIES = (
    (50, SeverityNumber.FATAL),
    (40, SeverityNumber.ERROR),
    (30, SeverityNumber.WARN),
    (25, SeverityNumber.INFO2),
    (20, SeverityNumber.INFO),
    (10, SeverityNumber.DEBUG),
    (0, SeverityNumber.TRACE),
)


class LogConfig(BaseConfig):
    log_level: Literal["TRACE", "DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    otel_service_name: str = "bachataa"
    # Base address of an OTLP/HTTP collector, such as http://localhost:4318. None: no export.
    otel_exporter_otlp_endpoint: AnyHttpUrl | None = None
    # A JSON object, such as {"authorization": "Bearer ..."}.
    otel_exporter_otlp_headers: dict[str, SecretStr] = {}


class _StandardLibraryHandler(logging.Handler):
    """Sends records of libraries that use `logging` to Loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        def restore_origin(target: "Record") -> None:
            target.update(name=record.name, function=record.funcName, line=record.lineno)
            target["file"].path = record.pathname

        logger.patch(restore_origin).opt(exception=record.exc_info).log(
            level, "{}", record.getMessage()
        )


def _add_trace_id(record: "Record") -> None:
    context = trace.get_current_span().get_span_context()
    record["extra"]["trace_id"] = trace.format_trace_id(context.trace_id) if context.is_valid else "-"


def _otel_sink(provider: LoggerProvider):
    def sink(message: "Message") -> None:
        record = message.record
        level, error = record["level"], record["exception"]
        provider.get_logger(record["name"] or "root").emit(
            timestamp=int(record["time"].timestamp() * 1_000_000) * 1000,
            severity_number=next(s for number, s in SEVERITIES if level.no >= number),
            severity_text=level.name,
            body=record["message"],
            # The trace and span are taken from the current context, as proper fields.
            attributes={
                "code.function.name": record["function"],
                "code.file.path": record["file"].path,
                "code.line.number": record["line"],
                **{k: str(v) for k, v in record["extra"].items() if k != "trace_id"},
            },
            exception=error.value if error else None,
        )

    return sink


@contextmanager
def logging_configured(
    config: LogConfig, exporter: LogRecordExporter | None = None, log_file: Path | None = None
) -> Iterator[None]:
    """Set up logging for the process, and send what is pending at the end."""
    # Spans are not exported: they give all log lines of one message the same trace ID.
    trace.set_tracer_provider(TracerProvider())

    logger.remove()
    logger.configure(patcher=_add_trace_id)
    # `diagnose` prints the values of variables, which can be private messages.
    safe = {"level": config.log_level, "backtrace": False, "diagnose": False}
    # `enqueue` writes from another thread, so that a slow terminal cannot block the event loop.
    logger.add(sys.stderr, format=CONSOLE_FORMAT, enqueue=True, **safe)
    if log_file is not None:
        logger.add(
            log_file,
            format=CONSOLE_FORMAT,
            enqueue=True,
            encoding="utf-8",
            rotation="10 MB",
            retention=5,
            **safe,
        )

    if exporter is None and (endpoint := config.otel_exporter_otlp_endpoint):
        exporter = OTLPLogExporter(
            endpoint=f"{str(endpoint).rstrip('/')}/v1/logs",
            headers={
                k: v.get_secret_value() for k, v in config.otel_exporter_otlp_headers.items()
            },
        )
    provider = None
    if exporter is not None:
        provider = LoggerProvider(Resource.create({"service.name": config.otel_service_name}))
        # Exports from its own thread.
        provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
        logger.add(
            _otel_sink(provider),
            # A failed export is logged; exporting that too could go on forever.
            filter=lambda r: not (r["name"] or "").startswith(("opentelemetry", "urllib3")),
            **safe,
        )

    # `force` replaces the handlers that neonize installs when imported.
    logging.basicConfig(handlers=[_StandardLibraryHandler()], level=config.log_level, force=True)
    # These log a line per request at INFO. The last three can log messages at DEBUG.
    for name in ("httpx", "httpx2", "urllib3", "huggingface_hub", "aio_pika", "aiormq", "aiosqlite"):
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        yield
    finally:
        logger.complete()
        if provider is not None:
            provider.shutdown()
