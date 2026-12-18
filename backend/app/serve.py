"""Single-process production entry point behind an HTTPS terminator."""

import logging
import os
from pathlib import Path

import uvicorn


class SafeErrors(logging.Filter):
    def filter(self, record):
        if record.exc_info:
            record.msg = "Application error (%s)"
            record.args = (record.exc_info[0].__name__,)
            record.exc_info = record.exc_text = None
        elif record.levelno >= logging.WARNING:
            record.msg, record.args = "Server warning or error", ()
        return True


if __name__ == "__main__":
    from app.core.config import get_settings

    if get_settings().app_environment != "production":
        raise SystemExit("Expected APP_ENVIRONMENT=production")
    if not Path("dist/index.html").is_file():
        raise SystemExit("Missing frontend build")
    logging.getLogger("sqlalchemy.pool").setLevel(logging.CRITICAL)
    logging.getLogger("uvicorn.error").addFilter(SafeErrors())
    logging.getLogger("uvicorn").addFilter(SafeErrors())
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")),
                workers=1, proxy_headers=False, access_log=False)
