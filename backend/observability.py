"""Error logging and optional Sentry reporting for SiteForge.

Set SENTRY_DSN to send unhandled errors and failed Stripe webhook
processing to Sentry. Without it, errors go to the server log as JSON
lines that the host can collect.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from typing import Any

logger = logging.getLogger("siteforge")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.propagate = False

_sentry_ready = False
_sentry_failed = False


def _sentry() -> bool:
    global _sentry_ready, _sentry_failed
    if _sentry_ready:
        return True
    if _sentry_failed:
        return False
    dsn = (os.environ.get("SENTRY_DSN") or "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=dsn,
            environment=(os.environ.get("SENTRY_ENVIRONMENT") or "production").strip(),
            traces_sample_rate=0.0,
            send_default_pii=False,
        )
        _sentry_ready = True
        return True
    except Exception as exc:  # noqa: BLE001 - alerting must never break the app
        _sentry_failed = True
        logger.error(
            json.dumps(
                {"level": "error", "message": "Sentry setup failed", "error": repr(exc)}
            )
        )
        return False


def init_error_reporting() -> bool:
    """Turn on Sentry when SENTRY_DSN is set. Returns True when ready."""
    ready = _sentry()
    if ready:
        log_info("Error reporting is on", service="sentry")
    return ready


def _write(level: str, message: str, **fields: Any) -> None:
    payload = {"level": level, "message": message, **fields}
    line = json.dumps(payload, default=str)
    if level == "error":
        logger.error(line)
    else:
        logger.info(line)


def log_info(message: str, **fields: Any) -> None:
    _write("info", message, **fields)


def log_error(message: str, **fields: Any) -> None:
    _write("error", message, **fields)
    if _sentry():
        try:
            import sentry_sdk

            sentry_sdk.capture_message(message, level="error")
        except Exception:  # noqa: BLE001
            pass


def report_exception(exc: BaseException, message: str, **fields: Any) -> None:
    _write("error", message, error=repr(exc), **fields)
    if _sentry():
        try:
            import sentry_sdk

            sentry_sdk.capture_exception(exc)
        except Exception:  # noqa: BLE001
            pass
