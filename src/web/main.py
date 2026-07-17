"""Web panel — Trello UI in the browser + statistics dashboard + Telegram login.

To run:  uvicorn src.web.main:app --reload
  /login         → login via Telegram (code)
  /              → Trello board (login required)
  /board/{id}    → the chart dashboard for that board (login required)
The bot and the web app share the same MySQL database.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from src.db.base import init_db
from src.web.api import router as api_router
from src.web.auth import router as auth_router
from src.web.auth import read_session_user_id

# Paths that are open without login
PUBLIC_PREFIXES = ("/login", "/auth")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()  # tables are created if they don't exist (including login_codes)
    yield


app = FastAPI(title="Lavello Boards", lifespan=lifespan)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
# We disable the Jinja template cache — it avoids the LRUCache bug in Python 3.14
# (and also makes template changes visible without a restart).
templates.env.cache = None


@app.middleware("http")
async def auth_gate(request: Request, call_next):
    path = request.url.path
    if any(path == p or path.startswith(p + "/") or path == p for p in PUBLIC_PREFIXES):
        return await call_next(request)
    if read_session_user_id(request) is None:
        if path.startswith("/api"):
            return JSONResponse({"detail": "Not authenticated"}, status_code=401)
        return RedirectResponse("/login")
    return await call_next(request)


app.include_router(auth_router)
app.include_router(api_router)


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html", context={})


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="app.html", context={})


@app.get("/board/{board_id}", response_class=HTMLResponse)
async def board_dashboard(request: Request, board_id: int):
    return templates.TemplateResponse(request=request, name="board.html", context={"board_id": board_id})
