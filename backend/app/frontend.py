"""Expose only build artifacts and known React navigation paths."""

from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware


def configure_frontend(app: FastAPI, root: Path) -> None:
    origins = app.state.settings.allowed_frontend_origins
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlsplit(o).hostname for o in origins],
                       www_redirect=False)

    def index():
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    for route in ("", "dashboard", "transactions", "budgets", "savings-goals", "assistant", "settings"):
        app.add_api_route("/" + route, index, methods=["GET", "HEAD"], include_in_schema=False)

    @app.get("/{name}.svg", include_in_schema=False)
    def icon(name: str):
        if name not in {"favicon", "icons"}:
            raise HTTPException(404)
        return FileResponse(root / f"{name}.svg")

    app.mount("/assets", StaticFiles(directory=root / "assets", check_dir=False))
