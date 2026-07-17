"""Login endpoints + signed session cookie helpers."""
from __future__ import annotations

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src.config import settings
from src.db.base import async_session
from src.db.models import User
from src.services import auth_service
from src.services.notifier import send_message
from src.web import rate_limit

router = APIRouter()

COOKIE_NAME = "session"
_serializer = URLSafeTimedSerializer(settings.secret_key, salt="lavello-session")


# ---------- session helpers ----------
def make_session_token(user_id: int) -> str:
    return _serializer.dumps({"uid": user_id})


def read_session_user_id(request: Request) -> int | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    try:
        data = _serializer.loads(token, max_age=settings.session_max_age_seconds)
        return int(data["uid"])
    except (BadSignature, SignatureExpired, KeyError, ValueError):
        return None


def _set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        COOKIE_NAME,
        make_session_token(user_id),
        max_age=settings.session_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


# ---------- schemas ----------
class RequestCode(BaseModel):
    identifier: str


class VerifyCode(BaseModel):
    identifier: str
    code: str


# ---------- endpoints ----------
def _blocked_response(seconds_left: float) -> JSONResponse:
    minutes = int(seconds_left // 60) + 1
    return JSONResponse(
        {"detail": f"Too many failed attempts. Your IP is blocked. Try again in ~{minutes} min."},
        status_code=429,
    )


@router.post("/auth/request-code")
async def request_code(payload: RequestCode, request: Request):
    ip = rate_limit.client_ip(request)
    left = rate_limit.blocked_seconds_left(ip)
    if left is not None:
        return _blocked_response(left)

    async with async_session() as s:
        dest = await auth_service.resolve_destination(s, payload.identifier)
        if dest is None:
            return JSONResponse(
                {"detail": "You are not authorized. Ask an admin to add you first."}, status_code=403
            )
        code = await auth_service.create_login_code(s, dest)

    ok = await send_message(
        dest, f"🔐 Your Lavello login code: <b>{code}</b>\nValid for 5 minutes."
    )
    if not ok:
        hint = f" Open @{settings.bot_username} and press Start, then try again." if settings.bot_username else \
               " Open the bot in Telegram and press Start, then try again."
        return JSONResponse({"detail": "Could not deliver the code." + hint}, status_code=400)
    return {"ok": True}


@router.post("/auth/verify")
async def verify(payload: VerifyCode, request: Request):
    ip = rate_limit.client_ip(request)
    left = rate_limit.blocked_seconds_left(ip)
    if left is not None:
        return _blocked_response(left)

    async with async_session() as s:
        dest = await auth_service.resolve_destination(s, payload.identifier)
        if dest is None:
            rate_limit.record_failure(ip)
            return JSONResponse({"detail": "You are not authorized."}, status_code=403)
        if not await auth_service.verify_login_code(s, dest, payload.code):
            rate_limit.record_failure(ip)
            return JSONResponse({"detail": "Invalid or expired code."}, status_code=400)
        user = await auth_service.get_or_create_login_user(s, dest)
        if user is None:
            rate_limit.record_failure(ip)
            return JSONResponse({"detail": "User not found."}, status_code=403)
        uid = user.id

    rate_limit.record_success(ip)  # successful login — clear the counter
    resp = JSONResponse({"ok": True})
    _set_session_cookie(resp, uid)
    return resp


@router.post("/auth/logout")
async def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_NAME)
    return resp


@router.get("/auth/me")
async def me(request: Request):
    uid = read_session_user_id(request)
    if uid is None:
        return JSONResponse({"detail": "Not authenticated"}, status_code=401)
    async with async_session() as s:
        u = await s.get(User, uid)
        if u is None:
            return JSONResponse({"detail": "Not authenticated"}, status_code=401)
        return {"id": u.id, "full_name": u.full_name, "is_admin": u.is_admin}
