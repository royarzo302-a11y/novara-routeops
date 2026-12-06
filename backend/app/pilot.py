"""Password-protected pilot on Render: the full operator app with real rosters.

Unlike app.hosted (synthetic data only), this serves the real ingestion, geocoding and
planning flow behind one access key, so an operator can upload the day's Excel.
"""

import hmac
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.database import database, initialize
from app.geo.service import GeoSettings
from app.main import create_app
from app.pilot_seed import seed_operation

MIN_KEY_LENGTH = 32
MAX_BODY = 12 * 1024 * 1024
DEFAULT_DATABASE = "sqlite:////app/storage/routeops.db"
TILE_ORIGIN = "https://tiles.stadiamaps.com"
PUBLIC_API = {"/api/health"}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}
CSP = (
    "default-src 'self'; img-src 'self' data: blob:; "
    f"connect-src 'self' {TILE_ORIGIN}; style-src 'self' 'unsafe-inline'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


def error(status: int, detail: str) -> JSONResponse:
    return JSONResponse(
        {"detail": detail}, status_code=status, headers={"Cache-Control": "no-store"}
    )


def pilot_settings() -> GeoSettings:
    settings = GeoSettings.from_env()
    if len(settings.token) < MIN_KEY_LENGTH:
        raise RuntimeError(f"Configura NOVARA_GEO_TOKEN con al menos {MIN_KEY_LENGTH} caracteres.")
    if settings.geocoder is None or settings.road is None:
        raise RuntimeError(
            "Configura NOVARA_ORS_API_KEY y NOVARA_GEO_EXTERNAL_AUTHORIZED=1 para ubicar y rutear."
        )
    return settings


def body_too_large(request: Request) -> JSONResponse | None:
    if request.method not in {"POST", "PUT", "PATCH"}:
        return None
    length = request.headers.get("content-length", "")
    if not length.isascii() or not length.isdecimal() or len(length) > 9:
        return error(411, "Se requiere un tamaño de solicitud explícito.")
    if int(length) > MAX_BODY:
        return error(413, "El archivo supera el límite de 12 MB.")
    return None


def create_pilot_app(web: Path, database_url: str = DEFAULT_DATABASE) -> FastAPI:
    index = web / "index.html"
    if not index.is_file() or not (web / "assets").is_dir():
        raise RuntimeError("El frontend compilado no está disponible.")
    settings = pilot_settings()
    # Mounted apps do not run their own lifespan, so prepare the database here.
    engine, sessions = database(database_url)
    initialize(engine)
    with sessions() as db:
        seed_operation(db)
    engine.dispose()

    backend = create_app(database_url, geo_settings=settings)
    expected = f"Bearer {settings.token}".encode()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path not in PUBLIC_API:
            supplied = request.headers.get("authorization", "").encode()
            if not hmac.compare_digest(supplied, expected):
                return error(401, "La clave de acceso no es válida.")
            rejected = body_too_large(request)
            if rejected:
                return rejected
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.mount("/api", backend)
    app.mount("/assets", StaticFiles(directory=web / "assets"))

    @app.get("/{path:path}")
    def home(path: str):
        if path:
            raise HTTPException(404)
        return FileResponse(
            index, headers={"Cache-Control": "no-cache", "Content-Security-Policy": CSP}
        )

    return app


def application() -> FastAPI:
    return create_pilot_app(
        Path(os.getenv("NOVARA_WEB_ROOT", "frontend/dist")),
        os.getenv("DATABASE_URL", DEFAULT_DATABASE),
    )
