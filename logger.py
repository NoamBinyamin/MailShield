
import sys
import json
import logging
import socket
import traceback

from datetime import datetime, timezone


logger = logging.getLogger("mailshield")
logger.setLevel(logging.INFO)
logger.propagate = False

# Write logs to standard output (only once, even if imported again)
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    logger.addHandler(handler)

INSTANCE = socket.gethostname()

LEVELS = logging.getLevelNamesMapping()


def log_event(
    event: str,
    level: str = "INFO",
    exc: BaseException | None = None,
    **fields
):

    # Unknown level names fall back to INFO instead of crashing
    level = level.upper()
    if level not in LEVELS:
        level = "INFO"

    # Build a structured log record
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "event": event,
        "instance": INSTANCE,
        **fields
    }

    # Include the error details when an exception is given
    if exc is not None:
        record["error_type"] = type(exc).__name__
        record["error_message"] = str(exc)
        record["traceback"] = "".join(
            traceback.format_exception(exc)
        )

    # Write each event as one JSON line; unknown types become strings
    logger.log(
        LEVELS[level],
        json.dumps(record, ensure_ascii=False, default=str)
    )
