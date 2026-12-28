"""HTTP API and static frontend, all under one configurable base path."""

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date
from html import escape
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, FastAPI, Form, Header, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__, access, diffing, library, retrieval, runs
from .config import get_settings
from .db import close, connect
from .embeddings import get_embedder, index_config_id, index_settings
from .errors import AppError

log = logging.getLogger("claimgraph.api")
COOKIE = "claimgraph_session"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def current_session(
    request: Request,
    token: Annotated[str | None, Cookie(alias=COOKIE)] = None,
    marker: Annotated[str | None, Header(alias="X-ClaimGraph")] = None,
) -> UUID:
    # A custom header forces a CORS preflight, which this API never approves.
    if request.method != "GET" and marker != "1":
        raise AppError("bad_request", "Missing request header.", 403)
    with connect() as conn:
        sid = access.find_session(conn, token)
    if sid is None:
        raise AppError("no_session", "Your session has expired. Reload the page.", 401)
    return sid


Session = Annotated[UUID, Depends(current_session)]
api = APIRouter(prefix="/api")


class CollectionIn(BaseModel):
    name: Annotated[Text, Field(max_length=100)]
    description: Annotated[str, Field(max_length=500)] = ""


class ScopeIn(BaseModel):
    mode: Literal["latest", "all", "versions"] = "latest"
    version_ids: list[UUID] = Field(default_factory=list, max_length=200)


class SearchIn(BaseModel):
    query: Annotated[Text, Field(max_length=1000)]
    mode: Literal["lexical", "semantic", "hybrid"] = "hybrid"
    scope: ScopeIn = ScopeIn()


class RunIn(BaseModel):
    collection_id: UUID
    kind: Literal["ask", "claim", "change"]
    question: Annotated[Text, Field(max_length=1000)]
    scope: ScopeIn = ScopeIn()


@api.get("/session")
def get_session(response: Response,
                token: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> dict[str, Any]:
    s = get_settings()
    with connect() as conn:
        sid = access.find_session(conn, token)
        if sid is None:
            sid, token = access.create_session(conn)
            response.set_cookie(COOKIE, token, max_age=s.session_ttl_days * 86400, httponly=True,
                                secure=s.cookie_secure, samesite="strict", path=s.base_path or "/")
        return {
            "ai": runs.ai_status(conn), "runs_remaining": runs.remaining(conn, sid),
            "limits": {
                "max_upload_bytes": s.max_upload_bytes, "max_pages": s.max_pages,
                "max_collections": s.max_collections, "max_files": s.max_versions_per_session,
                "max_session_bytes": s.max_session_bytes, "session_days": s.session_ttl_days,
                "runs_per_day": s.session_runs_per_day,
            },
            "embedding": index_settings()["embedding"]["model"], "version": __version__,
        }


@api.delete("/session", status_code=204)
def delete_session(session: Session, response: Response) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE id = %s", (session,))
    response.delete_cookie(COOKIE, path=get_settings().base_path or "/")


@api.get("/collections")
def list_collections(session: Session) -> Any:
    with connect() as conn:
        return library.list_collections(conn, session)


@api.post("/collections", status_code=201)
def create_collection(session: Session, body: CollectionIn) -> Any:
    with connect() as conn:
        row = library.create_collection(conn, session, body.name, body.description)
        return {k: v for k, v in row.items() if k != "session_id"}


@api.delete("/collections/{cid}", status_code=204)
def delete_collection(session: Session, cid: UUID) -> None:
    with connect() as conn:
        access.collection(conn, session, cid, write=True)
        conn.execute("DELETE FROM collections WHERE id = %s", (cid,))


@api.get("/collections/{cid}/documents")
def list_documents(session: Session, cid: UUID) -> Any:
    with connect() as conn:
        return library.list_documents(conn, session, cid)


def _read(file: UploadFile) -> bytes:
    return file.file.read(get_settings().max_upload_bytes + 1)


def _date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise AppError("bad_date", "Enter the document date as YYYY-MM-DD.") from None


ShortForm = Annotated[str | None, Form(max_length=200)]


@api.post("/collections/{cid}/documents", status_code=201)
def upload_document(session: Session, cid: UUID, file: UploadFile, title: ShortForm = None,
                    label: ShortForm = None, document_date: ShortForm = None) -> Any:
    with connect() as conn:
        return library.add_version(conn, session, cid, data=_read(file),
                                   filename=file.filename or "", title=title, label=label,
                                   document_date=_date(document_date))


@api.post("/documents/{did}/versions", status_code=201)
def upload_version(session: Session, did: UUID, file: UploadFile, label: ShortForm = None,
                   document_date: ShortForm = None) -> Any:
    with connect() as conn:
        doc = access.document(conn, session, did, write=True)
        return library.add_version(conn, session, doc["collection_id"], data=_read(file),
                                   filename=file.filename or "", document_id=did, label=label,
                                   document_date=_date(document_date))


@api.delete("/documents/{did}", status_code=204)
def delete_document(session: Session, did: UUID) -> None:
    with connect() as conn:
        access.document(conn, session, did, write=True)
        conn.execute("DELETE FROM documents WHERE id = %s", (did,))


@api.post("/versions/{vid}/retry", status_code=202)
def retry_version(session: Session, vid: UUID) -> dict[str, str]:
    with connect() as conn:
        library.retry(conn, session, vid)
    return {"status": "queued"}


@api.get("/versions/{vid}/excerpt")
def excerpt(session: Session, vid: UUID, start: int, end: int) -> Any:
    with connect() as conn:
        return library.excerpt(conn, session, vid, start, end)


@api.get("/compare")
def compare(session: Session, old: UUID, new: UUID) -> Any:
    with connect() as conn:
        a, b = access.version(conn, session, old), access.version(conn, session, new)
        if a["document_id"] != b["document_id"] or a["id"] == b["id"]:
            raise AppError("bad_scope", "Choose two versions of the same document.")
        if a["status"] != "ready" or b["status"] != "ready":
            raise AppError("not_ready", "Both versions must finish processing first.", 409)
        hunks = diffing.compare(a, b)
        shown = hunks[:300]
        for h in shown:
            for side, v in (("before", a), ("after", b)):
                if h[side]:
                    h[side]["location"] = library.locate(conn, v, h[side]["start"],
                                                         h[side]["end"])["text"]
        brief = ("id", "number", "label", "document_date", "uploaded_at", "is_latest", "filename")
        return {"title": a["title"], "old": {k: a[k] for k in brief},
                "new": {k: b[k] for k in brief}, "hunks": shown,
                "not_shown": len(hunks) - len(shown)}


@api.post("/collections/{cid}/search")
def search(session: Session, cid: UUID, body: SearchIn) -> Any:
    with connect() as conn:
        scope = library.resolve_scope(conn, session, cid, body.scope.mode, body.scope.version_ids)
        rows = retrieval.search(conn, session, cid, [v["id"] for v in scope], body.query,
                                body.mode, k=8)
    keep = ("id", "version_id", "document_title", "version_number", "version_label", "is_latest",
            "text", "location", "char_start", "char_end")
    return [{k: r[k] for k in keep} for r in rows]


@api.post("/runs", status_code=202)
def create_run(session: Session, body: RunIn) -> dict[str, Any]:
    with connect() as conn:
        rid = runs.start(conn, session, body.collection_id, body.kind, body.question,
                         body.scope.mode, body.scope.version_ids)
    runs.submit(rid)
    return {"id": rid}


@api.get("/runs")
def list_runs(session: Session, collection_id: UUID | None = None) -> Any:
    with connect() as conn:
        return runs.list_runs(conn, session, collection_id)


@api.get("/runs/{rid}")
def get_run(session: Session, rid: UUID) -> Any:
    with connect() as conn:
        return runs.get(conn, session, rid)


@api.delete("/runs/{rid}", status_code=204)
def delete_run(session: Session, rid: UUID) -> None:
    with connect() as conn:
        access.run(conn, session, rid)
        conn.execute("DELETE FROM runs WHERE id = %s", (rid,))


@api.get("/runs/{rid}/export")
def export_run(session: Session, rid: UUID) -> PlainTextResponse:
    with connect() as conn:
        text = runs.export_markdown(runs.get(conn, session, rid))
    return PlainTextResponse(text, media_type="text/markdown", headers={
        "Content-Disposition": f'attachment; filename="claimgraph-{str(rid)[:8]}.md"'})


@api.get("/runs/{rid}/graph")
def run_graph(session: Session, rid: UUID) -> Any:
    with connect() as conn:
        return runs.graph(conn, session, [rid])


@api.get("/collections/{cid}/graph")
def collection_graph(session: Session, cid: UUID) -> Any:
    with connect() as conn:
        access.collection(conn, session, cid)
        done = [r["id"] for r in runs.list_runs(conn, session, cid) if r["status"] == "done"]
        return runs.graph(conn, session, done[:20])


# --- application ------------------------------------------------------------


class BodyLimit:
    """Reject oversized bodies while they arrive, before they reach disk."""

    def __init__(self, app: ASGIApp, limit: int):
        self.app, self.limit = app, limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or int(length) > self.limit:
            return await _error(AppError("too_large", "The upload is too large.", 413))(
                scope, receive, send)
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > self.limit:
                raise AppError("too_large", "The upload is too large.", 413)
            return message

        await self.app(scope, limited, send)


def _error(e: AppError) -> JSONResponse:
    return JSONResponse({"error": {"code": e.code, "message": e.message}}, e.status)


HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self';"
    " connect-src 'self'; img-src 'self' data:; font-src 'self'; base-uri 'self';"
    " form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    get_embedder()
    with connect() as conn:
        runs.fail_interrupted(conn)
    yield
    runs.shutdown()
    close()


def create_app() -> FastAPI:
    s = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    app = FastAPI(title="ClaimGraph", version=__version__, lifespan=lifespan, docs_url=None,
                  redoc_url=None, openapi_url=None)
    app.add_middleware(BodyLimit, limit=s.max_upload_bytes + 64 * 1024)

    @app.middleware("http")
    async def wrap(request: Request,
                   call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        started = time.monotonic()
        response = await call_next(request)
        for k, v in HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith(f"{s.base_path}/api"):
            response.headers["Cache-Control"] = "no-store"
            # Path only: no query strings, bodies, cookies or addresses.
            log.info("%s %s %d %dms", request.method, request.url.path, response.status_code,
                     (time.monotonic() - started) * 1000)
        return response

    @app.exception_handler(AppError)
    async def app_error(_r: Request, e: AppError) -> JSONResponse:
        return _error(e)

    @app.exception_handler(RequestValidationError)
    async def invalid(_r: Request, e: RequestValidationError) -> JSONResponse:
        first = e.errors()[0]
        name = first["loc"][-1] if first["loc"] else "request"
        return _error(AppError("invalid", f"Check the value for “{name}”: {first['msg']}.", 422))

    @app.exception_handler(Exception)
    async def unexpected(r: Request, e: Exception) -> JSONResponse:
        log.error("%s %s failed: %s", r.method, r.url.path, type(e).__name__)
        return _error(AppError("internal", "Something went wrong. Try again.", 500))

    root = APIRouter()

    @root.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @root.get("/ready")
    def ready() -> JSONResponse:
        try:
            with connect() as conn:
                conn.execute("SELECT 1 FROM chunks LIMIT 1")
            return JSONResponse({"status": "ready", "index_config": index_config_id()})
        except Exception:
            return JSONResponse({"status": "not ready"}, 503)

    root.include_router(api)
    app.include_router(root, prefix=s.base_path)

    if (s.static_dir / "index.html").is_file():
        page = (s.static_dir / "index.html").read_text().replace(
            "<head>", f'<head><base href="{escape(s.base_path)}/">', 1)

        @app.get(f"{s.base_path}/", response_class=HTMLResponse)
        def index() -> HTMLResponse:
            return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

        if s.base_path:
            @app.get(s.base_path)
            def slash() -> RedirectResponse:
                return RedirectResponse(f"{s.base_path}/", 308)

        app.mount(f"{s.base_path}/assets", StaticFiles(directory=s.static_dir / "assets"))
    return app
