from __future__ import annotations

import json
import logging
import time
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, SecretStr, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from utils.ratelimit import RateLimiter

from . import auth, policies
from .identity import Admin, DB, EmailInput, Member, Verified, email_address, who
from .store import AccessRequest, LegalAcceptance, PasswordCredential, SessionDetails, SessionToken, User


class AccountRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def without_input_in_errors(request: Request) -> Response:
            try:
                return await handle(request)
            except RequestValidationError as exc:
                details = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
                raise HTTPException(422, details) from None

        return without_input_in_errors


router = APIRouter(tags=["Accounts"], route_class=AccountRoute)
logger = logging.getLogger("truthlens.accounts")
login_attempts = RateLimiter(20)

AccountRole = Literal["member", "admin"]


class SignInInput(EmailInput):
    role: AccountRole | None = None
    recovery: bool = False


Password = Annotated[SecretStr, Field(min_length=1, max_length=256)]


class PasswordLogin(EmailInput):
    role: AccountRole | None = None
    password: Password


class PasswordChange(BaseModel):
    password: Password
    current_password: Password | None = None


class InviteInput(EmailInput):
    name: str = Field(default="", max_length=120)
    role: AccountRole | None = None


class ExchangeInput(BaseModel):
    token: str = Field(min_length=30, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


@router.get("/session")
def session_info(request: Request, database: DB):
    with database.session() as session:
        token = request.cookies.get(auth.COOKIE)
        user = auth.user_for_session(session, token)
        return entrance(session, user, request, token)


@router.post("/auth/request", status_code=202)
def request_email(body: SignInInput, request: Request, database: DB, background: BackgroundTasks):
    email = email_address(body.email)
    settings = request.app.state.workspace_settings
    limit_access_request(request, email)
    if not mail_configured(settings):
        raise HTTPException(503, "Workspace email delivery has not been configured.")
    lookup = select(User).where(User.email == email, User.active.is_(True))
    if body.role is not None:
        lookup = lookup.where(User.admin.is_(body.role == "admin"))
    with database.session() as session:
        user = session.scalar(lookup)
        token = auth.issue_link(session, user) if user else None
    if token:
        background.add_task(deliver, settings, email, token, recovery=body.recovery)
    return {"message": "If this address has access, a sign-in link will arrive by email."}


@router.post("/auth/exchange")
def sign_in(body: ExchangeInput, request: Request, response: Response, database: DB):
    with database.session() as session:
        exchanged = auth.exchange_link(session, body.token, auth.browser_name(request.headers.get("user-agent", "")))
        if exchanged is None:
            raise HTTPException(401, "This sign-in link expired or was already used. Request a new link.")
        user, token = exchanged
        auth.revoke_session(session, request.cookies.get(auth.COOKIE))
        result = entrance(session, user, request, token)
    set_session_cookie(request, response, token)
    return result


@router.post("/auth/password")
def password_login(body: PasswordLogin, request: Request, response: Response, database: DB):
    email = email_address(body.email)
    limit_access_request(request, email)
    wrong_credentials = "Email or password is incorrect."
    lookup = select(User).where(User.email == email, User.active.is_(True))
    if body.role is not None:
        lookup = lookup.where(User.admin.is_(body.role == "admin"))
    with database.session() as session:
        user = session.scalar(lookup)
        credential = session.get(PasswordCredential, user.id) if user else None
        if not auth.verify_password(body.password.get_secret_value(), credential):
            raise HTTPException(401, wrong_credentials)
        # Recheck under the account lock in case a concurrent reset replaced the verified credential.
        user = auth.lock_active_user(session, user.id)
        if not user or (body.role is not None and user.admin != (body.role == "admin")) or session.scalar(
            select(PasswordCredential.encoded).where(PasswordCredential.user_id == user.id)
        ) != credential.encoded:
            raise HTTPException(401, wrong_credentials)
        token = auth.issue_session(session, user, auth.browser_name(request.headers.get("user-agent", "")))
        auth.revoke_session(session, request.cookies.get(auth.COOKIE))
        result = entrance(session, user, request, token)
    set_session_cookie(request, response, token)
    return result


@router.put("/auth/password")
def change_password(body: PasswordChange, request: Request, response: Response, user: Verified, database: DB):
    limit_access_request(request, user.email)
    old_token = request.cookies[auth.COOKIE]
    with database.session() as session:
        current = auth.lock_active_user(session, user.id)
        if current is None or auth.user_for_session(session, old_token) is None:
            raise HTTPException(401, "Sign in to change your password.")
        if not auth.can_set_password(session, old_token):
            if body.current_password is None:
                raise HTTPException(403, "Open a new password setup link or enter your current password.")
            credential = session.get(PasswordCredential, user.id)
            if not auth.verify_password(body.current_password.get_secret_value(), credential):
                raise HTTPException(403, "Your current password is incorrect.")
        try:
            encoded = auth.encode_password(body.password.get_secret_value())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        auth.replace_password(session, current, encoded)
        token = auth.issue_session(session, current, auth.browser_name(request.headers.get("user-agent", "")))
        result = entrance(session, current, request, token)
    set_session_cookie(request, response, token)
    return result


def set_session_cookie(request: Request, response: Response, token: str) -> None:
    settings = request.app.state.workspace_settings
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="strict", secure=settings.secure_cookies,
                        max_age=auth.SESSION_SECONDS, path="/api/workspace")


@router.post("/auth/sign-out", status_code=204)
def sign_out(request: Request, response: Response, database: DB):
    with database.session() as session:
        auth.revoke_session(session, request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/api/workspace", httponly=True, samesite="strict",
                           secure=request.app.state.workspace_settings.secure_cookies)


@router.get("/admin/team")
def team(user: Admin, database: DB):
    with database.session() as session:
        return {"viewer_id": user.id,
                "members": [who(row) for row in session.scalars(select(User).order_by(User.email)).all()]}


@router.post("/admin/invitations", status_code=201)
def invite(body: InviteInput, request: Request, user: Admin, database: DB):
    email = email_address(body.email)
    with database.session() as session:
        current = session.scalar(select(User).where(User.email == email))
        if current and not current.active:
            raise HTTPException(409, "Restore the teammate’s access before resending an invitation.")
        if current and body.role is not None and current.admin != (body.role == "admin"):
            raise HTTPException(409, "This account already has a different role. Choose its existing role to resend the invitation.")
        if not current:
            current = User(email=email, name=body.name.strip() or email.split("@")[0], admin=body.role == "admin")
            session.add(current)
            try:
                session.flush()
            except IntegrityError as exc:
                raise HTTPException(409, "An account was just created for this address. Check its role in the team list and retry.") from exc
        token = auth.issue_link(session, current)
        pending = session.scalar(select(AccessRequest).where(AccessRequest.email == email, AccessRequest.state == "pending"))
        if pending:
            pending.state, pending.decided_at, pending.decided_by = "approved", time.time(), user.id
    result = deliver(request.app.state.workspace_settings, email, token)
    return {"member": who(current), "delivery": result}


@router.patch("/admin/team/{member_id}")
def team_access(member_id: str, active: bool, user: Admin, database: DB):
    if member_id == user.id:
        raise HTTPException(409, "You cannot remove access to your own administrator account.")
    with database.session() as session:
        admins = select(User).where(User.admin.is_(True)).order_by(User.id)
        if database.sqlite:
            session.execute(update(User).where(User.admin.is_(True)).values(active=User.active))
        else:
            admins = admins.with_for_update()
        admin_rows = session.scalars(admins).all()
        if not any(admin.id == user.id and admin.active for admin in admin_rows):
            raise HTTPException(403, "Administrator access is unavailable.")
        target = session.get(User, member_id)
        if target is None:
            raise HTTPException(404, "Team member is unavailable.")
        target.active = active
        if not active:
            session.execute(delete(SessionToken).where(SessionToken.user_id == member_id))
            session.execute(delete(auth.Challenge).where(auth.Challenge.user_id == member_id))
        return who(target)


def mail_configured(settings) -> bool:
    return bool(settings.smtp_host and settings.smtp_sender)


def deliver(settings, email: str, token: str, *, recovery: bool = False) -> str:
    if not mail_configured(settings):
        return "unavailable"
    try:
        if recovery:
            auth.send_sign_in(settings, email, token, recovery=True)
        else:
            auth.send_sign_in(settings, email, token)
        return "sent"
    except Exception:
        logger.warning("Workspace email delivery failed")
        return "unavailable"


def limit_access_request(request: Request, email: str):
    ip = request.client.host if request.client else "unknown"
    if not login_attempts.allow(f"ip:{ip}") or not login_attempts.allow(f"email:{auth.digest(email)}"):
        raise HTTPException(429, "Too many access requests. Try again in a minute.")


def entrance(session, user: User | None, request: Request, token: str | None = None) -> dict:
    return {
        "user": who(user) if user else None,
        "accepted": bool(user and policies.acceptance(session, user.id)),
        "has_password": bool(user and session.get(PasswordCredential, user.id)),
        "can_set_password": bool(user and auth.can_set_password(session, token)),
        "email_configured": mail_configured(request.app.state.workspace_settings),
        **policies.versions(),
    }


class SignupInput(EmailInput):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


class Acknowledgements(BaseModel):
    terms_version: str = Field(max_length=20)
    privacy_version: str = Field(max_length=20)
    accept_terms: Literal[True]
    acknowledge_privacy: Literal[True]


class ProfileInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


@router.get("/policies/{document}")
def get_policy_document(document: Literal["terms", "privacy", "cookies", "about"]):
    return policies.DOCUMENTS[document]


@router.post("/auth/signup", status_code=202)
def signup(body: SignupInput, request: Request, database: DB, background: BackgroundTasks):
    email = email_address(body.email)
    limit_access_request(request, email)
    settings = request.app.state.workspace_settings
    email_configured = mail_configured(settings)
    token = None
    try:
        with database.session() as session:
            user = session.scalar(select(User).where(User.email == email))
            if user and user.active and email_configured:
                token = auth.issue_link(session, user)
            elif user is None:
                pending = session.scalar(select(AccessRequest).where(AccessRequest.email == email))
                if pending is None:
                    session.add(AccessRequest(email=email, name=body.name))
    except IntegrityError:
        logger.info("A workspace access request was already saved.")
    if token:
        background.add_task(deliver, settings, email, token)
    if not email_configured:
        return {"message": "The workspace administrator can review eligible requests. Email delivery is unavailable, so contact them to complete access."}
    return {"message": "If you already have an invitation, check your inbox. Otherwise, your access request will go to the workspace administrator."}


@router.post("/auth/accept")
def accept(body: Acknowledgements, request: Request, user: Verified, database: DB):
    if (body.terms_version, body.privacy_version) != (policies.TERMS_VERSION, policies.PRIVACY_VERSION):
        raise HTTPException(409, "The documents have changed. Refresh and read the current versions.")
    token = request.cookies.get(auth.COOKIE)
    try:
        with database.session() as session:
            if policies.acceptance(session, user.id) is None:
                session.add(LegalAcceptance(user_id=user.id, **policies.versions()))
                session.flush()
            return entrance(session, user, request, token)
    except IntegrityError as exc:
        with database.session() as session:
            result = entrance(session, user, request, token)
            if result["accepted"]:
                return result
        raise HTTPException(409, "The acknowledgement could not be saved. Try again.") from exc


@router.get("/admin/access-requests")
def access_requests(user: Admin, database: DB):
    with database.session() as session:
        rows = session.scalars(select(AccessRequest).where(AccessRequest.state == "pending")
                               .order_by(AccessRequest.created_at.asc()).limit(100)).all()
        return {"requests": [
            {"id": row.id, "name": row.name, "email": row.email, "created_at": row.created_at}
            for row in rows
        ]}


@router.post("/admin/access-requests/{request_id}/{decision}")
def decide_access(request_id: str, decision: Literal["approve", "decline"], request: Request, user: Admin, database: DB):
    token = None
    with database.session() as session:
        next_state = "approved" if decision == "approve" else "declined"
        row = session.scalar(update(AccessRequest).where(
            AccessRequest.id == request_id, AccessRequest.state == "pending",
        ).values(state=next_state, decided_at=time.time(), decided_by=user.id).returning(AccessRequest))
        if not row:
            raise HTTPException(404, "This request is no longer pending.")
        if decision == "approve":
            member = session.scalar(select(User).where(User.email == row.email))
            if member and not member.active:
                raise HTTPException(409, "Restore the member’s access before approving this request.")
            if member is None:
                member = User(email=row.email, name=row.name)
                session.add(member)
                session.flush()
            token = auth.issue_link(session, member)
        email = row.email
    return {"state": next_state, "delivery": deliver(request.app.state.workspace_settings, email, token) if token else None}


def profile_data(session, user: User) -> dict:
    agreed = policies.acceptance(session, user.id)
    return {
        "user": who(user),
        "privacy": {**policies.versions(), "acknowledged_at": agreed.accepted_at if agreed else None},
    }


@router.get("/profile")
def profile(user: Member, database: DB):
    with database.session() as session:
        return profile_data(session, user)


@router.patch("/profile")
def change_profile(body: ProfileInput, user: Member, database: DB):
    with database.session() as session:
        current = session.get(User, user.id)
        if not current or not current.active:
            raise HTTPException(401, "Sign in to update your profile.")
        current.name = body.name
        return profile_data(session, current)


@router.get("/profile/export")
def export_profile(user: Member, database: DB):
    with database.session() as session:
        result = profile_data(session, user)
    return Response(json.dumps(result, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="truthlens-profile.json"'})


@router.get("/profile/sessions")
def get_sessions(request: Request, user: Member, database: DB):
    current = auth.digest(request.cookies[auth.COOKIE])
    with database.session() as session:
        rows = session.execute(
            select(SessionToken, SessionDetails).outerjoin(SessionDetails, SessionDetails.token_digest == SessionToken.digest)
            .where(SessionToken.user_id == user.id, SessionToken.expires_at > time.time())
            .order_by(SessionToken.expires_at.desc())
        ).all()
        return {"sessions": [
            {"id": detail.id if detail else None, "browser": detail.browser if detail else "Earlier session",
             "created_at": detail.created_at if detail else None, "expires_at": token.expires_at,
             "current": token.digest == current}
            for token, detail in rows
        ]}


@router.delete("/profile/sessions/{session_id}", status_code=204)
def end_session(session_id: str, request: Request, user: Member, database: DB):
    with database.session() as session:
        target = session.scalar(
            select(SessionToken).join(SessionDetails, SessionDetails.token_digest == SessionToken.digest)
            .where(SessionDetails.id == session_id, SessionToken.user_id == user.id)
        )
        if not target:
            raise HTTPException(404, "Session is unavailable.")
        if target.digest == auth.digest(request.cookies[auth.COOKIE]):
            raise HTTPException(409, "Use Sign out to end this browser’s session.")
        session.delete(target)


@router.post("/profile/sign-out-other")
def end_other_sessions(request: Request, user: Member, database: DB):
    with database.session() as session:
        revoked = session.execute(delete(SessionToken).where(
            SessionToken.user_id == user.id, SessionToken.digest != auth.digest(request.cookies[auth.COOKIE]),
        ))
        return {"revoked": revoked.rowcount}
