"""
Structured Logger - JSON-formatted logging with request ID tracking.
Phase 8: Replaces print() statements with proper, searchable, structured logs.
"""

import logging
import uuid
import contextvars
try:
    from pythonjsonlogger.json import JsonFormatter
except ImportError:  # pragma: no cover
    from pythonjsonlogger.jsonlogger import JsonFormatter

# A "request ID" that automatically follows a request through the whole
# call chain, without us having to pass it as a parameter everywhere.
request_id_var = contextvars.ContextVar("request_id", default="no-request-id")


class RequestIdFilter(logging.Filter):
    """Injects the current request_id into every log record automatically."""
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True


def setup_logger(name: str = "agent") -> logging.Logger:
    """
    Creates a logger that outputs structured JSON logs to the console.
    Each log line includes: timestamp, level, message, request_id, and
    any extra fields passed in.
    """
    logger = logging.getLogger(name)

    if logger.handlers:
        # Avoid adding duplicate handlers if setup_logger() is called more than once
        return logger

    logger.setLevel(logging.INFO)

    handler = logging.StreamHandler()
    formatter = JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(request_id)s %(message)s"
    )
    handler.setFormatter(formatter)
    handler.addFilter(RequestIdFilter())

    logger.addHandler(handler)
    return logger


def new_request_id() -> str:
    """Generates a new short request ID and sets it as the current context."""
    req_id = str(uuid.uuid4())[:8]
    request_id_var.set(req_id)
    return req_id


# A single shared logger instance for the whole agent
logger = setup_logger()